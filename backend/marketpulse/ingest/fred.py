"""FRED client and ingest (SPEC 7.1).

FRED is the St. Louis Fed's free economic database. We call two endpoints:
  /fred/series               -> metadata (title, units, frequency)
  /fred/series/observations  -> the dated values
"""

from __future__ import annotations

import datetime as dt
import logging
import time
from collections.abc import Callable
from dataclasses import dataclass
from typing import Any

import httpx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marketpulse.db import upsert
from marketpulse.models import Observation, Series, utcnow

log = logging.getLogger(__name__)

BASE_URL = "https://api.stlouisfed.org/fred"
HISTORY_START = dt.date(1999, 1, 1)
REVISION_LOOKBACK = dt.timedelta(days=60)

# SPEC 7.1 table. Order does not matter.
SERIES_IDS: tuple[str, ...] = (
    "DGS2",
    "DGS10",
    "T10Y2Y",
    "DFF",
    "DFEDTARU",
    "DFEDTARL",
    "CPIAUCSL",
    "PCEPILFE",
    "UNRATE",
    "PAYEMS",
    "NROU",
    # Extra maturities for the yield-curve PCA (SPEC 8.5). DGS1MO starts in 2001 and DGS30
    # has a gap from 2002 to 2006, so they are left out.
    "DGS3MO",
    "DGS6MO",
    "DGS1",
    "DGS3",
    "DGS5",
    "DGS7",
    "DGS20",
    # Fed funds target before ranges began (until Dec 15 2008): actual decisions (SPEC 8.6).
    "DFEDTAR",
)


class FredError(RuntimeError):
    """Raised when FRED fails after all retries. The message never contains the API key."""


@dataclass(frozen=True)
class SeriesMeta:
    id: str
    title: str
    units: str
    frequency: str  # one letter: D, W, M, Q


def parse_value(raw: str) -> float | None:
    """FRED writes "." for a missing value. We store that as None (SQL NULL)."""
    raw = raw.strip()
    if raw in {".", ""}:
        return None
    return float(raw)


def parse_observations(payload: dict[str, Any]) -> list[tuple[dt.date, float | None]]:
    """Turn FRED's observations JSON into a list of (date, value) pairs."""
    return [
        (dt.date.fromisoformat(o["date"]), parse_value(o["value"]))
        for o in payload.get("observations", [])
    ]


def parse_series_meta(payload: dict[str, Any]) -> SeriesMeta:
    s = payload["seriess"][0]  # FRED really spells it "seriess"
    return SeriesMeta(
        id=s["id"],
        title=s["title"],
        units=s["units"],
        frequency=s["frequency_short"][0],
    )


class FredClient:
    """Small FRED API client with rate limiting, retries and key redaction."""

    def __init__(
        self,
        api_key: str,
        http: httpx.Client | None = None,
        min_interval: float = 0.5,  # seconds between requests: at most 2 per second
        max_tries: int = 3,
        backoff_base: float = 1.0,
        sleep: Callable[[float], None] = time.sleep,
        clock: Callable[[], float] = time.monotonic,
    ) -> None:
        if not api_key:
            raise FredError("FRED_API_KEY is not set. Add it to .env (see .env.example).")
        self._key = api_key
        self._http = http or httpx.Client(timeout=30.0)
        self._min_interval = min_interval
        self._max_tries = max_tries
        self._backoff_base = backoff_base
        self._sleep = sleep
        self._clock = clock
        self._last_request: float | None = None

    def _redact(self, text: str) -> str:
        return text.replace(self._key, "REDACTED")

    def _throttle(self) -> None:
        """Wait so that two requests are never closer than min_interval seconds."""
        if self._last_request is not None:
            wait = self._min_interval - (self._clock() - self._last_request)
            if wait > 0:
                self._sleep(wait)
        self._last_request = self._clock()

    def _get(self, path: str, params: dict[str, str]) -> dict[str, Any]:
        query = {**params, "api_key": self._key, "file_type": "json"}
        last_error = ""
        for attempt in range(1, self._max_tries + 1):
            self._throttle()
            try:
                resp = self._http.get(f"{BASE_URL}/{path}", params=query)
            except httpx.TransportError as exc:  # network trouble: retry
                last_error = f"network error: {type(exc).__name__}"
            else:
                if resp.status_code == 200:
                    data: dict[str, Any] = resp.json()
                    return data
                # 429 = too many requests, 5xx = server trouble: both are worth retrying.
                if resp.status_code != 429 and resp.status_code < 500:
                    raise FredError(
                        self._redact(f"FRED {path} returned {resp.status_code}: {resp.text[:200]}")
                    )
                last_error = f"HTTP {resp.status_code}"
            if attempt < self._max_tries:
                delay = self._backoff_base * 2 ** (attempt - 1)  # 1s, 2s, 4s ...
                log.warning(
                    "FRED %s failed (%s), retry %d in %.1fs", path, last_error, attempt, delay
                )
                self._sleep(delay)
        raise FredError(
            self._redact(f"FRED {path} failed after {self._max_tries} tries: {last_error}")
        )

    def series_meta(self, series_id: str) -> SeriesMeta:
        return parse_series_meta(self._get("series", {"series_id": series_id}))

    def observations(self, series_id: str, start: dt.date) -> list[tuple[dt.date, float | None]]:
        payload = self._get(
            "series/observations",
            {"series_id": series_id, "observation_start": start.isoformat()},
        )
        return parse_observations(payload)


def fetch_start(last_stored: dt.date | None) -> dt.date:
    """Full history on the first run; afterwards re-fetch the last 60 days to pick up revisions."""
    if last_stored is None:
        return HISTORY_START
    return max(HISTORY_START, last_stored - REVISION_LOOKBACK)


def ingest_series(session: Session, client: FredClient, series_id: str) -> int:
    """Fetch one series and upsert it. Returns how many observations were written."""
    meta = client.series_meta(series_id)
    now = utcnow()
    upsert(
        session,
        Series.__table__,
        [
            {
                "id": meta.id,
                "title": meta.title,
                "units": meta.units,
                "frequency": meta.frequency,
                "last_fetched_at": now,
            }
        ],
        key_columns=["id"],
    )
    last = session.scalar(
        select(func.max(Observation.date)).where(Observation.series_id == series_id)
    )
    start = fetch_start(last)
    obs = client.observations(series_id, start)
    rows = [{"series_id": series_id, "date": d, "value": v, "fetched_at": now} for d, v in obs]
    upsert(session, Observation.__table__, rows, key_columns=["series_id", "date"])
    log.info("FRED %s: %d observations from %s", series_id, len(rows), start)
    return len(rows)


def ingest_all(session: Session, client: FredClient) -> dict[str, int]:
    counts: dict[str, int] = {}
    for sid in SERIES_IDS:
        counts[sid] = ingest_series(session, client, sid)
        session.commit()
    return counts
