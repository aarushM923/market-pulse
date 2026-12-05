"""Backtest: trading-day lookup across holidays, skips, metrics and a known correlation."""

import datetime as dt

import numpy as np
import pytest

from marketpulse.analysis import backtest as bt

D = dt.date


def holiday_calendar() -> bt.TradingCalendar:
    # FRED's DGS2 around July 4 2023: the holiday is present with a missing value.
    return bt.TradingCalendar(
        {
            D(2023, 6, 30): 4.87,
            D(2023, 7, 3): 4.94,
            D(2023, 7, 4): None,
            D(2023, 7, 5): 4.99,
            D(2023, 7, 6): 4.99,
            D(2023, 7, 7): 4.94,
        }
    )


def test_to_bps() -> None:
    assert bt.to_bps(0.12) == 12.0
    assert bt.to_bps(4.99 - 4.94) == 5.0  # float noise removed
    assert bt.to_bps(-0.255) == -25.5


def test_next_trading_day_skips_holiday_and_weekend() -> None:
    cal = holiday_calendar()
    assert cal.next_day(D(2023, 7, 3)) == D(2023, 7, 5)  # July 4 has no close
    assert cal.next_day(D(2023, 6, 30)) == D(2023, 7, 3)  # Friday -> Monday
    assert cal.next_day(D(2023, 7, 7)) is None
    assert cal.prev_day(D(2023, 7, 5)) == D(2023, 7, 3)
    assert cal.prev_day(D(2023, 6, 30)) is None


def test_tone_shifts_use_previous_statement() -> None:
    out = bt.tone_shifts([(D(2020, 3, 3), -0.6), (D(2020, 1, 29), 0.0), (D(2020, 3, 15), -0.9)])
    assert [(d, round(s, 6)) for d, _, _, s in out] == [
        (D(2020, 3, 3), -0.6),
        (D(2020, 3, 15), -0.3),
    ]


def test_build_events_moves_and_skips() -> None:
    cal = holiday_calendar()
    statements = [
        (D(2023, 6, 14), True, 0.1),  # first statement: no shift, so not an event
        (D(2023, 6, 30), True, 0.3),  # event: t=6/30, next=7/3, no earlier close
        (D(2023, 7, 3), False, 0.0),  # event across the holiday: next is 7/5
        (D(2023, 7, 4), False, 0.2),  # no close on the event day -> skipped
        (D(2023, 7, 7), True, 0.5),  # no next-day close -> skipped
    ]
    rows, skipped = bt.build_events(statements, cal)
    assert [r.meeting_date for r in rows] == ["2023-06-30", "2023-07-03"]
    first, second = rows
    assert first.tone_shift == pytest.approx(0.2)
    assert first.next_day_bps == 7.0  # 100 * (4.94 - 4.87)
    assert first.same_day_bps is None
    assert second.next_trading_day == "2023-07-05"
    assert second.next_day_bps == 5.0  # 100 * (4.99 - 4.94)
    assert second.same_day_bps == 7.0  # 100 * (4.94 - 4.87)
    assert not second.is_scheduled
    assert skipped == [
        {"meeting_date": "2023-07-04", "reason": "no DGS2 close on event day"},
        {"meeting_date": "2023-07-07", "reason": "no next-day close"},
    ]


def test_hit_rate_hand_example() -> None:
    x = [0.2, -0.1, 0.0, 0.3, -0.4]
    y = [5.0, -2.0, 9.0, -1.0, 0.0]
    # Counted: both shift and move nonzero -> (0.2, 5), (-0.1, -2), (0.3, -1).
    # Matches: the first two. Hit rate = 2 / 3.
    assert bt.hit_rate(x, y) == (2 / 3, 2, 3)


def test_hit_rate_is_fair_when_yields_often_do_not_move() -> None:
    # Pure noise where 30% of moves are exactly 0 bps: the rate must still be near 50%.
    rng = np.random.default_rng(3)
    x = rng.normal(size=4000)
    y = np.where(rng.random(4000) < 0.3, 0.0, rng.normal(size=4000))
    rate, _, n = bt.hit_rate(x.tolist(), y.tolist())
    assert n < 3000 and rate == pytest.approx(0.5, abs=0.03)


def test_ols_slope_hand_example() -> None:
    x = np.array([0.0, 1.0, 2.0])
    y = np.array([1.0, 3.0, 5.0])  # y = 1 + 2x
    assert bt.ols_slope(x, y) == pytest.approx(2.0)


def test_bootstrap_is_reproducible_with_seed_42() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(size=60)
    y = 3 * x + rng.normal(size=60)
    assert bt.bootstrap_slope_ci(x, y) == bt.bootstrap_slope_ci(x, y)
    lo, hi = bt.bootstrap_slope_ci(x, y)
    assert lo < 3 < hi


def test_recovers_known_correlation_on_synthetic_data() -> None:
    # y = x + noise with var(x) = var(noise) = 1: true correlation is 1/sqrt(2) = 0.707,
    # true slope is 1.0, and the true hit rate is 1/2 + asin(0.707)/pi = 0.75.
    rng = np.random.default_rng(123)
    x = rng.normal(size=5000)
    y = x + rng.normal(size=5000)
    m = bt.compute_metrics(x.tolist(), y.tolist())
    assert m["n"] == 5000
    assert m["pearson_r"] == pytest.approx(1 / np.sqrt(2), abs=0.02)
    assert m["pearson_p"] < 1e-6
    assert m["slope_bps_per_unit"] == pytest.approx(1.0, abs=0.05)
    assert m["slope_ci_low"] < 1.0 < m["slope_ci_high"]
    assert m["hit_rate"] == pytest.approx(0.75, abs=0.02)


def test_no_relationship_gives_insignificant_result() -> None:
    rng = np.random.default_rng(7)
    m = bt.compute_metrics(rng.normal(size=250).tolist(), rng.normal(size=250).tolist())
    assert abs(m["pearson_r"]) < 0.15 and m["pearson_p"] > 0.01


def test_degenerate_sample_returns_none_metrics() -> None:
    m = bt.compute_metrics([0.1, 0.1, 0.1], [1.0, 2.0, 3.0])
    assert m["pearson_r"] is None and m["n"] == 3


def test_analyze_has_subperiods() -> None:
    rng = np.random.default_rng(1)
    rows = [
        bt.EventRow(
            meeting_date=f"{year}-0{k + 1}-15",
            is_scheduled=True,
            tone=0.0,
            prev_tone=0.0,
            tone_shift=float(rng.normal()),
            prev_trading_day=None,
            next_trading_day=None,
            close_prev=None,
            close_t=None,
            close_next=None,
            same_day_bps=float(rng.normal()),
            next_day_bps=float(rng.normal()),
        )
        for year in range(2001, 2025)
        for k in range(3)
    ]
    out = bt.analyze(rows)
    assert out["next_day"]["n"] == 72
    assert out["subperiods"]["2000-2008"]["next_day"]["n"] == 24  # 2001-2008: 8 years x 3
    assert out["subperiods"]["2009-2019"]["next_day"]["n"] == 33  # 11 years x 3
    assert out["subperiods"]["2020-today"]["same_day"]["n"] == 15  # 2020-2024: 5 years x 3


# --------------------------------------------------------------------------- SPEC 8.2.1


def event(
    date: str, shift: float, next_day: float | None, same_day: float | None = 0.5
) -> bt.EventRow:
    return bt.EventRow(
        meeting_date=date,
        is_scheduled=True,
        tone=0.0,
        prev_tone=0.0,
        tone_shift=shift,
        prev_trading_day=None,
        next_trading_day=None,
        close_prev=None,
        close_t=None,
        close_next=None,
        same_day_bps=same_day,
        next_day_bps=next_day,
    )


def test_out_of_sample_hand_example() -> None:
    # Training (up to 2014): x = -1, 0, 1 and y = -2, 0, 2, so a = 0, b = 2, mean y = 0.
    # Test (2015 on): x = 1, -1 and y = 1, -3, so predictions are 2 and -2.
    # Model error: (1 - 2)^2 + (-3 + 2)^2 = 2. Benchmark error: 1^2 + 3^2 = 10.
    # R2_oos = 1 - 2/10 = 0.8. Both predicted signs match the actual signs: 2 of 2.
    rows = [
        event("2010-01-27", -1.0, -2.0),
        event("2012-01-25", 0.0, 0.0),
        event("2014-12-17", 1.0, 2.0),
        event("2015-01-28", 1.0, 1.0),
        event("2016-01-27", -1.0, -3.0),
    ]
    o = bt.out_of_sample(rows)
    assert (o["n_train"], o["n_test"]) == (3, 2)
    assert o["intercept"] == pytest.approx(0.0, abs=1e-12)
    assert o["slope"] == pytest.approx(2.0)
    assert o["r2_oos"] == pytest.approx(0.8)
    assert (o["hits"], o["hit_n"]) == (2, 2)


def test_out_of_sample_needs_both_sides() -> None:
    assert bt.out_of_sample([event("2010-01-27", 1.0, 1.0)])["r2_oos"] is None


def test_metrics_include_newey_west_and_permutation() -> None:
    rng = np.random.default_rng(5)
    x = rng.normal(size=230)
    m = bt.compute_metrics(x.tolist(), (2 * x + rng.normal(size=230)).tolist())
    assert m["nw_lag"] == 4
    assert m["nw_slope"] == pytest.approx(m["slope_bps_per_unit"])  # same OLS slope
    assert m["nw_p"] < 0.001 and m["permutation_p"] == pytest.approx(1 / 10_001)


def test_holm_family_has_the_eight_preregistered_tests() -> None:
    rng = np.random.default_rng(2)
    rows = [
        event(f"{year}-0{k + 1}-15", float(rng.normal()), float(rng.normal()), float(rng.normal()))
        for year in range(2001, 2025)
        for k in range(3)
    ]
    out = bt.analyze(rows)
    family = out["holm"]
    assert len(family) == 8
    assert {(h["sample"], h["window"]) for h in family} == {
        (s, w)
        for s in ("all", "2000-2008", "2009-2019", "2020-today")
        for w in ("next_day", "same_day")
    }
    # Holm never lowers a p-value.
    assert all(h["holm_p"] >= h["pearson_p"] for h in family)
    assert out["out_of_sample"]["n_test"] == 30  # 2015-2024: 10 years x 3
