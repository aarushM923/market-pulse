"""FOMC statement discovery, download, cleaning and validation (SPEC 7.2).

How it works:
1. Read the calendar pages (current page + one historical page per year) and collect
   the link to each policy statement. We discover links instead of guessing URLs because
   the Fed changed its URL format several times:
     2000-2005  /boarddocs/press/general|monetary/<YEAR>/<YYYYMMDD>/
     2006-2010  /newsevents/press/monetary/<YYYYMMDD>a.htm (now redirects)
     2011-now   /newsevents/pressreleases/monetary<YYYYMMDD>a.htm
2. Download each statement page (cached on disk, so reruns never hit the site twice).
3. Strip everything that is not the statement body.
4. Validate counts per year before anything downstream trusts the data.
"""

from __future__ import annotations

import datetime as dt
import hashlib
import logging
import re
import time
from collections import Counter
from collections.abc import Callable
from dataclasses import dataclass, field
from pathlib import Path
from urllib.parse import urljoin, urlparse
from zoneinfo import ZoneInfo

import httpx
from bs4 import BeautifulSoup, Tag
from sqlalchemy.orm import Session

from marketpulse.config import DATA_DIR
from marketpulse.db import upsert
from marketpulse.models import FomcStatement, utcnow

log = logging.getLogger(__name__)

FED_BASE = "https://www.federalreserve.gov"
CURRENT_CALENDAR = "/monetarypolicy/fomccalendars.htm"
FIRST_YEAR = 2000
CACHE_DIR = DATA_DIR / "cache" / "fomc"
NEW_YORK = ZoneInfo("America/New_York")

# Unscheduled actions SPEC 7.2 names explicitly; validation checks each one is present.
KNOWN_UNSCHEDULED = (
    dt.date(2001, 1, 3),
    dt.date(2001, 9, 17),
    dt.date(2008, 1, 22),
    dt.date(2008, 10, 8),
    dt.date(2020, 3, 3),
    dt.date(2020, 3, 15),
)

# Real FOMC statements that legitimately never mention "federal funds" (see DECISIONS.md).
KNOWN_NO_FED_FUNDS = {
    dt.date(2007, 8, 17): "financial-market statement before the first cut of the cycle",
    dt.date(2008, 3, 11): "Term Securities Lending Facility announcement",
    dt.date(2010, 5, 9): "dollar liquidity swap lines announcement",
    dt.date(2020, 3, 23): "asset purchase statement; the rate appears only in the directive",
}
# Years with fewer than 8 scheduled statements for a known reason.
KNOWN_SHORT_YEARS = {2020: 7}  # Mar 17-18 meeting was replaced by the unscheduled Mar 15 one


# --------------------------------------------------------------------------- downloading


def user_agent(contact_email: str | None) -> str:
    base = "MarketPulse/0.1 (personal research project"
    return f"{base}; contact: {contact_email})" if contact_email else f"{base})"


def cache_path(url: str, cache_dir: Path = CACHE_DIR) -> Path:
    """Map a URL to a file name, e.g. /a/b/c.htm -> a_b_c.htm, /a/b/ -> a_b_index.htm."""
    path = urlparse(url).path
    if path.endswith("/"):
        path += "index.htm"
    return cache_dir / path.strip("/").replace("/", "_")


class FedFetcher:
    """Downloads Fed pages politely: disk cache first, at least 1 second between requests."""

    def __init__(
        self,
        contact_email: str | None = None,
        cache_dir: Path = CACHE_DIR,
        http: httpx.Client | None = None,
        min_interval: float = 1.0,
        max_tries: int = 3,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        self.cache_dir = cache_dir
        self._http = http or httpx.Client(
            timeout=30.0,
            follow_redirects=True,
            headers={"User-Agent": user_agent(contact_email)},
        )
        self._min_interval = min_interval
        self._max_tries = max_tries
        self._sleep = sleep
        self._clock = clock
        self._last: float | None = None
        self.network_requests = 0

    def get(self, url: str) -> str:
        url = urljoin(FED_BASE, url)
        path = cache_path(url, self.cache_dir)
        if path.exists():
            return path.read_text(encoding="utf-8")
        html = self._download(url)
        path.parent.mkdir(parents=True, exist_ok=True)
        path.write_text(html, encoding="utf-8")
        return html

    def _download(self, url: str) -> str:
        error = ""
        for attempt in range(1, self._max_tries + 1):
            if self._last is not None:
                wait = self._min_interval - (self._clock() - self._last)
                if wait > 0:
                    self._sleep(wait)
            self._last = self._clock()
            self.network_requests += 1
            try:
                resp = self._http.get(url)
            except httpx.TransportError as exc:
                error = type(exc).__name__
            else:
                if resp.status_code == 200:
                    return resp.text
                if resp.status_code != 429 and resp.status_code < 500:
                    raise RuntimeError(f"{url} returned HTTP {resp.status_code}")
                error = f"HTTP {resp.status_code}"
            if attempt < self._max_tries:
                self._sleep(2.0**attempt)
        raise RuntimeError(f"{url} failed after {self._max_tries} tries: {error}")


# --------------------------------------------------------------------------- discovery


@dataclass(frozen=True)
class ManifestEntry:
    meeting_date: dt.date  # the statement's release date, taken from its URL
    url: str
    is_scheduled: bool


_UNSCHEDULED_WORDS = re.compile(r"unscheduled|conference call|notation", re.I)


def _date_from_url(url: str) -> dt.date | None:
    found = re.findall(r"(\d{8})", url)
    if not found:
        return None
    return dt.datetime.strptime(found[-1], "%Y%m%d").date()


def parse_current_calendar(html: str) -> tuple[list[ManifestEntry], list[int]]:
    """Parse /monetarypolicy/fomccalendars.htm (roughly the last five years).

    Each meeting is a div.fomc-meeting. The policy statement is the HTML link in the
    column labelled "Statement:" (the "...a1.htm" link next to it is the Implementation Note).
    Returns the entries and the list of years the page covers.
    """
    soup = BeautifulSoup(html, "lxml")
    years = sorted({int(y) for y in re.findall(r"(\d{4}) FOMC Meetings", soup.get_text(" "))})
    entries: list[ManifestEntry] = []
    for meeting in soup.select("div.fomc-meeting"):
        label_el = meeting.select_one(".fomc-meeting__date")
        label = label_el.get_text(" ", strip=True) if label_el else ""
        for col in meeting.find_all("div", recursive=False):
            strong = col.find("strong")
            if not strong or "statement" not in strong.get_text().lower():
                continue
            for a in col.find_all("a", href=True):
                href = str(a["href"])
                if re.search(r"monetary\d{8}a\.htm$", href):
                    day = _date_from_url(href)
                    if day:
                        entries.append(
                            ManifestEntry(
                                day,
                                urljoin(FED_BASE, href),
                                not _UNSCHEDULED_WORDS.search(label),
                            )
                        )
    return entries, years


def parse_historical_calendar(html: str) -> list[ManifestEntry]:
    """Parse /monetarypolicy/fomchistorical<YEAR>.htm.

    Each meeting is a div.panel whose heading reads like "January 29-30 Meeting - 2008"
    or "January 21 Conference Call - 2008". The statement link text is exactly "Statement".
    """
    soup = BeautifulSoup(html, "lxml")
    entries: list[ManifestEntry] = []
    for panel in soup.select("div.panel"):
        heading_el = panel.select_one(".panel-heading")
        if heading_el is None:
            continue
        heading = heading_el.get_text(" ", strip=True)
        scheduled = "meeting" in heading.lower() and not _UNSCHEDULED_WORDS.search(heading)
        for a in panel.find_all("a", href=True):
            if a.get_text(" ", strip=True).lower() != "statement":
                continue
            href = str(a["href"])
            day = _date_from_url(href)
            if day:
                entries.append(ManifestEntry(day, urljoin(FED_BASE, href), scheduled))
    return entries


def discover_manifest(fetcher: FedFetcher, today: dt.date) -> list[ManifestEntry]:
    """Build the list of every statement from 2000 to today, one entry per release date."""
    current, current_years = parse_current_calendar(fetcher.get(CURRENT_CALENDAR))
    first_current = min(current_years) if current_years else today.year + 1
    entries = list(current)
    for year in range(FIRST_YEAR, first_current):
        entries += parse_historical_calendar(
            fetcher.get(f"/monetarypolicy/fomchistorical{year}.htm")
        )
    by_date: dict[dt.date, ManifestEntry] = {}
    for e in entries:
        if e.meeting_date.year >= FIRST_YEAR and e.meeting_date <= today:
            by_date.setdefault(e.meeting_date, e)  # first one wins on duplicates
    return [by_date[d] for d in sorted(by_date)]


# --------------------------------------------------------------------------- cleaning

_BLOCK_TAGS = ["p", "div", "td", "tr", "table", "li", "ul", "h1", "h2", "h3", "h4", "h5", "h6"]

# Paragraphs we drop but keep reading after.
_SKIP = re.compile(
    r"^(for immediate release|for release at|release date|share$|frb:|press release"
    r"|federal reserve issues fomc statement|fomc statement$|accessibility"
    r"|in a related action, the board of governors"
    r"|\w+ \d{1,2}, \d{4}$)",
    re.I,
)
# Paragraphs where the statement body has ended: drop this one and everything after.
_STOP = re.compile(
    r"^(voting\b|implementation note|in taking the discount rate action"
    r"|last update|related information|for media inquiries|home \||\d{4} monetary policy"
    r"|board of governors of the federal reserve system$"
    r"|information on related actions|statements by other central banks|faqs?\b)",
    re.I,
)
# Short lines that do not end a sentence are headings or link labels, e.g. "Bank of Canada".
_HEADING_MAX = 60


def _normalize(text: str) -> str:
    text = text.replace("\xa0", " ").replace("‑", "-").replace("‐", "-")
    return re.sub(r"\s+", " ", text).strip()


def extract_paragraphs(html: str) -> list[str]:
    """Return the statement body as a list of paragraphs (works on every era's layout)."""
    soup = BeautifulSoup(html, "lxml")
    for tag in soup(["script", "style", "noscript", "nav", "header", "footer", "head"]):
        tag.decompose()
    root: Tag = soup.select_one("#article") or soup.body or soup
    # Modern pages: the .heading block holds the date, title and share buttons.
    for tag in root.select(".heading, .shareDL, #lastUpdate, .lastUpdate"):
        tag.decompose()
    # Put blank lines around block elements so paragraphs survive get_text().
    for tag in root.find_all(_BLOCK_TAGS):
        tag.insert_before("\n\n")
        tag.insert_after("\n\n")
    for br in root.find_all("br"):
        br.replace_with("\n\n")
    chunks = [_normalize(c) for c in re.split(r"\n\s*\n", root.get_text())]
    paragraphs: list[str] = []
    for chunk in chunks:
        if len(chunk) < 3:
            continue
        if _STOP.search(chunk):
            break
        if _SKIP.search(chunk):
            continue
        if len(chunk) < _HEADING_MAX and not chunk.endswith((".", ":", '"')):
            continue
        paragraphs.append(chunk)
    return paragraphs


def clean_statement(html: str) -> str:
    return "\n\n".join(extract_paragraphs(html))


_RELEASE_TIME = re.compile(
    r"For release at\s+(\d{1,2}):(\d{2})\s*([ap])\.?m\.?\s*(?:E[DS]T|ET|Eastern)", re.I
)


def parse_release_datetime(html: str, release_date: dt.date) -> dt.datetime | None:
    """Read "For release at 2:00 p.m. EDT" and return it in UTC. None when not stated."""
    m = _RELEASE_TIME.search(html)
    if not m:
        return None
    hour, minute = int(m.group(1)) % 12, int(m.group(2))
    if m.group(3).lower() == "p":
        hour += 12
    local = dt.datetime.combine(release_date, dt.time(hour, minute), tzinfo=NEW_YORK)
    return local.astimezone(dt.UTC)


# --------------------------------------------------------------------------- validation


@dataclass
class ValidationReport:
    counts: dict[int, tuple[int, int]]  # year -> (scheduled, unscheduled)
    total: int
    problems: list[str] = field(default_factory=list)

    @property
    def ok(self) -> bool:
        return not self.problems

    def table(self) -> str:
        lines = ["| Year | Scheduled | Unscheduled | Total |", "| --- | --- | --- | --- |"]
        for year in sorted(self.counts):
            s, u = self.counts[year]
            lines.append(f"| {year} | {s} | {u} | {s + u} |")
        lines.append(f"| All | | | {self.total} |")
        return "\n".join(lines)


@dataclass(frozen=True)
class ParsedStatement:
    entry: ManifestEntry
    raw_html: str
    clean_text: str
    release_datetime: dt.datetime | None


def validate(statements: list[ParsedStatement], today: dt.date) -> ValidationReport:
    sched: Counter[int] = Counter()
    unsched: Counter[int] = Counter()
    problems: list[str] = []
    dates = [s.entry.meeting_date for s in statements]
    for day, n in Counter(dates).items():
        if n > 1:
            problems.append(f"duplicate date {day}")
    for s in statements:
        year = s.entry.meeting_date.year
        (sched if s.entry.is_scheduled else unsched)[year] += 1
        text = s.clean_text
        if not text.strip():
            problems.append(f"{s.entry.meeting_date}: empty clean_text ({s.entry.url})")
        elif "Committee" not in text or (
            "federal funds" not in text.lower() and s.entry.meeting_date not in KNOWN_NO_FED_FUNDS
        ):
            problems.append(f"{s.entry.meeting_date}: text lacks 'Committee'/'federal funds'")
    for year in range(FIRST_YEAR, today.year):  # every full year
        expected = KNOWN_SHORT_YEARS.get(year, 8)
        if sched[year] < expected:
            problems.append(
                f"{year}: only {sched[year]} scheduled statements (expected {expected})"
            )
    by_date = {s.entry.meeting_date: s for s in statements}
    for day in KNOWN_UNSCHEDULED:
        if day not in by_date:
            problems.append(f"missing known unscheduled statement {day}")
        elif by_date[day].entry.is_scheduled:
            problems.append(f"{day} should be marked unscheduled")
    if len(statements) < 200:
        problems.append(f"only {len(statements)} statements found; need at least 200")
    years = set(sched) | set(unsched)
    counts = {y: (sched[y], unsched[y]) for y in sorted(years)}
    return ValidationReport(counts=counts, total=len(statements), problems=problems)


# --------------------------------------------------------------------------- pipeline


def scrape(fetcher: FedFetcher, today: dt.date) -> list[ParsedStatement]:
    manifest = discover_manifest(fetcher, today)
    log.info("Manifest has %d statements", len(manifest))
    parsed: list[ParsedStatement] = []
    for entry in manifest:
        html = fetcher.get(entry.url)
        parsed.append(
            ParsedStatement(
                entry=entry,
                raw_html=html,
                clean_text=clean_statement(html),
                release_datetime=parse_release_datetime(html, entry.meeting_date),
            )
        )
    return parsed


def store(session: Session, statements: list[ParsedStatement]) -> int:
    """Upsert statements keyed by meeting_date. Rerunning never creates duplicates."""
    now = utcnow()
    rows = [
        {
            "meeting_date": s.entry.meeting_date,
            "release_datetime": s.release_datetime,
            "is_scheduled": s.entry.is_scheduled,
            "url": s.entry.url,
            "raw_html": s.raw_html,
            "clean_text": s.clean_text,
            "text_sha256": hashlib.sha256(s.clean_text.encode()).hexdigest(),
            "scraped_at": now,
        }
        for s in statements
    ]
    return upsert(
        session, FomcStatement.__table__, rows, key_columns=["meeting_date"], chunk_size=50
    )
