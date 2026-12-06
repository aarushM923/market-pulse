"""Every API endpoint, through FastAPI's TestClient, on a small seeded SQLite database."""

import datetime as dt
from collections.abc import Iterator

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import Engine, select
from sqlalchemy.orm import Session

from marketpulse.api.deps import get_session
from marketpulse.api.main import app
from marketpulse.models import (
    BacktestResult,
    BaselineRun,
    CurveAlert,
    CurveFactor,
    CurvePcaRun,
    DictionaryScore,
    FomcStatement,
    Observation,
    Series,
    TaylorEstimate,
    TaylorMonthly,
    ToneScore,
)

D = dt.date


def seed(session: Session) -> None:
    session.add_all(
        [
            Series(id="CPIAUCSL", title="CPI", units="Index", frequency="M"),
            Series(id="DGS2", title="2-Year", units="Percent", frequency="D"),
            Series(id="PAYEMS", title="Payrolls", units="Thousands of Persons", frequency="M"),
        ]
    )
    for m in range(1, 13):
        session.add(Observation(series_id="CPIAUCSL", date=D(2023, m, 1), value=100.0 + m))
        session.add(Observation(series_id="CPIAUCSL", date=D(2024, m, 1), value=103.0 + m))
        session.add(Observation(series_id="PAYEMS", date=D(2024, m, 1), value=150000.0 + 200 * m))
    for d in range(1, 29):
        session.add(Observation(series_id="DGS2", date=D(2024, 2, d), value=4.0 + d / 100))
    session.add(Observation(series_id="DGS2", date=D(2024, 2, 29), value=None))
    st = FomcStatement(
        meeting_date=D(2022, 6, 15),
        is_scheduled=True,
        url="https://x/a.htm",
        raw_html="",
        clean_text="The Committee raised the federal funds rate.",
        text_sha256="x",
    )
    session.add(st)
    session.flush()
    session.add(
        ToneScore(
            statement_id=st.id,
            model="fake",
            prompt_version="v1",
            run_index=0,
            status="ok",
            score=0.8,
            confidence=0.9,
            rate_decision="hike",
            reason="Raised rates.",
        )
    )
    session.add(
        DictionaryScore(
            statement_id=st.id,
            dict_version="dict_v1",
            hawkish_count=1,
            dovish_count=0,
            score=1.0,
            matched_terms={"further increases": 1},
        )
    )
    session.add(BaselineRun(params={"dict_version": "dict_v1"}, metrics={"statements": 1}))
    session.add(
        BacktestResult(
            params={"model": "fake"},
            metrics={"next_day": {"n": 1}},
            rows=[{"meeting_date": "2022-06-15"}],
        )
    )
    session.add(
        TaylorMonthly(
            month=D(2022, 6, 1),
            core_pce_yoy=4.8,
            unemployment=3.6,
            u_star=4.4,
            u_star_carried=False,
            taylor_rate=9.6,
            actual_rate=1.21,
            gap=-8.39,
        )
    )
    session.add_all(
        [
            CurveAlert(
                date=D(2022, 7, 5), spread_bps=-5.0, change_bps=-11.0, kind="big_move,inversion"
            ),
            CurveAlert(date=D(2008, 10, 8), spread_bps=150.0, change_bps=20.0, kind="big_move"),
        ]
    )
    lr = {
        "alpha": {"estimate": 1.0, "se": 0.1},
        "beta": {"estimate": 1.5, "se": 0.2},
        "gamma": {"estimate": 0.5, "se": 0.1},
    }
    reduced = {"rho": {"estimate": 0.9, "se": 0.01, "p": 0.0}}
    session.add_all(
        [
            TaylorEstimate(
                sample="ex_zlb",
                params={},
                coefficients={"reduced": reduced, "long_run": lr},
                metrics={"n": 200},
            ),
            TaylorEstimate(
                sample="rolling",
                window_end=D(2020, 1, 1),
                params={},
                coefficients={"reduced": reduced, "long_run": None},
                metrics={"n": 90},
            ),
        ]
    )
    run = CurvePcaRun(
        params={"maturities": ["3M", "20Y"]},
        loadings={"level": [0.7, 0.7], "slope": [-0.7, 0.7], "curvature": [0.0, 0.0]},
        explained_variance=[0.8, 0.15, 0.05],
        metrics={"top3_share": 1.0, "event_tests": None},
    )
    session.add(run)
    session.flush()
    for day, level in [(D(2024, 1, 2), 2.0), (D(2024, 1, 3), -0.5), (D(2024, 1, 4), 1.0)]:
        session.add(CurveFactor(date=day, pca_run_id=run.id, level=level, slope=1.0, curvature=0))
    session.commit()


@pytest.fixture
def client(engine: Engine) -> Iterator[TestClient]:
    with Session(engine) as s:
        seed(s)

    def override() -> Iterator[Session]:
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    yield TestClient(app)
    app.dependency_overrides.clear()


def test_health(client: TestClient) -> None:
    assert client.get("/health").json() == {"status": "ok"}


def test_list_series(client: TestClient) -> None:
    ids = [s["id"] for s in client.get("/api/series").json()]
    assert ids == ["CPIAUCSL", "DGS2", "PAYEMS"]


def test_series_level_with_range_and_latest(client: TestClient) -> None:
    body = client.get("/api/series/dgs2?start=2024-02-10&end=2024-02-20").json()
    assert len(body["points"]) == 11
    assert body["latest"] == {"date": "2024-02-20", "value": 4.2}
    full = client.get("/api/series/DGS2").json()
    assert full["latest"]["date"] == "2024-02-28"  # the missing 2/29 value is skipped


def test_series_yoy_uses_history_before_start(client: TestClient) -> None:
    body = client.get("/api/series/CPIAUCSL?transform=yoy&start=2024-06-01").json()
    # June 2024: 109 vs June 2023: 106 -> 100 * (109/106 - 1) = 2.8302%
    assert body["points"][0]["date"] == "2024-06-01"
    assert body["points"][0]["value"] == pytest.approx(2.830189, abs=1e-5)
    assert body["units"] == "Percent change from year ago"


def test_series_diff_and_thinning(client: TestClient) -> None:
    body = client.get("/api/series/PAYEMS?transform=diff").json()
    assert {p["value"] for p in body["points"]} == {200.0}  # +200k jobs each month
    thin = client.get("/api/series/DGS2?max_points=10").json()
    assert len(thin["points"]) <= 11 and thin["points"][-1]["date"] == "2024-02-28"


def test_unknown_series_404(client: TestClient) -> None:
    assert client.get("/api/series/NOPE").status_code == 404


def test_tone_list_detail_and_quality(client: TestClient) -> None:
    rows = client.get("/api/tone").json()
    assert rows[0]["score"] == 0.8 and rows[0]["rate_decision"] == "hike"
    detail = client.get(f"/api/statements/{rows[0]['statement_id']}").json()
    assert "federal funds" in detail["clean_text"] and detail["model"] == "fake"
    assert client.get("/api/statements/999").status_code == 404
    quality = client.get("/api/tone/quality").json()
    assert quality["sign_agreement"] == 1.0 and quality["anchors"]["jun_2022_above_plus_0.5"]
    # Word-count baseline (SPEC 8.6) alongside the LLM score.
    assert rows[0]["dict_score"] == 1.0
    assert detail["dict_score"] == 1.0 and detail["dict_terms"] == {"further increases": 1}
    assert client.get("/api/tone/baseline").json()["metrics"] == {"statements": 1}


def test_backtest(client: TestClient) -> None:
    body = client.get("/api/backtest").json()
    assert body["metrics"]["next_day"]["n"] == 1


def test_taylor(client: TestClient) -> None:
    row = client.get("/api/taylor").json()[0]
    assert row["taylor_rate"] == 9.6 and row["gap"] == -8.39


def test_alerts_with_filters(client: TestClient) -> None:
    assert [a["date"] for a in client.get("/api/alerts").json()] == ["2022-07-05", "2008-10-08"]
    assert len(client.get("/api/alerts?kind=inversion").json()) == 1
    assert len(client.get("/api/alerts?start=2010-01-01").json()) == 1
    assert client.get("/api/alerts?kind=bogus").status_code == 422


def test_backtest_404_when_empty(engine: Engine) -> None:
    def override() -> Iterator[Session]:
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    try:
        assert TestClient(app).get("/api/backtest").status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_curve_history_is_a_running_total(client: TestClient) -> None:
    body = client.get("/api/curve").json()
    assert body["maturities"] == ["3M", "20Y"]
    # Level scores 2.0, -0.5, 1.0 add up to 2.0, 1.5, 2.5.
    assert [h["level"] for h in body["history"]] == [2.0, 1.5, 2.5]
    assert [h["slope"] for h in body["history"]] == [1.0, 2.0, 3.0]
    # Thinning keeps every 2nd point plus the last one.
    thin = client.get("/api/curve?max_points=10").json()["history"]
    assert len(thin) == 3


def test_curve_history_adds_back_the_daily_drift(client: TestClient, engine: Engine) -> None:
    with Session(engine) as s:
        run = s.scalar(select(CurvePcaRun))
        assert run is not None
        run.metrics = {**run.metrics, "daily_drift": {"level": 0.5, "slope": 0.0, "curvature": 0.0}}
        s.commit()
    # Level scores 2.0, -0.5, 1.0 plus 0.5 each day: 2.5, 0.0, 1.5 -> totals 2.5, 2.5, 4.0.
    body = client.get("/api/curve").json()
    assert [h["level"] for h in body["history"]] == [2.5, 2.5, 4.0]


def test_curve_404_when_empty(engine: Engine) -> None:
    def override() -> Iterator[Session]:
        with Session(engine) as s:
            yield s

    app.dependency_overrides[get_session] = override
    try:
        assert TestClient(app).get("/api/curve").status_code == 404
        assert TestClient(app).get("/api/tone/baseline").status_code == 404
        assert TestClient(app).get("/api/taylor/estimate").status_code == 404
    finally:
        app.dependency_overrides.clear()


def test_taylor_estimate(client: TestClient) -> None:
    body = client.get("/api/taylor/estimate").json()
    assert body["samples"]["ex_zlb"]["n"] == 200
    assert body["rolling"] == [
        {
            "window_end": "2020-01-01",
            "n": 90,
            "rho": 0.9,
            "rho_se": 0.01,
            "beta": None,  # rho >= 1 in that window would leave no long-run rule
            "beta_se": None,
            "gamma": None,
            "gamma_se": None,
        }
    ]
    # June 2022: pi 4.8, u 3.6, u* 4.4, so x = 2 x 0.8 = 1.6.
    # Implied = 1.0 + 1.5 x 4.8 + 0.5 x 1.6 = 1.0 + 7.2 + 0.8 = 9.0
    assert body["implied"][0]["implied"] == pytest.approx(9.0)
