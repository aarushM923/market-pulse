"""Estimated Taylor rule (SPEC 8.7): hand-checked long-run transform and delta method,
synthetic recovery, near-zero filtering, chair samples and rolling windows."""

import datetime as dt
from dataclasses import dataclass
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marketpulse.analysis import taylor_estimate as te
from marketpulse.analysis.taylor import months_back
from marketpulse.models import TaylorEstimate, TaylorMonthly

D = dt.date
SYNTHETIC_START = D(1850, 1, 1)  # 2,000 months of made-up history


@dataclass
class Row:
    month: dt.date
    core_pce_yoy: float
    unemployment: float
    u_star: float
    actual_rate: float | None


def test_long_run_transform_and_delta_method_hand_example() -> None:
    # c = 0.2, rho = 0.8, b_pi = 0.3, b_x = 0.1; 1 - rho = 0.2.
    # alpha = 0.2 / 0.2 = 1.0, beta = 0.3 / 0.2 = 1.5, gamma = 0.1 / 0.2 = 0.5.
    # Covariance: Var(rho) = 0.01, Var(b_pi) = 0.0004, everything else 0.
    # beta: g = (0, 0.3 / 0.04, 1 / 0.2, 0) = (0, 7.5, 5, 0);
    #       Var = 7.5^2 x 0.01 + 5^2 x 0.0004 = 0.5625 + 0.01 = 0.5725.
    # alpha: g = (5, 0.2 / 0.04, 0, 0) = (5, 5, 0, 0); Var = 25 x 0.01 = 0.25, SE 0.5.
    # gamma: g = (0, 0.1 / 0.04, 0, 5) = (0, 2.5, 0, 5); Var = 6.25 x 0.01 = 0.0625, SE 0.25.
    coef = np.array([0.2, 0.8, 0.3, 0.1])
    cov = np.diag([0.0, 0.01, 0.0004, 0.0])
    lr = te.long_run(coef, cov)
    assert lr is not None
    assert lr["alpha"] == pytest.approx({"estimate": 1.0, "se": 0.5})
    assert lr["beta"] == pytest.approx({"estimate": 1.5, "se": np.sqrt(0.5725)})
    assert lr["gamma"] == pytest.approx({"estimate": 0.5, "se": 0.25})


def test_long_run_is_undefined_when_rho_reaches_one() -> None:
    assert te.long_run(np.array([0.1, 1.0, 0.2, 0.1]), np.eye(4)) is None
    assert te.long_run(np.array([0.1, 1.05, 0.2, 0.1]), np.eye(4)) is None


def synthetic_rows(
    n: int = 2000,
    rho: float = 0.85,
    alpha: float = 1.0,
    beta: float = 1.5,
    gamma: float = 0.5,
    noise: float = 0.05,
    seed: int = 42,
    start: dt.date = SYNTHETIC_START,
) -> list[Row]:
    """Monthly data generated from the smoothed rule with known coefficients (SPEC 8.8)."""
    rng = np.random.default_rng(seed)
    rows = []
    pi, gap, i = 2.5, 0.0, 4.0
    month = start
    for _ in range(n):
        pi = 2.5 + 0.9 * (pi - 2.5) + rng.normal(0, 0.3)
        gap = 0.9 * gap + rng.normal(0, 0.5)
        i = rho * i + (1 - rho) * (alpha + beta * pi + gamma * gap) + rng.normal(0, noise)
        # The code builds x = 2 (u* - u); choose u* = 5 and u = 5 - gap / 2 so x = gap.
        rows.append(Row(month, pi, 5 - gap / 2, 5.0, i))
        month = months_back(month, -1)  # one month later
    return rows


def test_recovers_known_coefficients_from_synthetic_data() -> None:
    est = te.estimate(te.build_observations(synthetic_rows()))
    assert est["n"] == 1999  # the first month has no previous month
    assert est["reduced"]["rho"]["estimate"] == pytest.approx(0.85, abs=0.1)
    lr = est["long_run"]
    assert lr["alpha"]["estimate"] == pytest.approx(1.0, abs=0.1)
    assert lr["beta"]["estimate"] == pytest.approx(1.5, abs=0.1)
    assert lr["gamma"]["estimate"] == pytest.approx(0.5, abs=0.1)
    assert est["rho_in_expected_range"] and not est["undefined"]


def test_build_observations_needs_the_previous_month() -> None:
    rows = [
        Row(D(2020, 1, 1), 2.0, 4.0, 4.5, 1.5),
        Row(D(2020, 2, 1), 2.1, 4.0, 4.5, 1.6),
        Row(D(2020, 4, 1), 2.2, 4.0, 4.5, 1.7),  # March missing: no observation for April
        Row(D(2020, 5, 1), 2.3, 3.0, 4.5, None),  # no rate: skipped
    ]
    obs = te.build_observations(rows)
    assert [o.month for o in obs] == [D(2020, 2, 1)]
    assert (obs[0].i, obs[0].i_lag) == (1.6, 1.5)
    assert obs[0].x == pytest.approx(1.0)  # 2 x (4.5 - 4.0)


def test_ex_zlb_drops_near_zero_months_but_keeps_their_lag() -> None:
    obs = [
        te.MonthObs(D(2015, 11, 1), 0.12, 0.13, 1.3, 0.0),
        te.MonthObs(D(2015, 12, 1), 0.24, 0.12, 1.3, 0.0),  # below 0.25: dropped
        te.MonthObs(D(2016, 1, 1), 0.34, 0.24, 1.3, 0.0),  # kept, with a near-zero lag
    ]
    assert [o.month for o in te.ex_zlb(obs)] == [D(2016, 1, 1)]


def test_chair_boundaries() -> None:
    _, start, end = te.CHAIRS[1]  # Bernanke
    assert te.in_chair(D(2006, 2, 1), start, end) and te.in_chair(D(2014, 1, 1), start, end)
    assert not te.in_chair(D(2006, 1, 1), start, end)
    assert not te.in_chair(D(2014, 2, 1), start, end)


def test_short_sample_returns_no_coefficients() -> None:
    est = te.estimate(te.build_observations(synthetic_rows(n=6)))
    assert est["reduced"] is None and est["too_few_months"]


def history_rows() -> list[Row]:
    """2000-2024 with a near-zero stretch in 2009-2015, like the real data."""
    rows = synthetic_rows(n=300, start=D(2000, 1, 1), seed=7)
    out = []
    for r in rows:
        zero = D(2009, 1, 1) <= r.month <= D(2015, 11, 1)
        out.append(
            Row(r.month, r.core_pce_yoy, r.unemployment, r.u_star, 0.1 if zero else r.actual_rate)
        )
    return out


def test_analyze_taylor_samples_and_rolling_windows() -> None:
    result = te.analyze_taylor(history_rows())
    s = result["samples"]
    assert s["full"]["n"] == 299
    assert s["ex_zlb"]["n"] == 299 - 83  # Jan 2009 to Nov 2015 is 83 months
    # Bernanke without near-zero months: Feb 2006 to Dec 2008 = 11 + 12 + 12 = 35 months.
    assert s["bernanke"]["n"] == 35 and s["bernanke"]["too_few_months"]
    assert s["yellen"]["n"] == 26 and s["yellen"]["too_few_months"]  # Dec 2015 to Jan 2018
    windows = result["rolling"]
    assert windows and all(w["n"] >= te.ROLLING_MIN for w in windows)
    # A window ending in 2014 covers 2005-2014: only about 4 usable years, so it is skipped.
    assert D(2014, 6, 1) not in {w["window_end"] for w in windows}


def test_run_taylor_estimate_stores_and_reports(session: Session, tmp_path: Path) -> None:
    for r in history_rows():
        session.add(
            TaylorMonthly(
                month=r.month,
                core_pce_yoy=r.core_pce_yoy,
                unemployment=r.unemployment,
                u_star=r.u_star,
                u_star_carried=False,
                taylor_rate=0.0,
                actual_rate=r.actual_rate,
                gap=None,
            )
        )
    session.commit()
    result = te.run_taylor_estimate(session)
    n_rolling = len(result["rolling"])
    assert session.scalar(select(func.count()).select_from(TaylorEstimate)) == 6 + n_rolling
    te.run_taylor_estimate(session)  # rerun replaces instead of adding
    assert session.scalar(select(func.count()).select_from(TaylorEstimate)) == 6 + n_rolling

    text = te.write_taylor_report(result, out_dir=tmp_path).read_text()
    assert "Without near-zero months (primary)" in text
    assert "too few months to trust" in text  # Yellen
    assert "rolling windows were estimated" in text


def test_run_taylor_estimate_needs_the_taylor_table(session: Session) -> None:
    with pytest.raises(RuntimeError, match="marketpulse taylor"):
        te.run_taylor_estimate(session)


def test_implied_target() -> None:
    lr = {"alpha": {"estimate": 1.0}, "beta": {"estimate": 1.5}, "gamma": {"estimate": 0.5}}
    assert te.implied_target(lr, pi=2.0, x=-1.0) == pytest.approx(1 + 3 - 0.5)  # 3.5
    assert te.implied_target(None, 2.0, 0.0) is None
