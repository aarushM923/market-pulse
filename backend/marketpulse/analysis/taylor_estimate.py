"""Estimated Taylor rule with interest-rate smoothing (SPEC 8.7, Q4).

The 1993 rule uses fixed weights (1.5 on inflation, 0.5 on the output gap). Here we let the
data say how the Fed actually behaved:

    i_t = rho * i_(t-1) + (1 - rho) * (alpha + beta * pi_t + gamma * x_t) + e_t

  i      monthly average fed funds rate (DFF)
  pi     core PCE inflation, year over year (same as the 1993 rule page)
  x      output gap = 2 (u* - u) (same as the 1993 rule page)
  rho    smoothing: how much of last month's rate carries over (the Fed moves gradually)
  alpha, beta, gamma   the long-run rule the Fed moves toward

Multiplying out gives a straight-line regression we can fit with OLS:

    i_t = c + rho * i_(t-1) + b_pi * pi_t + b_x * x_t + e_t

and then alpha = c / (1 - rho), beta = b_pi / (1 - rho), gamma = b_x / (1 - rho).
Example: rho = 0.8 and b_pi = 0.3 give beta = 0.3 / 0.2 = 1.5.

Standard errors: Newey-West for the four regression coefficients, and the delta method for
alpha, beta and gamma (they are ratios, so their uncertainty depends on rho's too).
"""

from __future__ import annotations

import datetime as dt
import math
from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any, Protocol

import numpy as np
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from marketpulse.analysis import stats as st
from marketpulse.analysis.taylor import OKUN, months_back
from marketpulse.config import REPORTS_DIR
from marketpulse.models import TaylorEstimate, TaylorMonthly

ZLB = 0.25  # months with a rate below this are "near zero" (the zero lower bound)
MIN_MONTHS_TO_TRUST = 36
ROLLING_WINDOW = 120  # months
ROLLING_MIN = 60
REDUCED_NAMES = ("c", "rho", "b_pi", "b_x")
# Fed chairs by month (first and last full month in office). None = open-ended.
CHAIRS: tuple[tuple[str, dt.date | None, dt.date | None], ...] = (
    ("greenspan", None, dt.date(2006, 1, 1)),
    ("bernanke", dt.date(2006, 2, 1), dt.date(2014, 1, 1)),
    ("yellen", dt.date(2014, 2, 1), dt.date(2018, 1, 1)),
    ("powell", dt.date(2018, 2, 1), None),
)


class MonthlyInputs(Protocol):
    """What we need from each taylor_monthly row."""

    month: dt.date
    core_pce_yoy: float
    unemployment: float
    u_star: float
    actual_rate: float | None


@dataclass(frozen=True)
class MonthObs:
    month: dt.date
    i: float  # this month's rate
    i_lag: float  # last month's rate
    pi: float
    x: float  # output gap


def build_observations(rows: Iterable[MonthlyInputs]) -> list[MonthObs]:
    """One observation per month that has a rate and a rate for the month before."""
    by_month = {r.month: r for r in rows if r.actual_rate is not None}
    out = []
    for month in sorted(by_month):
        prev = by_month.get(months_back(month, 1))
        if prev is None or prev.actual_rate is None:
            continue
        r = by_month[month]
        assert r.actual_rate is not None  # filtered above; this tells mypy
        out.append(
            MonthObs(
                month=month,
                i=r.actual_rate,
                i_lag=prev.actual_rate,
                pi=r.core_pce_yoy,
                x=OKUN * (r.u_star - r.unemployment),
            )
        )
    return out


def ex_zlb(obs: Iterable[MonthObs]) -> list[MonthObs]:
    """Drop months with the rate near zero. Last month's rate is kept even if it was."""
    return [o for o in obs if o.i >= ZLB]


def long_run(coef: np.ndarray, cov: np.ndarray) -> dict[str, dict[str, float]] | None:
    """alpha, beta, gamma with delta-method standard errors. None when rho >= 1.

    For beta = b_pi / (1 - rho), the delta method says
        Var(beta) = g' V g,   g = d beta / d(c, rho, b_pi, b_x)
                                = (0, b_pi / (1 - rho)^2, 1 / (1 - rho), 0)
    and the same pattern holds for alpha (from c) and gamma (from b_x).
    """
    rho = float(coef[1])
    if rho >= 1:
        return None  # the rate never settles, so there is no long-run rule
    out = {}
    for name, k in (("alpha", 0), ("beta", 2), ("gamma", 3)):
        g = np.zeros(4)
        g[k] = 1 / (1 - rho)
        g[1] = coef[k] / (1 - rho) ** 2
        se = math.sqrt(max(float(g @ cov @ g), 0.0))
        out[name] = {"estimate": float(coef[k]) / (1 - rho), "se": se}
    return out


def estimate(obs: Sequence[MonthObs]) -> dict[str, Any]:
    """Fit the smoothed rule on one sample of months."""
    n = len(obs)
    result: dict[str, Any] = {
        "n": n,
        "first_month": obs[0].month.isoformat() if obs else None,
        "last_month": obs[-1].month.isoformat() if obs else None,
        "too_few_months": n < MIN_MONTHS_TO_TRUST,
        "reduced": None,
        "long_run": None,
        "undefined": False,
        "rho_in_expected_range": None,
        "r2": None,
    }
    if n < 8:  # 4 coefficients need a handful of months more than that
        return result
    X = np.array([[1.0, o.i_lag, o.pi, o.x] for o in obs])
    y = np.array([o.i for o in obs])
    if np.linalg.matrix_rank(X) < 4:
        return result
    fit = st.ols(X, y)
    lag = st.newey_west_lag(n)
    cov = st.newey_west_cov(X, fit.resid, lag)
    se = np.sqrt(np.clip(np.diag(cov), 0, None))
    rho = float(fit.coef[1])
    total = float(np.sum((y - y.mean()) ** 2))
    result.update(
        {
            "nw_lag": lag,
            "reduced": {
                name: {
                    "estimate": float(fit.coef[k]),
                    "se": float(se[k]),
                    "p": st.normal_two_sided_p(float(fit.coef[k]) / se[k]) if se[k] > 0 else None,
                }
                for k, name in enumerate(REDUCED_NAMES)
            },
            "long_run": long_run(fit.coef, cov),
            "undefined": rho >= 1,
            "rho_in_expected_range": 0.8 <= rho <= 1.0,
            "r2": 1 - float(np.sum(fit.resid**2)) / total if total else None,
        }
    )
    return result


def in_chair(month: dt.date, start: dt.date | None, end: dt.date | None) -> bool:
    return (start is None or month >= start) and (end is None or month <= end)


def rolling(obs: Sequence[MonthObs]) -> list[dict[str, Any]]:
    """120-month windows ending each month, near-zero months removed, fitted only when at
    least 60 usable months remain."""
    usable = ex_zlb(obs)
    out = []
    for end in [o.month for o in obs]:
        start = months_back(end, ROLLING_WINDOW - 1)
        window = [o for o in usable if start <= o.month <= end]
        if len(window) < ROLLING_MIN:
            continue
        est = estimate(window)
        if est["reduced"] is None:
            continue
        out.append({"window_end": end, **est})
    return out


def analyze_taylor(rows: Iterable[MonthlyInputs]) -> dict[str, Any]:
    """Every sample from SPEC 8.7, without touching the database."""
    obs = build_observations(rows)
    usable = ex_zlb(obs)
    samples: dict[str, dict[str, Any]] = {"full": estimate(obs), "ex_zlb": estimate(usable)}
    for name, start, end in CHAIRS:
        samples[name] = estimate([o for o in usable if in_chair(o.month, start, end)])
    return {"samples": samples, "rolling": rolling(obs)}


def implied_target(lr: dict[str, dict[str, float]] | None, pi: float, x: float) -> float | None:
    """The long-run rule's rate for one month: alpha + beta pi + gamma x."""
    if lr is None:
        return None
    return lr["alpha"]["estimate"] + lr["beta"]["estimate"] * pi + lr["gamma"]["estimate"] * x


def run_taylor_estimate(session: Session) -> dict[str, Any]:
    """Fit every sample, replace the stored estimates, and return the result."""
    rows = list(session.scalars(select(TaylorMonthly).order_by(TaylorMonthly.month)))
    if not rows:
        raise RuntimeError("No Taylor rule table yet. Run `python -m marketpulse taylor` first.")
    result = analyze_taylor(rows)
    params = {
        "zlb_threshold": ZLB,
        "min_months_to_trust": MIN_MONTHS_TO_TRUST,
        "rolling_window": ROLLING_WINDOW,
        "rolling_min": ROLLING_MIN,
        "okun": OKUN,
        "chairs": [
            [n, s.isoformat() if s else None, e.isoformat() if e else None] for n, s, e in CHAIRS
        ],
    }
    now = dt.datetime.now(dt.UTC)
    session.execute(delete(TaylorEstimate))  # derived table: rebuild it fully each run
    for name, est in result["samples"].items():
        session.add(
            TaylorEstimate(
                run_at=now,
                sample=name,
                params=params,
                coefficients={"reduced": est["reduced"], "long_run": est["long_run"]},
                metrics={k: v for k, v in est.items() if k not in ("reduced", "long_run")},
            )
        )
    for est in result["rolling"]:
        session.add(
            TaylorEstimate(
                run_at=now,
                sample="rolling",
                window_end=est["window_end"],
                params=params,
                coefficients={"reduced": est["reduced"], "long_run": est["long_run"]},
                metrics={
                    k: v for k, v in est.items() if k not in ("reduced", "long_run", "window_end")
                },
            )
        )
    session.commit()
    result["run_at"] = now
    return result


# --------------------------------------------------------------------------- report


def _n(v: Any, digits: int = 2) -> str:
    return "n/a" if v is None else f"{v:.{digits}f}"


def _coef(lr: dict[str, Any] | None, name: str) -> str:
    if lr is None:
        return "undefined"
    return f"{lr[name]['estimate']:.2f} ({lr[name]['se']:.2f})"


def write_taylor_report(result: dict[str, Any], out_dir: Path = REPORTS_DIR) -> Path:
    labels = {
        "full": "All months",
        "ex_zlb": "Without near-zero months (primary)",
        "greenspan": "Greenspan, to Jan 2006",
        "bernanke": "Bernanke, Feb 2006 to Jan 2014",
        "yellen": "Yellen, Feb 2014 to Jan 2018",
        "powell": "Powell, from Feb 2018",
    }
    lines = [
        "| Sample | n | rho (SE) | alpha (SE) | beta (SE) | gamma (SE) | R squared | Note |",
        "| --- | --- | --- | --- | --- | --- | --- | --- |",
    ]
    for name, label in labels.items():
        est = result["samples"][name]
        red, lr = est["reduced"], est["long_run"]
        rho = f"{red['rho']['estimate']:.3f} ({red['rho']['se']:.3f})" if red else "n/a"
        note = []
        if name in ("greenspan", "bernanke", "yellen", "powell") and est["too_few_months"]:
            note.append("too few months to trust")
        if est["undefined"]:
            note.append("rho >= 1: long-run rule undefined")
        lines.append(
            f"| {label} | {est['n']} | {rho} | {_coef(lr, 'alpha') if red else 'n/a'} "
            f"| {_coef(lr, 'beta') if red else 'n/a'} | {_coef(lr, 'gamma') if red else 'n/a'} "
            f"| {_n(est['r2'], 3)} | {'; '.join(note)} |"
        )
    primary = result["samples"]["ex_zlb"]
    lr = primary["long_run"]
    if lr is None:
        reading = "The primary sample could not produce a long-run rule."
    else:
        beta = lr["beta"]["estimate"]
        principle = (
            "above 1, so the Fed raised real rates when inflation rose (the Taylor principle)"
            if beta > 1
            else "not above 1, so on this estimate the Fed did not raise rates more than "
            "one-for-one with inflation"
        )
        rho_text = "inside" if primary["rho_in_expected_range"] else "outside"
        reading = (
            f"In the primary sample the Fed's long-run response to inflation (beta) is "
            f"{beta:.2f}, {principle}. The 1993 rule uses 1.5. The response to the output gap "
            f"(gamma) is {lr['gamma']['estimate']:.2f} against the rule's 0.5. Smoothing (rho) "
            f"is {primary['reduced']['rho']['estimate']:.3f}, {rho_text} the expected 0.8 to 1 "
            "range: each month the rate closes only part of the gap to the long-run rule."
        )
    roll = result["rolling"]
    roll_text = (
        f"{len(roll)} rolling windows were estimated, ending {roll[0]['window_end']:%b %Y} to "
        f"{roll[-1]['window_end']:%b %Y}. Windows with fewer than {ROLLING_MIN} usable months "
        "(mostly those covering the near-zero years) were skipped."
        if roll
        else "No 120-month window had enough usable months."
    )
    text = f"""# Estimated Taylor rule

Generated by `python -m marketpulse taylor-estimate` at {result["run_at"]:%Y-%m-%d %H:%M} UTC.
Pre-registered in SPEC 8.7 on 2026-12-05.

## Model

    i_t = rho i_(t-1) + (1 - rho) (alpha + beta pi_t + gamma x_t) + e_t

Fitted by OLS as i_t = c + rho i_(t-1) + b_pi pi_t + b_x x_t, then alpha = c / (1 - rho),
beta = b_pi / (1 - rho), gamma = b_x / (1 - rho). Inputs are the same as the 1993 rule's, so
beta compares with 1.5 and gamma with 0.5. Standard errors in brackets: Newey-West for rho,
delta method for alpha, beta and gamma. Near-zero months are those with the monthly average
fed funds rate below {ZLB}%.

## Results

{chr(10).join(lines)}

## What this means

{reading}

{roll_text}

## Limitations

- The data is today's revised data, not what the Fed saw at the time (Orphanides, 2001).
- Near-zero months are dropped from the primary sample because the rate could not fall
  further; including them (the "All months" row) would understate how much the Fed wanted
  to cut.
- Rolling windows overlap, so neighbouring estimates are not independent.
"""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "taylor_estimate.md"
    path.write_text(text, encoding="utf-8")
    return path
