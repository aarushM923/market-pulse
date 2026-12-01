"""FRED client: parsing ".", retries, key redaction, rate limit and incremental fetch."""

import datetime as dt
import json
from pathlib import Path

import httpx
import pytest
import respx
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marketpulse.ingest import fred
from marketpulse.ingest.fred import FredClient, FredError
from marketpulse.models import Observation, Series

KEY = "abc123secretkey"
OBS_URL = "https://api.stlouisfed.org/fred/series/observations"
META_URL = "https://api.stlouisfed.org/fred/series"


def load(fixtures_dir: Path, name: str) -> dict:
    return json.loads((fixtures_dir / "fred" / name).read_text())


def make_client(**kw) -> FredClient:
    # No real sleeping in tests; record the sleeps instead.
    sleeps: list[float] = []
    client = FredClient(KEY, sleep=sleeps.append, min_interval=0.0, **kw)
    client.sleeps = sleeps  # type: ignore[attr-defined]
    return client


def test_parse_value_treats_dot_as_missing() -> None:
    assert fred.parse_value(".") is None
    assert fred.parse_value("") is None
    assert fred.parse_value("4.87") == 4.87


def test_parse_observations_fixture(fixtures_dir: Path) -> None:
    obs = fred.parse_observations(load(fixtures_dir, "DGS2_observations.json"))
    assert len(obs) == 6
    assert obs[0] == (dt.date(2023, 6, 30), 4.87)
    assert obs[2] == (dt.date(2023, 7, 4), None)  # July 4th holiday is "."


def test_parse_series_meta(fixtures_dir: Path) -> None:
    meta = fred.parse_series_meta(load(fixtures_dir, "DGS2_series.json"))
    assert (meta.id, meta.frequency, meta.units) == ("DGS2", "D", "Percent")


def test_fetch_start_full_history_then_60_day_lookback() -> None:
    assert fred.fetch_start(None) == dt.date(1999, 1, 1)
    assert fred.fetch_start(dt.date(2026, 3, 1)) == dt.date(2025, 12, 31)  # minus 60 days
    assert fred.fetch_start(dt.date(1999, 1, 10)) == dt.date(1999, 1, 1)


@respx.mock
def test_retries_on_429_and_500_then_succeeds(fixtures_dir: Path) -> None:
    route = respx.get(OBS_URL).mock(
        side_effect=[
            httpx.Response(429),
            httpx.Response(500),
            httpx.Response(200, json=load(fixtures_dir, "DGS2_observations.json")),
        ]
    )
    client = make_client()
    obs = client.observations("DGS2", dt.date(1999, 1, 1))
    assert route.call_count == 3
    assert len(obs) == 6
    assert client.sleeps == [1.0, 2.0]  # type: ignore[attr-defined]  # exponential backoff


@respx.mock
def test_gives_up_after_three_tries_and_redacts_key() -> None:
    respx.get(OBS_URL).mock(return_value=httpx.Response(503))
    with pytest.raises(FredError) as err:
        make_client().observations("DGS2", dt.date(1999, 1, 1))
    assert "3 tries" in str(err.value)
    assert KEY not in str(err.value)


@respx.mock
def test_client_error_is_not_retried_and_key_is_redacted() -> None:
    route = respx.get(OBS_URL).mock(
        return_value=httpx.Response(400, text=f"Bad request for api_key={KEY}")
    )
    with pytest.raises(FredError) as err:
        make_client().observations("DGS2", dt.date(1999, 1, 1))
    assert route.call_count == 1
    assert KEY not in str(err.value) and "REDACTED" in str(err.value)


@respx.mock
def test_rate_limit_waits_between_requests(fixtures_dir: Path) -> None:
    respx.get(OBS_URL).mock(
        return_value=httpx.Response(200, json=load(fixtures_dir, "DGS2_observations.json"))
    )
    sleeps: list[float] = []
    now = [100.0]  # a fake clock that does not move unless we sleep
    client = FredClient(
        KEY,
        sleep=lambda s: (sleeps.append(s), now.__setitem__(0, now[0] + s)),
        clock=lambda: now[0],
        min_interval=0.5,
    )
    client.observations("DGS2", dt.date(1999, 1, 1))
    client.observations("DGS2", dt.date(1999, 1, 1))
    assert sleeps == [0.5]  # second call waited so we never exceed 2 requests per second


def test_missing_key_gives_clear_error() -> None:
    with pytest.raises(FredError, match="FRED_API_KEY"):
        FredClient("")


@respx.mock
def test_ingest_twice_adds_no_duplicates_and_applies_revisions(
    session: Session, fixtures_dir: Path
) -> None:
    respx.get(META_URL).mock(
        return_value=httpx.Response(200, json=load(fixtures_dir, "DGS2_series.json"))
    )
    payload = load(fixtures_dir, "DGS2_observations.json")
    obs_route = respx.get(OBS_URL).mock(return_value=httpx.Response(200, json=payload))
    client = make_client()

    fred.ingest_series(session, client, "DGS2")
    session.commit()
    assert obs_route.calls[0].request.url.params["observation_start"] == "1999-01-01"

    # FRED revises the last value; second run should fetch from (last date - 60 days).
    payload["observations"][-1]["value"] = "4.95"
    obs_route.mock(return_value=httpx.Response(200, json=payload))
    fred.ingest_series(session, client, "DGS2")
    session.commit()

    assert obs_route.calls[1].request.url.params["observation_start"] == "2023-05-08"
    assert session.scalar(select(func.count()).select_from(Observation)) == 6
    revised = session.get(Observation, ("DGS2", dt.date(2023, 7, 7)))
    assert revised is not None and revised.value == 4.95
    assert session.get(Observation, ("DGS2", dt.date(2023, 7, 4))).value is None  # type: ignore[union-attr]
    assert session.get(Series, "DGS2").frequency == "D"  # type: ignore[union-attr]
