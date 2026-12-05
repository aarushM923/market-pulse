"""Hand-checked tests for analysis/stats.py, plus cross-checks against statsmodels (SPEC 8.8)."""

import numpy as np
import pytest
import statsmodels.api as sm
from statsmodels.stats.multitest import multipletests

from marketpulse.analysis import stats as st


def test_newey_west_lag_rule() -> None:
    # floor(4 (n/100)^(2/9)): 4 for n from 100 to 272, 5 from 273.
    assert [st.newey_west_lag(n) for n in (50, 100, 200, 272, 273)] == [3, 4, 4, 4, 5]


def test_newey_west_cov_hand_example() -> None:
    # Mean-only regression of y = [1, 3, 2, 6]: mean 3, residuals e = [-2, 0, -1, 3], X'X = 4.
    # Gamma_0 = 4 + 0 + 1 + 9 = 14.
    # Gamma_1 = e2 e1 + e3 e2 + e4 e3 = 0 + 0 - 3 = -3, weight 1 - 1/2 = 0.5.
    # S = 14 + 0.5 (-3 - 3) = 11, so V = 11 / 16 = 0.6875. With lag 0: 14 / 16 = 0.875.
    X = np.ones((4, 1))
    e = np.array([-2.0, 0.0, -1.0, 3.0])
    assert st.newey_west_cov(X, e, lag=1)[0, 0] == pytest.approx(0.6875)
    assert st.newey_west_cov(X, e, lag=0)[0, 0] == pytest.approx(0.875)


def test_ols_hand_example() -> None:
    # y = 1 + 2x exactly, so the fit must return (1, 2) with zero residuals.
    x = np.array([0.0, 1.0, 2.0, 3.0])
    fit = st.ols(np.column_stack([np.ones(4), x]), 1 + 2 * x)
    assert fit.coef == pytest.approx([1.0, 2.0])
    assert np.allclose(fit.resid, 0)


def test_slope_newey_west_matches_statsmodels() -> None:
    rng = np.random.default_rng(42)
    n = 230
    x = rng.normal(size=n)
    # Errors that are correlated over time (AR(1)), the case Newey-West exists for.
    e = np.zeros(n)
    for t in range(1, n):
        e[t] = 0.5 * e[t - 1] + rng.normal()
    y = 0.3 * x + e
    ours = st.slope_newey_west(x, y)
    ref = sm.OLS(y, sm.add_constant(x)).fit(
        cov_type="HAC", cov_kwds={"maxlags": 4, "use_correction": False}
    )
    assert ours["nw_lag"] == 4
    assert ours["nw_slope"] == pytest.approx(ref.params[1])
    assert ours["nw_se"] == pytest.approx(ref.bse[1])
    assert ours["nw_p"] == pytest.approx(ref.pvalues[1])


def test_slope_newey_west_degenerate_sample() -> None:
    assert st.slope_newey_west([1.0, 1.0, 1.0], [1.0, 2.0, 3.0])["nw_p"] is None


def test_pearson_r_hand_example() -> None:
    # x = [1, 2, 3], y = [1, 3, 2]: deviations (-1, 0, 1) and (-1, 1, 0).
    # r = (1 + 0 + 0) / sqrt(2 * 2) = 0.5
    assert st.pearson_r(np.array([1.0, 2, 3]), np.array([1.0, 3, 2])) == pytest.approx(0.5)


def test_permutation_pvalue_small_exact_case() -> None:
    # x = y = [1, 2, 3]. Of the 6 orderings of x, two give |r| = 1 (the real one and the
    # reverse) and four give |r| = 0.5. So the exact p-value is 2 / 6 = 1/3; random
    # shuffles should land close to it.
    p = st.permutation_pvalue([1.0, 2.0, 3.0], [1.0, 2.0, 3.0])
    assert p == pytest.approx(1 / 3, abs=0.015)


def test_permutation_pvalue_strong_link_and_reproducible() -> None:
    rng = np.random.default_rng(0)
    x = rng.normal(size=60)
    y = x + 0.1 * rng.normal(size=60)
    # No shuffle comes close to r = 0.99, so p is the smallest possible: 1 / 10,001.
    assert st.permutation_pvalue(x, y) == pytest.approx(1 / 10_001)
    noise = rng.normal(size=60)
    assert st.permutation_pvalue(x, noise) == st.permutation_pvalue(x, noise)  # seed 42
    assert st.permutation_pvalue([1.0, 1.0, 1.0], [1.0, 2.0, 3.0]) is None


def test_holm_hand_example() -> None:
    # Sorted: 0.01, 0.03, 0.04 with m = 3.
    # 3 x 0.01 = 0.03; 2 x 0.03 = 0.06; 1 x 0.04 = 0.04, raised to 0.06 to keep the order.
    assert st.holm_adjust([0.01, 0.04, 0.03]) == pytest.approx([0.03, 0.06, 0.06])


def test_holm_skips_missing_tests_and_caps_at_one() -> None:
    assert st.holm_adjust([0.01, None, 0.04]) == [pytest.approx(0.02), None, pytest.approx(0.04)]
    assert st.holm_adjust([0.6, 0.7]) == [1.0, 1.0]


def test_holm_matches_statsmodels() -> None:
    p = np.random.default_rng(42).uniform(0, 0.2, size=8)
    expected = multipletests(p, method="holm")[1]
    assert st.holm_adjust(p.tolist()) == pytest.approx(expected.tolist())


def test_bootstrap_ci_percentiles() -> None:
    # 0..100: the 2.5th and 97.5th percentiles are 2.5 and 97.5.
    assert st.bootstrap_ci(list(range(101))) == pytest.approx((2.5, 97.5))
