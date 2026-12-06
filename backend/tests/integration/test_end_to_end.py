"""End to end on a real, throwaway Postgres database (SPEC 10).

Creates a fresh database, runs the Alembic migrations, then: FRED ingest (HTTP mocked
with saved fixtures), FOMC storage from saved pages, scoring with FakeLLM, backtest,
Taylor rule and alerts. The database is dropped afterwards.

Needs TEST_DATABASE_URL pointing at a Postgres server, for example
postgresql+psycopg://marketpulse:marketpulse@localhost:5432/postgres
Skipped when it is not set (CI sets it).
"""

import datetime as dt
import json
import os
import uuid
from collections.abc import Iterator
from pathlib import Path

import httpx
import pytest
import respx
from alembic import command
from alembic.config import Config
from sqlalchemy import create_engine, func, select, text
from sqlalchemy.engine import make_url
from sqlalchemy.orm import Session

from marketpulse.alerts.curve import run_alerts
from marketpulse.alerts.notify import ConsoleNotifier
from marketpulse.analysis import curve_pca, dictionary, taylor_estimate, tone
from marketpulse.analysis.backtest import run_backtest
from marketpulse.analysis.llm import FakeLLM
from marketpulse.analysis.taylor import run_taylor
from marketpulse.ingest import fomc, fred
from marketpulse.models import (
    CurveAlert,
    CurveFactor,
    DictionaryScore,
    FomcStatement,
    Observation,
    TaylorEstimate,
    TaylorMonthly,
    ToneScore,
)

pytestmark = pytest.mark.integration
ADMIN_URL = os.environ.get("TEST_DATABASE_URL")
BACKEND = Path(__file__).resolve().parents[2]


@pytest.fixture
def pg_url() -> Iterator[str]:
    if not ADMIN_URL:
        pytest.skip("TEST_DATABASE_URL not set; integration tests need Postgres")
    name = f"mp_test_{uuid.uuid4().hex[:8]}"
    admin = create_engine(ADMIN_URL, isolation_level="AUTOCOMMIT")
    with admin.connect() as conn:
        conn.execute(text(f'CREATE DATABASE "{name}"'))
    url = make_url(ADMIN_URL).set(database=name).render_as_string(hide_password=False)
    try:
        cfg = Config(str(BACKEND / "alembic.ini"))
        cfg.set_main_option("script_location", str(BACKEND / "alembic"))
        cfg.attributes["url"] = url
        command.upgrade(cfg, "head")
        yield url
    finally:
        with admin.connect() as conn:
            conn.execute(text(f'DROP DATABASE IF EXISTS "{name}" WITH (FORCE)'))
        admin.dispose()


def fred_payload(series_id: str) -> tuple[dict, dict]:
    """Synthetic but FRED-shaped data covering 2020-2022 for one series."""
    meta = {
        "seriess": [
            {
                "id": series_id,
                "title": series_id,
                "units": "Percent",
                "frequency_short": "D" if series_id.startswith(("D", "T")) else "M",
            }
        ]
    }
    obs = []
    day = dt.date(2020, 1, 1)
    while day <= dt.date(2022, 12, 31):
        if series_id in ("PCEPILFE", "UNRATE", "NROU", "CPIAUCSL", "PAYEMS"):
            if day.day == 1:
                months = (day.year - 2020) * 12 + day.month
                value = {
                    "PCEPILFE": 100 + 0.4 * months,
                    "UNRATE": 4.0,
                    "NROU": 4.4,
                    "CPIAUCSL": 250 + months,
                    "PAYEMS": 150000 + months,
                }[series_id]
                obs.append({"date": day.isoformat(), "value": str(value)})
        elif day.weekday() < 5:
            base = {"T10Y2Y": 0.5 if day < dt.date(2022, 7, 5) else -0.2}.get(series_id, 1.5)
            if series_id in curve_pca.CURVE_SERIES:
                # Curve maturities wiggle: a shared move plus a smaller one per maturity, so
                # the PCA has something to find.
                k = curve_pca.CURVE_SERIES.index(series_id) + 2
                base += 0.05 * ((day.toordinal() * 7) % 11) + 0.005 * ((day.toordinal() * k) % 5)
            obs.append({"date": day.isoformat(), "value": str(round(base, 4))})
        day += dt.timedelta(days=1)
    return meta, {"observations": obs}


@respx.mock
def test_full_pipeline(pg_url: str, fixtures_dir: Path) -> None:
    def respond(request: httpx.Request) -> httpx.Response:
        sid = request.url.params["series_id"]
        meta, obs = fred_payload(sid)
        return httpx.Response(200, json=obs if "observations" in request.url.path else meta)

    respx.get(url__startswith=fred.BASE_URL).mock(side_effect=respond)
    engine = create_engine(pg_url)
    with Session(engine) as s:
        client = fred.FredClient("test-key", sleep=lambda _: None, min_interval=0)
        fred.ingest_all(s, client)
        fred.ingest_all(s, client)  # second run must not duplicate anything
        n_obs = s.scalar(select(func.count()).select_from(Observation))
        assert n_obs == sum(len(fred_payload(x)[1]["observations"]) for x in fred.SERIES_IDS)

        # FOMC: store statements parsed from the saved era pages.
        pages = sorted((fixtures_dir / "fomc").glob("era*.htm"))
        parsed = []
        for i, page in enumerate(pages):
            html = page.read_text(encoding="utf-8")
            day = dt.date(2020, 2, 3) + dt.timedelta(days=7 * i)  # put events inside the data
            entry = fomc.ManifestEntry(day, f"https://x/{page.name}", True)
            parsed.append(fomc.ParsedStatement(entry, html, fomc.clean_statement(html), None))
        fomc.store(s, parsed)
        fomc.store(s, parsed)
        s.commit()
        assert s.scalar(select(func.count()).select_from(FomcStatement)) == len(pages)

        scores = iter([0.1, -0.3, 0.4, 0.0, 0.6, -0.5, 0.2])
        llm = FakeLLM(
            responder=lambda _: {
                "score": next(scores),
                "confidence": 0.9,
                "rate_decision": "hold",
                "reason": "r",
            }
        )
        assert tone.score_statements(s, llm)["ok"] == len(pages)
        assert tone.score_statements(s, llm)["ok"] == 0  # idempotent
        raw = s.scalar(select(ToneScore.raw_response).limit(1))
        assert "attempts" in raw  # stored as JSONB

        result = run_backtest(s)
        assert result.metrics["next_day"]["n"] == len(pages) - 1
        assert json.dumps(result.rows)  # JSONB round trip

        baseline = dictionary.run_baseline(s)
        assert s.scalar(select(func.count()).select_from(DictionaryScore)) == len(pages)
        assert json.dumps(baseline.metrics, allow_nan=False)

        curve_run = curve_pca.run_curve(s)
        assert curve_run.metrics["n_days"] > 700  # weekdays 2020-2022, minus the first
        assert json.dumps(curve_run.metrics, allow_nan=False)  # Postgres JSONB rejects NaN
        assert (
            s.scalar(select(func.count()).select_from(CurveFactor)) == curve_run.metrics["n_days"]
        )

        rows = run_taylor(s)
        assert rows and s.scalar(select(func.count()).select_from(TaylorMonthly)) == len(rows)

        # The synthetic rates never move, so no sample can be fitted; it must still store
        # the six samples with empty coefficients and no rolling windows (too few months).
        estimate = taylor_estimate.run_taylor_estimate(s)
        assert estimate["samples"]["full"]["reduced"] is None and estimate["rolling"] == []
        assert s.scalar(select(func.count()).select_from(TaylorEstimate)) == 6

        out = run_alerts(s, ConsoleNotifier(), "http://localhost:3000")
        assert out["new"] == 0  # first run is the backfill
        alert = s.get(CurveAlert, dt.date(2022, 7, 5))
        assert alert is not None and "inversion" in alert.kind and alert.channel == "backfill"
    engine.dispose()
