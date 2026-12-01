"""FOMC parser tests on real saved pages from each era of the Fed website."""

import datetime as dt
from pathlib import Path

import httpx
import pytest
import respx

from marketpulse.ingest import fomc
from marketpulse.ingest.fomc import ManifestEntry, ParsedStatement


def read(fixtures_dir: Path, name: str) -> str:
    return (fixtures_dir / "fomc" / name).read_text(encoding="utf-8")


@pytest.mark.parametrize(
    ("name", "first_words", "last_words"),
    [
        # 2000-2005 era: bare HTML tables under /boarddocs/
        (
            "era1_2000-02-02.htm",
            "The Federal Open Market Committee voted today to raise",
            "heightened inflation pressures in the foreseeable future.",
        ),
        ("era1_2004-01-28.htm", "The Federal Open Market Committee decided today to keep", None),
        # 2006-2010 era
        (
            "era2_2008-12-16.htm",
            "The Federal Open Market Committee decided today to establish",
            "further support credit markets and economic activity.",
        ),
        # 2011-2019 era
        (
            "era3_2015-01-28.htm",
            "Information received since the Federal Open Market Committee",
            None,
        ),
        # 2020-now era
        (
            "era4_2022-06-15.htm",
            "Overall economic activity appears to have picked up",
            "financial and international developments.",
        ),
    ],
)
def test_clean_statement_each_era(
    fixtures_dir: Path, name: str, first_words: str, last_words: str | None
) -> None:
    text = fomc.clean_statement(read(fixtures_dir, name))
    assert text.startswith(first_words)
    if last_words:
        assert text.endswith(last_words)
    assert "Committee" in text
    # Boilerplate that must be gone:
    for junk in (
        "Voting for",
        "Voting in favor",
        "For immediate release",
        "For release at",
        "Implementation Note",
        "Share",
        "Last Update",
        "discount rate action",
    ):
        assert junk not in text, junk


def test_notation_vote_statement_stops_before_voting_and_directive(fixtures_dir: Path) -> None:
    text = fomc.clean_statement(read(fixtures_dir, "era4_2020-03-23_notation.htm"))
    assert text.startswith("The Federal Reserve is committed to use its full range of tools")
    assert "Voting" not in text and "domestic policy directive" not in text


def test_link_lists_after_statement_are_removed(fixtures_dir: Path) -> None:
    text = fomc.clean_statement(read(fixtures_dir, "era2_2008-03-11_linklist.htm"))
    assert "Term Securities Lending Facility" in text
    for junk in ("Bank of Canada\n", "PDF", "Frequently asked questions", "Terms and conditions"):
        assert junk not in text


def test_release_datetime_parsed_to_utc(fixtures_dir: Path) -> None:
    html = read(fixtures_dir, "era4_2022-06-15.htm")
    # 2:00 p.m. EDT (UTC-4) on June 15 2022 is 18:00 UTC.
    assert fomc.parse_release_datetime(html, dt.date(2022, 6, 15)) == dt.datetime(
        2022, 6, 15, 18, 0, tzinfo=dt.UTC
    )
    assert (
        fomc.parse_release_datetime(read(fixtures_dir, "era1_2000-02-02.htm"), dt.date(2000, 2, 2))
        is None
    )  # "For immediate release"


def test_release_time_in_winter_uses_est() -> None:
    html = "<p>For release at 2:00 p.m. EST</p>"
    # EST is UTC-5, so 14:00 local is 19:00 UTC.
    assert fomc.parse_release_datetime(html, dt.date(2015, 1, 28)).hour == 19  # type: ignore[union-attr]


def test_current_calendar_finds_statements_not_other_documents(fixtures_dir: Path) -> None:
    entries, years = fomc.parse_current_calendar(read(fixtures_dir, "calendar_current.htm"))
    dates = {e.meeting_date: e for e in entries}
    assert years[0] == 2021
    assert dates[dt.date(2022, 6, 15)].url.endswith("monetary20220615a.htm")
    assert dates[dt.date(2022, 6, 15)].is_scheduled
    # Aug 22 2025 is the Statement on Longer-Run Goals (a notation vote), not a policy statement.
    assert dt.date(2025, 8, 22) not in dates
    assert not any(e.url.endswith("a1.htm") for e in entries)  # implementation notes excluded
    assert sum(1 for d in dates if d.year == 2024) == 8


def test_historical_calendar_marks_unscheduled(fixtures_dir: Path) -> None:
    entries = fomc.parse_historical_calendar(read(fixtures_dir, "calendar_2008.htm"))
    by_date = {e.meeting_date: e for e in entries}
    assert not by_date[dt.date(2008, 1, 22)].is_scheduled  # Jan 21 conference call
    assert not by_date[dt.date(2008, 10, 8)].is_scheduled  # coordinated cut
    assert by_date[dt.date(2008, 12, 16)].is_scheduled
    assert sum(1 for e in entries if e.is_scheduled) == 8


def test_cache_path() -> None:
    base = Path("/c")
    assert fomc.cache_path("https://x.gov/a/b/c.htm", base) == base / "a_b_c.htm"
    assert fomc.cache_path("https://x.gov/a/b/", base) == base / "a_b_index.htm"


def test_user_agent_includes_contact_only_when_set() -> None:
    assert "contact: me@example.com" in fomc.user_agent("me@example.com")
    assert "contact" not in fomc.user_agent(None)


@respx.mock
def test_fetcher_uses_cache_and_waits_between_requests(tmp_path: Path) -> None:
    route = respx.get("https://www.federalreserve.gov/x/a.htm").mock(
        return_value=httpx.Response(200, text="<p>hello</p>")
    )
    respx.get("https://www.federalreserve.gov/x/b.htm").mock(
        return_value=httpx.Response(200, text="<p>b</p>")
    )
    sleeps: list[float] = []
    now = [0.0]
    f = fomc.FedFetcher(cache_dir=tmp_path, sleep=sleeps.append, clock=lambda: now[0])
    assert f.get("/x/a.htm") == "<p>hello</p>"
    assert f.get("/x/a.htm") == "<p>hello</p>"  # second time from disk
    assert route.call_count == 1
    f.get("/x/b.htm")
    assert sleeps == [1.0]  # at least 1 second between real requests
    assert f.network_requests == 2


def _stmt(
    day: dt.date, scheduled: bool = True, text: str = "The Committee kept the federal funds rate."
) -> ParsedStatement:
    return ParsedStatement(ManifestEntry(day, f"u{day}", scheduled), "", text, None)


def test_validate_flags_problems() -> None:
    stmts = [
        _stmt(dt.date(2001, 1, 31)),
        _stmt(dt.date(2001, 1, 31)),
        _stmt(dt.date(2001, 3, 20), text=""),
        _stmt(dt.date(2001, 5, 15), text="Nothing relevant here."),
    ]
    report = fomc.validate(stmts, dt.date(2002, 6, 1))
    text = " ".join(report.problems)
    assert "duplicate date 2001-01-31" in text
    assert "empty clean_text" in text
    assert "lacks" in text
    assert "2000: only 0 scheduled" in text
    assert "need at least 200" in text
    assert "missing known unscheduled statement 2001-01-03" in text
    assert not report.ok


def test_validate_accepts_documented_exceptions() -> None:
    stmts = [_stmt(dt.date(2020, m, 10)) for m in range(1, 8)]  # 7 scheduled in 2020
    stmts.append(_stmt(dt.date(2008, 3, 11), False, "The Committee announced the TSLF."))
    report = fomc.validate(stmts, dt.date(2021, 1, 15))
    assert not any("2020:" in p for p in report.problems)
    assert not any("2008-03-11" in p for p in report.problems)
    assert "| 2020 | 7 | 0 | 7 |" in report.table()
