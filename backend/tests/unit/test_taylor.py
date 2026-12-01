"""Taylor rule: hand-computed values, YoY inflation, u* carry-forward, no zero floor."""

import datetime as dt

import pytest

from marketpulse.analysis import taylor

D = dt.date


def test_rule_at_target_and_full_employment_is_4() -> None:
    # pi = 2, u = u*: i = 2 + 2 + 0.5*0 + 0 = 4.0
    assert taylor.taylor_rate(pi=2.0, u=4.5, u_star=4.5) == pytest.approx(4.0)


def test_rule_spec_example_is_9_5() -> None:
    # pi = 5, u = 3.5, u* = 4.5: 2 + 5 + 0.5*3 + 0.5*2*1 = 2 + 5 + 1.5 + 1.0 = 9.5
    assert taylor.taylor_rate(pi=5.0, u=3.5, u_star=4.5) == pytest.approx(9.5)


def test_rule_goes_negative_without_floor() -> None:
    # pi = 1, u = 10, u* = 5: 2 + 1 - 0.5 + 0.5*2*(-5) = 2.5 - 5 = -2.5
    assert taylor.taylor_rate(pi=1.0, u=10.0, u_star=5.0) == pytest.approx(-2.5)


def test_yoy_percent() -> None:
    assert taylor.yoy_percent(105.0, 100.0) == pytest.approx(5.0)
    assert taylor.yoy_percent(99.0, 100.0) == pytest.approx(-1.0)


def test_months_back_and_quarter_start() -> None:
    assert taylor.months_back(D(2021, 3, 1), 12) == D(2020, 3, 1)
    assert taylor.months_back(D(2021, 1, 1), 1) == D(2020, 12, 1)
    assert taylor.quarter_start(D(2021, 5, 1)) == D(2021, 4, 1)
    assert taylor.quarter_start(D(2021, 12, 1)) == D(2021, 10, 1)


def test_compute_taylor_monthly_rows() -> None:
    pce = {D(2020, 1, 1): 100.0, D(2020, 2, 1): 100.0, D(2021, 1, 1): 103.0, D(2021, 2, 1): 105.0}
    unrate = {D(2021, 1, 1): 6.0, D(2021, 2, 1): 4.0}
    nrou = {D(2021, 1, 1): 4.5}  # Q1 2021
    dff = {D(2021, 1, 4): 0.08, D(2021, 1, 5): 0.10, D(2021, 2, 1): 0.07}
    rows = taylor.compute_taylor(pce, unrate, nrou, dff, start=D(2021, 1, 1))
    jan, feb = rows
    # Jan: pi = 3, u = 6, u* = 4.5 -> 2 + 3 + 0.5 + (4.5 - 6) = 4.0
    assert jan.core_pce_yoy == pytest.approx(3.0)
    assert jan.taylor_rate == pytest.approx(4.0)
    assert jan.actual_rate == pytest.approx(0.09)  # average of 0.08 and 0.10
    assert jan.gap == pytest.approx(0.09 - 4.0)
    # Feb: pi = 5, u = 4, u* = 4.5 -> 2 + 5 + 1.5 + 0.5 = 9.0
    assert feb.taylor_rate == pytest.approx(9.0)
    assert not feb.u_star_carried


def test_missing_nrou_quarter_is_carried_forward_and_flagged() -> None:
    pce = {D(2020, 7, 1): 100.0, D(2021, 7, 1): 102.0}
    rows = taylor.compute_taylor(
        pce, {D(2021, 7, 1): 4.0}, {D(2021, 4, 1): 4.4}, {}, start=D(2021, 1, 1)
    )
    assert rows[0].u_star == 4.4 and rows[0].u_star_carried
    assert rows[0].actual_rate is None and rows[0].gap is None


def test_month_without_year_ago_value_is_skipped() -> None:
    rows = taylor.compute_taylor(
        {D(2021, 1, 1): 100.0}, {D(2021, 1, 1): 4.0}, {D(2021, 1, 1): 4.0}, {}, start=D(2021, 1, 1)
    )
    assert rows == []
