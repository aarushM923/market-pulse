"""Hand-written statistics shared by the quant extensions (SPEC 8.2.1 and 8.8).

Everything here is plain numpy and scipy so each line can be explained in an interview.
The unit tests check each function against a hand-computed value and against statsmodels.

  ols               least squares with any number of regressors
  newey_west_lag    how many neighboring observations Newey-West lets be correlated
  newey_west_cov    coefficient covariance that allows for that correlation
  slope_newey_west  slope of y on x with its Newey-West standard error and p-value
  permutation_pvalue  how often shuffled data gives a correlation as large as the real one
  holm_adjust       corrects a family of p-values for running several tests
  pearson_r         plain correlation, used inside the permutation test and the bootstrap
"""

from __future__ import annotations

import math
from collections.abc import Sequence
from dataclasses import dataclass
from typing import Any

import numpy as np
from scipy import stats

PERMUTATIONS = 10_000
SEED = 42

# Functions accept a plain list of numbers or a numpy array.
Numbers = Sequence[float] | np.ndarray


@dataclass(frozen=True)
class OlsFit:
    coef: np.ndarray  # one coefficient per column of X
    resid: np.ndarray  # y minus fitted values
    X: np.ndarray


def ols(X: np.ndarray, y: np.ndarray) -> OlsFit:
    """Least squares: the coefficients b that minimise the sum of (y - X b) squared.

    Solving the normal equations (X'X) b = X'y gives b. lstsq does the same thing in a
    numerically safer way.
    """
    coef, *_ = np.linalg.lstsq(X, y, rcond=None)
    return OlsFit(coef=coef, resid=y - X @ coef, X=X)


def newey_west_lag(n: int) -> int:
    """Rule-of-thumb lag L = floor(4 (n/100)^(2/9)). Gives 4 for any n from 100 to 272."""
    return int(math.floor(4 * (n / 100) ** (2 / 9)))


def newey_west_cov(X: np.ndarray, resid: np.ndarray, lag: int) -> np.ndarray:
    """Covariance of OLS coefficients that allows errors to be correlated up to `lag` apart.

    V = (X'X)^-1 S (X'X)^-1, where S adds up products of residuals and regressors at
    distance 0, 1, ..., L. Distance l gets weight 1 - l/(L+1) (the Bartlett kernel), which
    keeps V a valid covariance matrix. No small-sample adjustment (SPEC 8.2.1).
    """
    u = X * resid[:, None]  # row t is x_t * e_t
    s = u.T @ u  # Gamma_0: distance 0
    for lag_l in range(1, lag + 1):
        weight = 1.0 - lag_l / (lag + 1)
        gamma = u[lag_l:].T @ u[:-lag_l]  # sum over t of (x_t e_t)(x_{t-l} e_{t-l})'
        s += weight * (gamma + gamma.T)
    bread = np.linalg.inv(X.T @ X)
    return np.asarray(bread @ s @ bread)


def normal_two_sided_p(t: float) -> float:
    """Two-sided p-value for a t-statistic, using the normal distribution (large samples)."""
    return float(2 * stats.norm.sf(abs(t)))


def slope_newey_west(x_in: Numbers, y_in: Numbers, lag: int | None = None) -> dict[str, Any]:
    """Regress y on (1, x). Returns the slope with its Newey-West standard error and p-value."""
    x = np.asarray(x_in, dtype=float)
    y = np.asarray(y_in, dtype=float)
    n = len(x)
    lag = newey_west_lag(n) if lag is None else lag
    empty = {"nw_lag": lag, "nw_slope": None, "nw_se": None, "nw_t": None, "nw_p": None}
    if n < 3 or np.ptp(x) == 0:
        return empty
    X = np.column_stack([np.ones(n), x])
    fit = ols(X, y)
    se = float(np.sqrt(newey_west_cov(X, fit.resid, lag)[1, 1]))
    if se == 0:
        return empty
    t = float(fit.coef[1]) / se
    return {
        "nw_lag": lag,
        "nw_slope": float(fit.coef[1]),
        "nw_se": se,
        "nw_t": t,
        "nw_p": normal_two_sided_p(t),
    }


def pearson_r(x: np.ndarray, y: np.ndarray) -> float:
    """Correlation: covariance of x and y divided by both standard deviations."""
    xd, yd = x - x.mean(), y - y.mean()
    denom = math.sqrt(float(np.dot(xd, xd)) * float(np.dot(yd, yd)))
    return float(np.dot(xd, yd) / denom) if denom > 0 else float("nan")


def permutation_pvalue(
    x_in: Numbers,
    y_in: Numbers,
    permutations: int = PERMUTATIONS,
    seed: int = SEED,
) -> float | None:
    """Two-sided permutation p-value for the Pearson correlation (SPEC 8.2.1, item 2).

    Shuffling x breaks any real link between x and y, so the shuffled correlations show
    what pure chance looks like. p = (1 + shuffles at least as extreme) / (1 + shuffles).
    The +1 counts the real data as one of the arrangements, so p is never exactly 0.
    """
    x = np.asarray(x_in, dtype=float)
    y = np.asarray(y_in, dtype=float)
    if len(x) < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
        return None
    # Standardise once; then r for any shuffle is just a dot product divided by n.
    xs = (x - x.mean()) / x.std()
    ys = (y - y.mean()) / y.std()
    observed = abs(float(np.dot(xs, ys)) / len(x))
    rng = np.random.default_rng(seed)
    shuffled = rng.permuted(np.tile(xs, (permutations, 1)), axis=1)  # each row is one shuffle
    r_perm = np.abs(shuffled @ ys / len(x))
    # A tiny tolerance so a shuffle that ties the observed value counts as "at least as extreme".
    extreme = int(np.sum(r_perm >= observed - 1e-12))
    return (1 + extreme) / (1 + permutations)


def holm_adjust(pvalues: Sequence[float | None]) -> list[float | None]:
    """Holm-Bonferroni adjusted p-values, in the same order as the input (SPEC 8.2.1, item 3).

    Sort the m p-values from smallest to largest. The smallest is multiplied by m, the next
    by m - 1, and so on; each adjusted value is then raised to at least the one before it,
    so the order never flips, and capped at 1. A test that could not be run (None) stays
    None and is not counted in m.
    """
    present = [(i, p) for i, p in enumerate(pvalues) if p is not None]
    m = len(present)
    out: list[float | None] = [None] * len(pvalues)
    running_max = 0.0
    for rank, (i, p) in enumerate(sorted(present, key=lambda item: item[1])):
        running_max = max(running_max, min(1.0, (m - rank) * p))
        out[i] = running_max
    return out


def bootstrap_ci(values: Numbers, level: float = 0.95) -> tuple[float, float]:
    """Percentile interval: the middle `level` share of bootstrap results."""
    tail = 100 * (1 - level) / 2
    lo, hi = np.nanpercentile(np.asarray(values, dtype=float), [tail, 100 - tail])
    return float(lo), float(hi)
