"""Yield-curve PCA (SPEC 8.5): hand-checked eigen-decomposition, sign convention, a pure
parallel-shift curve, event alignment, and a full run on synthetic data."""

import datetime as dt
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marketpulse.analysis import curve_pca as cp
from marketpulse.models import CurveFactor, FomcStatement, Observation, Series, ToneScore

D = dt.date
MATURITIES = np.array([0.25, 0.5, 1, 2, 3, 5, 7, 10, 20])


def test_sorted_eigen_hand_example() -> None:
    # [[4, 2], [2, 4]]: eigenvalues solve (4 - k)^2 = 4, so k = 6 or 2.
    # Explained: 6 / 8 = 75% and 2 / 8 = 25%. First eigenvector (1, 1) / sqrt(2).
    values, vectors = cp.sorted_eigen(np.array([[4.0, 2.0], [2.0, 4.0]]))
    assert values == pytest.approx([6.0, 2.0])
    assert (values / values.sum()) == pytest.approx([0.75, 0.25])
    assert np.abs(vectors[:, 0]) == pytest.approx([1 / np.sqrt(2)] * 2)


def test_matches_numpy_svd() -> None:
    # Cross-check (SPEC 8.8): the right singular vectors of the centred data are the same
    # directions, and squared singular values / (n - 1) are the eigenvalues.
    rng = np.random.default_rng(42)
    changes = rng.normal(size=(500, 9)) @ rng.normal(size=(9, 9))
    fit = cp.fit_pca(changes)
    centred = changes - changes.mean(axis=0)
    _, sing, vt = np.linalg.svd(centred, full_matrices=False)
    assert fit["eigenvalues"] == pytest.approx(sing**2 / (len(changes) - 1))
    for j in range(3):
        assert abs(cp.cosine(fit["loadings"][j], vt[j])) == pytest.approx(1.0)


def test_orient_flips_vectors_to_the_convention() -> None:
    level = -np.ones(9) / 3  # sums to a negative number -> flip
    slope = -(MATURITIES - MATURITIES.mean())  # 20y below 3m -> flip
    bump = -np.array([0, 0, 0, 0, 0, 1.0, 0, 0, 0])  # 5y below the ends -> flip
    out = cp.orient(np.vstack([level, slope, bump]))
    assert out[0].sum() > 0
    assert out[1][cp.I_20Y] > out[1][cp.I_3M]
    assert out[2][cp.I_5Y] > (out[2][cp.I_3M] + out[2][cp.I_20Y]) / 2
    assert np.array_equal(cp.orient(out), out)  # already oriented: unchanged


def test_parallel_shifts_give_one_factor_with_equal_loadings() -> None:
    # Every maturity moves by the same amount each day: a pure level factor.
    moves = np.random.default_rng(1).normal(size=300)
    changes = np.tile(moves[:, None], (1, 9))
    fit = cp.fit_pca(changes)
    assert fit["explained"][0] == pytest.approx(1.0)
    assert fit["loadings"][0] == pytest.approx(np.full(9, 1 / 3))  # 1 / sqrt(9)


def test_factor_score_hand_example() -> None:
    # Loadings 1/3 on each of 9 maturities; changes of +3 and -3 bps everywhere (mean 0).
    # Score = 9 x (1/3 x 3) = 9, and -9.
    changes = np.array([[3.0] * 9, [-3.0] * 9])
    scores = cp.factor_scores(changes, changes.mean(axis=0), np.full((1, 9), 1 / 3))
    assert scores[:, 0] == pytest.approx([9.0, -9.0])


def test_curve_matrix_keeps_only_complete_days_and_changes_in_bps() -> None:
    series = {s: {D(2020, 1, 2): 1.0, D(2020, 1, 3): 1.1} for s in cp.CURVE_SERIES}
    series["DGS20"][D(2020, 1, 6)] = 1.5  # only one maturity on this day: dropped
    series["DGS5"][D(1999, 12, 31)] = 1.0
    dates, levels = cp.curve_matrix(series)
    assert dates == [D(2020, 1, 2), D(2020, 1, 3)]
    days, changes = cp.daily_changes(dates, levels)
    assert days == [D(2020, 1, 3)]
    assert changes[0] == pytest.approx([10.0] * 9)  # 1.1% - 1.0% = 10 bps


def test_event_tests_align_same_day_and_next_day() -> None:
    days = [D(2020, 1, d) for d in (2, 3, 6, 7, 8, 9)]
    # Column 0 (level) is 10 x the day number so we can see which day was picked.
    scores = np.array([[10.0 * d.day, 0.0, 0.0] for d in days])
    shifts = [
        (D(2020, 1, 3), 0.1),
        (D(2020, 1, 4), 0.2),
        (D(2020, 1, 7), -0.3),
        (D(2020, 1, 9), 0.4),
    ]
    tests, skipped = cp.event_tests(shifts, days, scores)
    assert skipped == [{"meeting_date": "2020-01-04", "reason": "not on the curve calendar"}]
    by_key = {(t["factor"], t["window"]): t for t in tests}
    assert len(tests) == 6
    assert by_key[("level", "same_day")]["n"] == 3  # 1/3, 1/7, 1/9
    assert by_key[("level", "next_day")]["n"] == 2  # 1/9 is the last curve day


def synthetic_curve(n_days: int = 2000, seed: int = 42) -> dict[str, dict[dt.date, float]]:
    """Yields built from known level, slope and curvature shocks plus a little noise."""
    rng = np.random.default_rng(seed)
    days = []
    day = D(2008, 1, 2)
    while len(days) < n_days:
        if day.weekday() < 5:
            days.append(day)
        day += dt.timedelta(days=1)
    slope_shape = (MATURITIES - 5) / 10
    bump = np.exp(-((np.log(MATURITIES) - np.log(5)) ** 2))
    shocks = (
        rng.normal(0, 6, (n_days, 1))
        + rng.normal(0, 3, (n_days, 1)) * slope_shape
        + rng.normal(0, 1.5, (n_days, 1)) * bump
        + rng.normal(0, 0.3, (n_days, 9))
    )
    levels = 3.0 + np.cumsum(shocks, axis=0) / 100  # bps -> percent
    return {
        s: {d: float(levels[i, j]) for i, d in enumerate(days)}
        for j, s in enumerate(cp.CURVE_SERIES)
    }


def test_analyze_curve_recovers_three_factors() -> None:
    series = synthetic_curve()
    days = sorted(series["DGS2"])
    shifts = [(days[i], float(np.sin(i))) for i in range(5, len(days), 40)]
    out = cp.analyze_curve(series, shifts)
    m = out["metrics"]
    assert m["sanity_ok"] and m["top3_share"] > 0.95
    assert out["explained"][0] > 0.7
    assert all(c is not None and c > 0.9 for c in m["subsample_cosine"].values())
    assert m["event_tests"] is not None and len(m["event_tests"]) == 6
    # Scores plus the daily drift add up to the raw projection of the total change.
    days_, changes = cp.daily_changes(*cp.curve_matrix(series))
    level = np.array(out["loadings"]["level"])
    total = float(out["scores"][:, 0].sum()) + len(days_) * m["daily_drift"]["level"]
    assert total == pytest.approx(float((changes @ level).sum()))


def test_failed_sanity_check_skips_event_tests() -> None:
    # Pure noise: nine independent yields, so three factors explain about 3/9 of the variance.
    rng = np.random.default_rng(3)
    days = [D(2010, 1, 1) + dt.timedelta(days=i) for i in range(400)]
    levels = np.cumsum(rng.normal(size=(400, 9)), axis=0) / 100
    series = {
        s: {d: float(levels[i, j]) for i, d in enumerate(days)}
        for j, s in enumerate(cp.CURVE_SERIES)
    }
    out = cp.analyze_curve(series, [(days[10], 0.5)])
    assert not out["metrics"]["sanity_ok"]
    assert out["metrics"]["event_tests"] is None
    assert "below 90%" in out["metrics"]["note"]


def test_too_little_data_raises() -> None:
    with pytest.raises(RuntimeError, match="ingest fred"):
        cp.analyze_curve({s: {} for s in cp.CURVE_SERIES}, [])


def test_run_curve_stores_and_reports(session: Session, tmp_path: Path) -> None:
    series = synthetic_curve(n_days=600)
    for s, values in series.items():
        session.add(Series(id=s, title=s, units="Percent", frequency="D"))
        session.add_all(Observation(series_id=s, date=d, value=v) for d, v in values.items())
    days = sorted(series["DGS2"])
    for k, i in enumerate(range(10, 600, 30)):
        st = FomcStatement(
            meeting_date=days[i],
            is_scheduled=True,
            url="u",
            raw_html="",
            clean_text="t",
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
                score=float(np.sin(k)),
            )
        )
    session.commit()

    run = cp.run_curve(session)
    assert session.scalar(select(func.count()).select_from(CurveFactor)) == 599
    assert run.metrics["event_tests"] and run.metrics["event_tests"][0]["n"] == 19
    cp.run_curve(session)  # rerun replaces the factor rows instead of adding more
    assert session.scalar(select(func.count()).select_from(CurveFactor)) == 599

    text = cp.write_curve_report(run, out_dir=tmp_path).read_text()
    assert "First three together" in text and "passed" in text
    assert "| level | same day | 19 |" in text


def test_flat_curve_raises_instead_of_dividing_by_zero() -> None:
    days = [D(2010, 1, 1) + dt.timedelta(days=i) for i in range(100)]
    with pytest.raises(RuntimeError, match="never move"):
        cp.analyze_curve({s: dict.fromkeys(days, 2.0) for s in cp.CURVE_SERIES}, [])
