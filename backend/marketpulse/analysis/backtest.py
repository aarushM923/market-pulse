"""Does a shift in Fed tone predict the 2-year Treasury yield's next-day move? (SPEC 8.2)

Definitions (yields in percent, moves in basis points; 1% = 100 bps):
  event day t        = the statement's release date
  tone shift         = tone_k - tone_(k-1), previous statement in date order
  same-day reaction  = 100 * (close_t - close_(previous trading day))
  next-day move      = 100 * (close_(next trading day) - close_t)   <- primary

Trading days come from DGS2's own dates that have a value, so holidays are skipped
automatically. The metrics below were fixed in the spec before any result was seen.
"""

from __future__ import annotations

import bisect
import datetime as dt
import logging
from collections.abc import Sequence
from dataclasses import asdict, dataclass
from typing import Any

import numpy as np
from scipy import stats
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.analysis import stats as st
from marketpulse.analysis.tone import primary_scores
from marketpulse.models import BacktestResult, Observation

log = logging.getLogger(__name__)

BOOTSTRAP_RESAMPLES = 2000
BOOTSTRAP_SEED = 42
MIN_MEETINGS = 200
SUBPERIODS: tuple[tuple[str, dt.date, dt.date], ...] = (
    ("2000-2008", dt.date(2000, 1, 1), dt.date(2008, 12, 31)),
    ("2009-2019", dt.date(2009, 1, 1), dt.date(2019, 12, 31)),
    ("2020-today", dt.date(2020, 1, 1), dt.date(2100, 1, 1)),
)
# Out-of-sample split (SPEC 8.2.1, item 4). Fixed before any real result; never tuned.
TRAIN_END = dt.date(2014, 12, 31)


def to_bps(change_in_percent: float) -> float:
    """0.12 percentage points -> 12.0 basis points (rounded to remove float noise)."""
    return round(100.0 * change_in_percent, 6)


class TradingCalendar:
    """Looks up closes using only the dates where DGS2 actually has a value."""

    def __init__(self, closes: dict[dt.date, float | None]) -> None:
        self.closes = {d: v for d, v in closes.items() if v is not None}
        self.days = sorted(self.closes)

    def close(self, day: dt.date) -> float | None:
        return self.closes.get(day)

    def next_day(self, day: dt.date) -> dt.date | None:
        """First trading day strictly after `day` (skips weekends and holidays)."""
        i = bisect.bisect_right(self.days, day)
        return self.days[i] if i < len(self.days) else None

    def prev_day(self, day: dt.date) -> dt.date | None:
        """Last trading day strictly before `day`."""
        i = bisect.bisect_left(self.days, day)
        return self.days[i - 1] if i > 0 else None


def tone_shifts(
    scored: Sequence[tuple[dt.date, float]],
) -> list[tuple[dt.date, float, float, float]]:
    """(date, tone) pairs -> (date, tone, previous tone, shift). The first one has no shift."""
    ordered = sorted(scored)
    return [
        (d, tone, prev, tone - prev)
        for (_, prev), (d, tone) in zip(ordered, ordered[1:], strict=False)
    ]


@dataclass
class EventRow:
    meeting_date: str
    is_scheduled: bool
    tone: float
    prev_tone: float
    tone_shift: float
    prev_trading_day: str | None
    next_trading_day: str | None
    close_prev: float | None
    close_t: float | None
    close_next: float | None
    same_day_bps: float | None
    next_day_bps: float | None


def build_events(
    statements: Sequence[tuple[dt.date, bool, float]],
    calendar: TradingCalendar,
) -> tuple[list[EventRow], list[dict[str, str]]]:
    """Align each tone shift with the yield moves around it. Returns (rows, skipped)."""
    scheduled = {d: s for d, s, _ in statements}
    rows: list[EventRow] = []
    skipped: list[dict[str, str]] = []
    for day, tone, prev, shift in tone_shifts([(d, t) for d, _, t in statements]):
        close_t = calendar.close(day)
        nxt = calendar.next_day(day)
        prv = calendar.prev_day(day)
        close_next = calendar.close(nxt) if nxt else None
        close_prev = calendar.close(prv) if prv else None
        if close_t is None or close_next is None:
            reason = "no DGS2 close on event day" if close_t is None else "no next-day close"
            skipped.append({"meeting_date": day.isoformat(), "reason": reason})
            continue
        rows.append(
            EventRow(
                meeting_date=day.isoformat(),
                is_scheduled=scheduled[day],
                tone=tone,
                prev_tone=prev,
                tone_shift=round(shift, 6),
                prev_trading_day=prv.isoformat() if prv else None,
                next_trading_day=nxt.isoformat() if nxt else None,
                close_prev=close_prev,
                close_t=close_t,
                close_next=close_next,
                same_day_bps=to_bps(close_t - close_prev) if close_prev is not None else None,
                next_day_bps=to_bps(close_next - close_t),
            )
        )
    return rows, skipped


# --------------------------------------------------------------------------- metrics


def hit_rate(x: Sequence[float], y: Sequence[float]) -> tuple[float | None, int, int]:
    """Among meetings with a nonzero tone shift, share where sign(shift) == sign(move).

    Meetings where the yield did not move (0 bps) are left out too: their sign is
    undefined, and counting them as misses would pull the rate below 50% even for pure
    noise, which would make the binomial test against 50% invalid (see DECISIONS.md).
    Returns (rate, hits, meetings counted).
    """
    pairs = [(a, b) for a, b in zip(x, y, strict=True) if a != 0 and b != 0]
    hits = sum(1 for a, b in pairs if np.sign(a) == np.sign(b))
    return (hits / len(pairs) if pairs else None), hits, len(pairs)


def ols_slope(x: np.ndarray, y: np.ndarray) -> float:
    """Least-squares slope of y on x: cov(x, y) / var(x)."""
    xd = x - x.mean()
    denom = float(np.dot(xd, xd))
    return float(np.dot(xd, y - y.mean()) / denom) if denom > 0 else float("nan")


def bootstrap_slope_ci(
    x: np.ndarray, y: np.ndarray, resamples: int = BOOTSTRAP_RESAMPLES, seed: int = BOOTSTRAP_SEED
) -> tuple[float, float]:
    """95% interval for the slope: resample meetings with replacement 2,000 times."""
    rng = np.random.default_rng(seed)
    n = len(x)
    slopes = np.empty(resamples)
    for i in range(resamples):
        idx = rng.integers(0, n, n)
        slopes[i] = ols_slope(x[idx], y[idx])
    lo, hi = np.nanpercentile(slopes, [2.5, 97.5])
    return float(lo), float(hi)


def compute_metrics(x_in: Sequence[float], y_in: Sequence[float]) -> dict[str, Any]:
    """The five pre-registered numbers for one (tone shift, yield move) sample, plus the
    Newey-West slope test and the permutation test from SPEC 8.2.1."""
    x = np.asarray(x_in, dtype=float)
    y = np.asarray(y_in, dtype=float)
    n = len(x)
    out: dict[str, Any] = {"n": n}
    out.update(st.slope_newey_west(x, y))
    out["permutation_p"] = st.permutation_pvalue(x, y)
    if n < 3 or np.ptp(x) == 0 or np.ptp(y) == 0:
        out.update(
            {
                "pearson_r": None,
                "pearson_p": None,
                "spearman_rho": None,
                "spearman_p": None,
                "hit_rate": None,
                "hit_rate_p": None,
                "hits": 0,
                "hit_n": 0,
                "slope_bps_per_unit": None,
                "slope_ci_low": None,
                "slope_ci_high": None,
            }
        )
        return out
    pr = stats.pearsonr(x, y)
    sr = stats.spearmanr(x, y)
    rate, hits, hit_n = hit_rate(x.tolist(), y.tolist())
    binom_p = stats.binomtest(hits, hit_n, 0.5).pvalue if hit_n else None
    lo, hi = bootstrap_slope_ci(x, y)
    out.update(
        {
            "pearson_r": float(pr.statistic),
            "pearson_p": float(pr.pvalue),
            "spearman_rho": float(sr.statistic),
            "spearman_p": float(sr.pvalue),
            "hit_rate": rate,
            "hit_rate_p": float(binom_p) if binom_p is not None else None,
            "hits": hits,
            "hit_n": hit_n,
            "slope_bps_per_unit": ols_slope(x, y),
            "slope_ci_low": lo,
            "slope_ci_high": hi,
        }
    )
    return out


def metrics_for(rows: Sequence[EventRow], field: str) -> dict[str, Any]:
    usable = [r for r in rows if getattr(r, field) is not None]
    return compute_metrics([r.tone_shift for r in usable], [getattr(r, field) for r in usable])


def holm_family(result: dict[str, Any]) -> list[dict[str, Any]]:
    """Holm correction over the fixed family of 8 Pearson tests (SPEC 8.2.1, item 3):
    {next day, same day} x {all meetings and the three subperiods}."""
    family: list[tuple[str, str, dict[str, Any]]] = []
    for window in ("next_day", "same_day"):
        family.append(("all", window, result[window]))
        for name, parts in result["subperiods"].items():
            family.append((name, window, parts[window]))
    adjusted = st.holm_adjust([m["pearson_p"] for _, _, m in family])
    return [
        {
            "sample": sample,
            "window": window,
            "pearson_p": m["pearson_p"],
            "holm_p": adj,
            "significant": adj is not None and adj < 0.05,
        }
        for (sample, window, m), adj in zip(family, adjusted, strict=True)
    ]


def out_of_sample(rows: Sequence[EventRow], train_end: dt.date = TRAIN_END) -> dict[str, Any]:
    """Fit on meetings up to train_end, predict the later ones with the same a and b
    (SPEC 8.2.1, item 4). Next-day move only.

    R2_oos = 1 - sum (y - prediction)^2 / sum (y - training mean)^2. Above 0 means the tone
    shift predicted better than always guessing the average training-period move.
    """
    cut = train_end.isoformat()
    train = [r for r in rows if r.meeting_date <= cut and r.next_day_bps is not None]
    test = [r for r in rows if r.meeting_date > cut and r.next_day_bps is not None]
    out: dict[str, Any] = {
        "train_end": cut,
        "n_train": len(train),
        "n_test": len(test),
        "intercept": None,
        "slope": None,
        "r2_oos": None,
        "hit_rate": None,
        "hits": 0,
        "hit_n": 0,
        "hit_rate_p": None,
    }
    x_tr = np.array([r.tone_shift for r in train])
    y_tr = np.array([float(r.next_day_bps or 0.0) for r in train])
    if len(train) < 3 or not test or np.ptp(x_tr) == 0:
        return out
    fit = st.ols(np.column_stack([np.ones(len(x_tr)), x_tr]), y_tr)
    a, b = float(fit.coef[0]), float(fit.coef[1])
    x_te = np.array([r.tone_shift for r in test])
    y_te = np.array([float(r.next_day_bps or 0.0) for r in test])
    pred = a + b * x_te
    benchmark = float(np.sum((y_te - y_tr.mean()) ** 2))
    # Hit rate on the sign of the prediction; 0 bps moves (and 0 predictions) have no sign.
    rate, hits, hit_n = hit_rate(pred.tolist(), y_te.tolist())
    out.update(
        {
            "intercept": a,
            "slope": b,
            "r2_oos": 1 - float(np.sum((y_te - pred) ** 2)) / benchmark if benchmark else None,
            "hit_rate": rate,
            "hits": hits,
            "hit_n": hit_n,
            "hit_rate_p": float(stats.binomtest(hits, hit_n, 0.5).pvalue) if hit_n else None,
        }
    )
    return out


def analyze(rows: list[EventRow]) -> dict[str, Any]:
    result: dict[str, Any] = {
        "next_day": metrics_for(rows, "next_day_bps"),
        "same_day": metrics_for(rows, "same_day_bps"),
        "subperiods": {},
    }
    for name, start, end in SUBPERIODS:
        part = [r for r in rows if start.isoformat() <= r.meeting_date <= end.isoformat()]
        result["subperiods"][name] = {
            "next_day": metrics_for(part, "next_day_bps"),
            "same_day": metrics_for(part, "same_day_bps"),
        }
    result["holm"] = holm_family(result)
    result["out_of_sample"] = out_of_sample(rows)
    return result


# --------------------------------------------------------------------------- run + store


def load_calendar(session: Session, series_id: str = "DGS2") -> TradingCalendar:
    obs = session.execute(
        select(Observation.date, Observation.value).where(Observation.series_id == series_id)
    )
    return TradingCalendar({d: v for d, v in obs})


def run_backtest(session: Session) -> BacktestResult:
    pairs = primary_scores(session)
    if not pairs:
        raise RuntimeError("No tone scores yet. Run `python -m marketpulse score` first.")
    model = pairs[0][1].model
    statements = [(s.meeting_date, s.is_scheduled, float(t.score or 0.0)) for s, t in pairs]
    rows, skipped = build_events(statements, load_calendar(session))
    metrics = analyze(rows)
    metrics["skipped"] = skipped
    metrics["meets_min_n"] = metrics["next_day"]["n"] >= MIN_MEETINGS
    for s in skipped:
        log.info("Skipped %s: %s", s["meeting_date"], s["reason"])
    result = BacktestResult(
        params={
            "model": model,
            "prompt_version": pairs[0][1].prompt_version,
            "yield_series": "DGS2",
            "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
            "bootstrap_seed": BOOTSTRAP_SEED,
            "permutations": st.PERMUTATIONS,
            "permutation_seed": st.SEED,
            "train_end": TRAIN_END.isoformat(),
            "subperiods": [[n, a.isoformat(), b.isoformat()] for n, a, b in SUBPERIODS],
        },
        metrics=metrics,
        rows=[asdict(r) for r in rows],
    )
    session.add(result)
    session.commit()
    return result
