"""Yield-curve factors with principal component analysis (SPEC 8.5, Q2).

The nine Treasury yields mostly move together. PCA finds the few patterns that explain most
of their daily moves:
  level      every maturity moves the same way (the whole curve shifts up or down)
  slope      short and long maturities move in opposite directions (the curve steepens)
  curvature  the middle moves against both ends (the curve bends)

Steps:
  1. Keep the days where all nine yields have a value (the "curve calendar").
  2. Daily change of each yield in basis points.
  3. Covariance matrix of those changes; its eigenvectors are the patterns ("loadings"),
     and each eigenvalue is how much variance its pattern explains.
  4. A day's factor score = loadings . (that day's changes - average changes).
  5. Test whether the Fed tone shift lines up with each factor's score on the statement
     day and the next curve day, with the same statistics as the backtest.
"""

from __future__ import annotations

import datetime as dt
import logging
from collections.abc import Mapping, Sequence
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats
from sqlalchemy import delete, insert
from sqlalchemy.orm import Session

from marketpulse.analysis import stats as st
from marketpulse.analysis.backtest import tone_shifts
from marketpulse.analysis.tone import primary_scores
from marketpulse.config import REPORTS_DIR
from marketpulse.db import series_values
from marketpulse.models import CurveFactor, CurvePcaRun

log = logging.getLogger(__name__)

CURVE_SERIES: tuple[str, ...] = (
    "DGS3MO",
    "DGS6MO",
    "DGS1",
    "DGS2",
    "DGS3",
    "DGS5",
    "DGS7",
    "DGS10",
    "DGS20",
)
MATURITY_LABELS: tuple[str, ...] = ("3M", "6M", "1Y", "2Y", "3Y", "5Y", "7Y", "10Y", "20Y")
FACTORS: tuple[str, ...] = ("level", "slope", "curvature")
# Positions in CURVE_SERIES used by the sign convention.
I_3M, I_5Y, I_20Y = 0, 5, 8
START = dt.date(2000, 1, 1)
SUBSAMPLE_END = dt.date(2014, 12, 31)
MIN_TOP3_SHARE = 0.90  # stop if the first three factors explain less than this
MIN_DAYS = 30


def curve_matrix(
    series: Mapping[str, Mapping[dt.date, float]], start: dt.date = START
) -> tuple[list[dt.date], np.ndarray]:
    """Days on or after `start` where every maturity has a value, and the yields (in %)."""
    common = set.intersection(*(set(series.get(s, {})) for s in CURVE_SERIES))
    dates = sorted(d for d in common if d >= start)
    levels = np.array([[series[s][d] for s in CURVE_SERIES] for d in dates], dtype=float)
    return dates, levels.reshape(len(dates), len(CURVE_SERIES))


def daily_changes(dates: Sequence[dt.date], levels: np.ndarray) -> tuple[list[dt.date], np.ndarray]:
    """Change from the previous curve day, in bps. Dated by the later day."""
    return list(dates[1:]), np.round(100.0 * np.diff(levels, axis=0), 6)


def sorted_eigen(cov: np.ndarray) -> tuple[np.ndarray, np.ndarray]:
    """Eigenvalues from largest to smallest, and the matching eigenvectors as columns.

    eigh is numpy's routine for symmetric matrices like a covariance matrix; it returns the
    eigenvalues from smallest to largest, so we reverse the order.
    """
    values, vectors = np.linalg.eigh(cov)
    order = np.argsort(values)[::-1]
    return values[order], vectors[:, order]


def orient(loadings: np.ndarray) -> np.ndarray:
    """Fix each eigenvector's sign (an eigenvector times -1 is still an eigenvector).

    level: loadings sum to a positive number, so a positive score means yields rose.
    slope: the 20-year loading is above the 3-month one, so positive means steeper.
    curvature: the 5-year loading is above the average of the 3-month and 20-year ones, so
    positive means the middle rose relative to the ends.
    """
    out = loadings.copy()
    if out[0].sum() < 0:
        out[0] *= -1
    if len(out) > 1 and out[1][I_20Y] < out[1][I_3M]:
        out[1] *= -1
    if len(out) > 2 and out[2][I_5Y] < (out[2][I_3M] + out[2][I_20Y]) / 2:
        out[2] *= -1
    return out


def fit_pca(changes: np.ndarray, k: int = 3) -> dict[str, np.ndarray]:
    """PCA on the covariance (not correlation) matrix: every input is already in bps."""
    mean = changes.mean(axis=0)
    cov = np.cov(changes, rowvar=False)  # rowvar=False: each column is one maturity
    values, vectors = sorted_eigen(cov)
    return {
        "mean": mean,
        "loadings": orient(vectors[:, :k].T),  # one row per factor
        "eigenvalues": values,
        "explained": values / values.sum(),
    }


def factor_scores(changes: np.ndarray, mean: np.ndarray, loadings: np.ndarray) -> np.ndarray:
    """Score of each day on each factor: (changes - mean) . loadings. Shape (days, factors)."""
    return np.asarray((changes - mean) @ loadings.T)


def cosine(a: np.ndarray, b: np.ndarray) -> float:
    """Cosine similarity: 1 means the two loading vectors point the same way."""
    return float(np.dot(a, b) / (np.linalg.norm(a) * np.linalg.norm(b)))


def event_tests(
    shifts: Sequence[tuple[dt.date, float]],
    days: Sequence[dt.date],
    scores: np.ndarray,
) -> tuple[list[dict[str, Any]], list[dict[str, str]]]:
    """Tone shift vs each factor's score on the statement day and the next curve day.

    Six tests (3 factors x 2 windows), Holm-corrected as one family (SPEC 8.5).
    """
    index = {d: i for i, d in enumerate(days)}
    pairs: dict[tuple[str, str], tuple[list[float], list[float]]] = {
        (f, w): ([], []) for f in FACTORS for w in ("same_day", "next_day")
    }
    skipped: list[dict[str, str]] = []
    for day, shift in shifts:
        i = index.get(day)
        if i is None:
            skipped.append({"meeting_date": day.isoformat(), "reason": "not on the curve calendar"})
            continue
        for j, factor in enumerate(FACTORS):
            pairs[(factor, "same_day")][0].append(shift)
            pairs[(factor, "same_day")][1].append(float(scores[i, j]))
            if i + 1 < len(days):
                pairs[(factor, "next_day")][0].append(shift)
                pairs[(factor, "next_day")][1].append(float(scores[i + 1, j]))
    tests: list[dict[str, Any]] = []
    for (factor, window), (x, y) in pairs.items():
        row: dict[str, Any] = {"factor": factor, "window": window, "n": len(x)}
        if len(x) >= 3 and np.ptp(x) > 0 and np.ptp(y) > 0:
            pr = stats.pearsonr(x, y)
            row.update({"pearson_r": float(pr.statistic), "pearson_p": float(pr.pvalue)})
        else:
            row.update({"pearson_r": None, "pearson_p": None})
        row.update(st.slope_newey_west(x, y))
        tests.append(row)
    for row, adj in zip(tests, st.holm_adjust([t["pearson_p"] for t in tests]), strict=True):
        row["holm_p"] = adj
        row["significant"] = adj is not None and adj < 0.05
    return tests, skipped


def analyze_curve(
    series: Mapping[str, Mapping[dt.date, float]],
    shifts: Sequence[tuple[dt.date, float]],
) -> dict[str, Any]:
    """Everything SPEC 8.5 asks for, from raw yields and tone shifts. No database access."""
    dates, levels = curve_matrix(series)
    days, changes = daily_changes(dates, levels)
    if len(days) < MIN_DAYS:
        raise RuntimeError(
            f"Only {len(days)} days with all nine maturities. Run `python -m marketpulse "
            "ingest fred` first."
        )
    if not np.any(changes.std(axis=0) > 0):
        raise RuntimeError("The yields never move in this data, so there is nothing to analyse.")
    full = fit_pca(changes)
    scores = factor_scores(changes, full["mean"], full["loadings"])

    # Same PCA on 2000-2014 only, to show the loadings barely depend on later data.
    early = np.array([d <= SUBSAMPLE_END for d in days])
    subsample: dict[str, float | None] = dict.fromkeys(FACTORS)
    if early.sum() >= MIN_DAYS:
        sub = fit_pca(changes[early])
        subsample = {
            f: cosine(sub["loadings"][j], full["loadings"][j]) for j, f in enumerate(FACTORS)
        }

    top3 = float(full["explained"][:3].sum())
    sanity_ok = top3 >= MIN_TOP3_SHARE
    tests: list[dict[str, Any]] | None = None
    skipped: list[dict[str, str]] = []
    note = None
    if not sanity_ok:
        note = (
            f"The first three factors explain only {top3:.1%} (below 90%). Check the data "
            "before using the factors; event tests were not run."
        )
    elif not shifts:
        note = "No tone scores yet, so the event tests were not run."
    else:
        tests, skipped = event_tests(shifts, days, scores)
    return {
        "days": days,
        "scores": scores,
        "loadings": {f: full["loadings"][j].tolist() for j, f in enumerate(FACTORS)},
        "explained": full["explained"].tolist(),
        "metrics": {
            "n_days": len(days),
            "first_day": days[0].isoformat(),
            "last_day": days[-1].isoformat(),
            "top3_share": top3,
            # Average daily score each factor loses by subtracting the mean change. Adding it
            # back gives the raw projection, whose running total is where the factor actually
            # took the curve (the de-meaned scores always sum to zero over the sample).
            "daily_drift": {
                f: float(full["mean"] @ full["loadings"][j]) for j, f in enumerate(FACTORS)
            },
            "sanity_ok": sanity_ok,
            "subsample_end": SUBSAMPLE_END.isoformat(),
            "subsample_cosine": subsample,
            "event_tests": tests,
            "skipped": skipped,
            "note": note,
        },
    }


def run_curve(session: Session) -> CurvePcaRun:
    """Fit the PCA, store the run and the daily factor scores, return the run."""
    series = {s: series_values(session, s) for s in CURVE_SERIES}
    pairs = primary_scores(session)
    shifts = [
        (d, shift)
        for d, _, _, shift in tone_shifts([(s.meeting_date, float(t.score or 0)) for s, t in pairs])
    ]
    result = analyze_curve(series, shifts)
    for s in result["metrics"]["skipped"]:
        log.info("Skipped %s: %s", s["meeting_date"], s["reason"])
    run = CurvePcaRun(
        params={
            "series": list(CURVE_SERIES),
            "maturities": list(MATURITY_LABELS),
            "start": START.isoformat(),
            "matrix": "covariance of daily changes in bps",
        },
        loadings=result["loadings"],
        explained_variance=result["explained"],
        metrics=result["metrics"],
    )
    session.add(run)
    session.flush()  # assigns run.id
    session.execute(delete(CurveFactor))  # derived table: keep only the latest run's scores
    rows = [
        {
            "date": d,
            "pca_run_id": run.id,
            "level": round(float(sc[0]), 6),
            "slope": round(float(sc[1]), 6),
            "curvature": round(float(sc[2]), 6),
        }
        for d, sc in zip(result["days"], result["scores"], strict=True)
    ]
    for start in range(0, len(rows), 1000):
        session.execute(insert(CurveFactor), rows[start : start + 1000])
    session.commit()
    return run


# --------------------------------------------------------------------------- report


def _n(v: Any, digits: int = 3) -> str:
    return "n/a" if v is None else f"{v:.{digits}f}"


def _p(v: Any) -> str:
    return "n/a" if v is None else ("<0.001" if v < 0.001 else f"{v:.3f}")


def write_curve_report(run: CurvePcaRun, out_dir: Path = REPORTS_DIR) -> Path:
    m = run.metrics
    load = run.loadings
    explained = run.explained_variance
    loading_lines = ["| Maturity | Level | Slope | Curvature |", "| --- | --- | --- | --- |"] + [
        f"| {label} | " + " | ".join(f"{load[f][i]:.3f}" for f in FACTORS) + " |"
        for i, label in enumerate(MATURITY_LABELS)
    ]
    cos = m["subsample_cosine"]
    tests = m["event_tests"]
    if tests:
        test_lines = [
            "| Factor | Window | n | Pearson r | p | Newey-West slope | Newey-West p "
            "| Holm-adjusted p | Significant after Holm |",
            "| --- | --- | --- | --- | --- | --- | --- | --- | --- |",
        ] + [
            f"| {t['factor']} | {t['window'].replace('_', ' ')} | {t['n']} | {_n(t['pearson_r'])} "
            f"| {_p(t['pearson_p'])} | {_n(t['nw_slope'], 2)} | {_p(t['nw_p'])} "
            f"| {_p(t['holm_p'])} | {'yes' if t['significant'] else 'no'} |"
            for t in tests
        ]
        test_text = "\n".join(test_lines)
        sig = [
            f"{t['factor']} ({t['window'].replace('_', ' ')})" for t in tests if t["significant"]
        ]
        verdict = (
            "After the Holm correction, the tone shift is significantly linked to: "
            + ", ".join(sig)
            + "."
            if sig
            else "After the Holm correction, the tone shift is not significantly linked to any "
            "factor in either window."
        )
    else:
        test_text = m["note"] or "Not run."
        verdict = ""
    text = f"""# Yield-curve factors (PCA)

Generated by `python -m marketpulse curve` at {run.run_at:%Y-%m-%d %H:%M} UTC. Pre-registered in
SPEC 8.5 on 2026-12-05.

## Data

Daily changes in bps of nine Treasury yields (FRED {", ".join(CURVE_SERIES)}), on the
{m["n_days"]} days from {m["first_day"]} to {m["last_day"]} where all nine have a value. PCA on
the covariance matrix of those changes.

## How much each factor explains

- Level: {explained[0]:.1%}
- Slope: {explained[1]:.1%}
- Curvature: {explained[2]:.1%}
- First three together: {m["top3_share"]:.1%} (sanity check: at least 90%,
  {"passed" if m["sanity_ok"] else "FAILED"})

## Loadings

{chr(10).join(loading_lines)}

Stability: cosine similarity between loadings fitted on data up to {m["subsample_end"]} and
on the full sample (1 means identical): level {_n(cos["level"])}, slope {_n(cos["slope"])},
curvature {_n(cos["curvature"])}.

## Does Fed tone move the factors?

Tone shift (this statement minus the previous one) against each factor's score on the
statement day (same day) and on the next curve day (next day). Holm correction over these 6
tests.

{test_text}

{verdict}

## Skipped meetings ({len(m["skipped"])})

{chr(10).join(f"- {s['meeting_date']}: {s['reason']}" for s in m["skipped"]) or "None."}
"""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "curve_pca.md"
    path.write_text(text, encoding="utf-8")
    return path
