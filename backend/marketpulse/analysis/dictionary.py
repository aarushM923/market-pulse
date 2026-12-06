"""Word-count baseline for Fed tone (SPEC 8.6, Q3).

Question: does the LLM add anything beyond counting hawkish and dovish phrases?

  score = (H - D) / (H + D)    H = hawkish matches, D = dovish matches, 0 when both are 0

That is on the same -1 to +1 scale as the LLM score. The word lists were fixed in the spec
on 2026-12-05, before any score existed, and must never be edited after seeing results.
A new list would need a new DICT_VERSION and both versions reported.

The comparison also needs a "right answer" that does not come from the LLM: the actual
change in the fed funds target around each statement, taken from FRED.
"""

from __future__ import annotations

import datetime as dt
import re
from collections.abc import Mapping, Sequence
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import numpy as np
from scipy import stats
from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from marketpulse.analysis import stats as st
from marketpulse.analysis.backtest import (
    BOOTSTRAP_RESAMPLES,
    BOOTSTRAP_SEED,
    EventRow,
    build_events,
    load_calendar,
)
from marketpulse.analysis.tone import primary_scores
from marketpulse.config import REPORTS_DIR
from marketpulse.db import series_values
from marketpulse.models import BaselineRun, DictionaryScore, FomcStatement

DICT_VERSION = "dict_v1"

# SPEC 8.6, word for word. A * at the end of a word matches any ending (weak* -> weakness).
HAWKISH: tuple[str, ...] = (
    "tighten*",
    "firming",
    "raise its target",
    "raise the target range",
    "increase the target range",
    "ongoing increases",
    "further increases",
    "additional increases",
    "inflation pressures",
    "inflationary pressures",
    "upside risks",
    "elevated inflation",
    "inflation remains elevated",
    "accommodation can be removed",
    "reduc* its holdings",
)
DOVISH: tuple[str, ...] = (
    "ease",
    "eased",
    "easing",
    "lower its target",
    "lower the target range",
    "reduce its target",
    "downside risks",
    "weak*",
    "slack",
    "subdued",
    "deteriorat*",
    "highly accommodative",
    "exceptionally low",
    "extended period",
    "considerable time",
    "patient",
    "running below",
)

# The target series switched from one rate to a range on 2008-12-16.
RANGE_START = dt.date(2008, 12, 16)


def phrase_pattern(phrase: str) -> re.Pattern[str]:
    """Turn a phrase into a regular expression that matches whole words only.

    \\b is a word boundary, so "ease" does not match inside "release" or "eased".
    Words may be separated by any whitespace, including line breaks.
    A trailing * becomes \\w* ("any further letters").
    """
    words = [
        re.escape(w[:-1]) + r"\w*" if w.endswith("*") else re.escape(w) for w in phrase.split()
    ]
    return re.compile(r"\b" + r"\s+".join(words) + r"\b")


PATTERNS: dict[str, re.Pattern[str]] = {p: phrase_pattern(p) for p in HAWKISH + DOVISH}


@dataclass(frozen=True)
class DictResult:
    hawkish: int
    dovish: int
    score: float
    matched: dict[str, int]


def dict_score(hawkish: int, dovish: int) -> float:
    """(H - D) / (H + D), or 0 when nothing matched. Example: H = 3, D = 1 gives 0.5."""
    total = hawkish + dovish
    return (hawkish - dovish) / total if total else 0.0


def score_text(text: str) -> DictResult:
    """Count every phrase in the lowercased text (non-overlapping matches per phrase)."""
    lower = text.lower()
    matched = {p: len(PATTERNS[p].findall(lower)) for p in HAWKISH + DOVISH}
    matched = {p: n for p, n in matched.items() if n}
    h = sum(n for p, n in matched.items() if p in HAWKISH)
    d = sum(n for p, n in matched.items() if p in DOVISH)
    return DictResult(hawkish=h, dovish=d, score=dict_score(h, d), matched=matched)


def target_series(
    dfedtar: Mapping[dt.date, float], dfedtaru: Mapping[dt.date, float]
) -> dict[dt.date, float]:
    """One target series: DFEDTAR before 2008-12-16, the top of the range (DFEDTARU) after."""
    out = {d: v for d, v in dfedtar.items() if d < RANGE_START}
    out.update({d: v for d, v in dfedtaru.items() if d >= RANGE_START})
    return out


def actual_decision(release: dt.date, target: Mapping[dt.date, float]) -> str | None:
    """Compare the target on the last date before the release with the first date after it.

    Using dates strictly before and after means it does not matter whether FRED dates a
    change to the announcement day or the day after. None if either side is missing.
    """
    before = [d for d in target if d < release]
    after = [d for d in target if d > release]
    if not before or not after:
        return None
    old, new = target[max(before)], target[min(after)]
    return "hike" if new > old else "cut" if new < old else "hold"


def sign_agreement(
    scores: Sequence[tuple[float, str | None]],
) -> dict[str, Any]:
    """Share of hikes with a score above 0 and cuts with a score below 0."""
    moves = [(s, dec) for s, dec in scores if dec in ("hike", "cut")]
    agree = sum(1 for s, dec in moves if (s > 0 if dec == "hike" else s < 0))
    return {"agreement": agree / len(moves) if moves else None, "agree": agree, "n": len(moves)}


def _events(
    statements: Sequence[tuple[dt.date, bool, float]], calendar: Any
) -> dict[str, EventRow]:
    rows, _ = build_events(statements, calendar)
    return {r.meeting_date: r for r in rows}


def compare_prediction(
    llm_events: Mapping[str, EventRow],
    dict_events: Mapping[str, EventRow],
    field: str,
    resamples: int = BOOTSTRAP_RESAMPLES,
    seed: int = BOOTSTRAP_SEED,
) -> dict[str, Any]:
    """Pearson r of each tone shift with the yield move, and the LLM minus dictionary
    difference with a paired bootstrap interval (SPEC 8.6, comparison 4).

    "Paired" means each resample picks whole meetings, keeping a meeting's LLM shift,
    dictionary shift and yield move together.
    """
    dates = [
        d
        for d in sorted(llm_events)
        if d in dict_events and getattr(llm_events[d], field) is not None
    ]
    x_llm = np.array([llm_events[d].tone_shift for d in dates])
    x_dict = np.array([dict_events[d].tone_shift for d in dates])
    y = np.array([float(getattr(llm_events[d], field)) for d in dates])
    out: dict[str, Any] = {
        "n": len(dates),
        "r_llm": None,
        "r_dict": None,
        "difference": None,
        "ci_low": None,
        "ci_high": None,
        "llm_beats_dictionary": None,
    }
    if len(dates) < 3 or np.ptp(y) == 0 or np.ptp(x_llm) == 0 or np.ptp(x_dict) == 0:
        return out
    r_llm, r_dict = st.pearson_r(x_llm, y), st.pearson_r(x_dict, y)
    rng = np.random.default_rng(seed)
    diffs = np.empty(resamples)
    for i in range(resamples):
        idx = rng.integers(0, len(dates), len(dates))
        diffs[i] = st.pearson_r(x_llm[idx], y[idx]) - st.pearson_r(x_dict[idx], y[idx])
    if np.isnan(diffs).all():  # every resample was degenerate: no interval to report
        out.update({"r_llm": r_llm, "r_dict": r_dict, "difference": r_llm - r_dict})
        return out
    lo, hi = st.bootstrap_ci(diffs)
    out.update(
        {
            "r_llm": r_llm,
            "r_dict": r_dict,
            "difference": r_llm - r_dict,
            "ci_low": lo,
            "ci_high": hi,
            # The LLM wins only if the whole interval is above 0.
            "llm_beats_dictionary": lo > 0,
        }
    )
    return out


def compare(
    statements: Sequence[tuple[dt.date, bool, float | None, DictResult]],
    decisions: Mapping[dt.date, str | None],
    calendar: Any,
) -> dict[str, Any]:
    """The four pre-registered comparisons. statements: (date, scheduled, LLM score, dict)."""
    with_llm = [(d, sch, llm, dr) for d, sch, llm, dr in statements if llm is not None]
    coverage = sum(1 for *_, dr in statements if dr.hawkish + dr.dovish > 0)
    spearman: dict[str, Any] = {"rho": None, "p": None, "n": len(with_llm)}
    if len(with_llm) >= 3:
        a = [llm for _, _, llm, _ in with_llm]
        b = [dr.score for *_, dr in with_llm]
        if np.ptp(a) > 0 and np.ptp(b) > 0:
            sr = stats.spearmanr(a, b)
            spearman.update({"rho": float(sr.statistic), "p": float(sr.pvalue)})
    decided = [decisions.get(d) for d, *_ in statements]
    counts = {k: decided.count(k) for k in ("hike", "cut", "hold")}
    agreement = {
        "dictionary": sign_agreement([(dr.score, decisions.get(d)) for d, _, _, dr in statements]),
        "llm": sign_agreement([(llm, decisions.get(d)) for d, _, llm, _ in with_llm]),
    }
    llm_events = _events([(d, sch, llm) for d, sch, llm, _ in with_llm], calendar)
    dict_events = _events([(d, sch, dr.score) for d, sch, _, dr in with_llm], calendar)
    return {
        "statements": len(statements),
        "coverage": {
            "matched": coverage,
            "share": coverage / len(statements) if statements else None,
        },
        "spearman": spearman,
        "decisions": counts,
        "sign_agreement": agreement,
        "prediction": {
            "next_day": compare_prediction(llm_events, dict_events, "next_day_bps"),
            "same_day": compare_prediction(llm_events, dict_events, "same_day_bps"),
        },
    }


def run_baseline(session: Session) -> BaselineRun:
    """Score every statement with the word lists, store the scores, run the comparisons."""
    statements = list(session.scalars(select(FomcStatement).order_by(FomcStatement.meeting_date)))
    if not statements:
        raise RuntimeError("No statements yet. Run `python -m marketpulse ingest fomc` first.")
    results = {s.id: score_text(s.clean_text) for s in statements}
    session.execute(delete(DictionaryScore).where(DictionaryScore.dict_version == DICT_VERSION))
    session.add_all(
        DictionaryScore(
            statement_id=sid,
            dict_version=DICT_VERSION,
            hawkish_count=r.hawkish,
            dovish_count=r.dovish,
            score=r.score,
            matched_terms=r.matched,
        )
        for sid, r in results.items()
    )
    llm = {s.id: float(t.score or 0.0) for s, t in primary_scores(session)}
    target = target_series(series_values(session, "DFEDTAR"), series_values(session, "DFEDTARU"))
    decisions = {s.meeting_date: actual_decision(s.meeting_date, target) for s in statements}
    metrics = compare(
        [(s.meeting_date, s.is_scheduled, llm.get(s.id), results[s.id]) for s in statements],
        decisions,
        load_calendar(session),
    )
    run = BaselineRun(
        params={
            "dict_version": DICT_VERSION,
            "hawkish": list(HAWKISH),
            "dovish": list(DOVISH),
            "bootstrap_resamples": BOOTSTRAP_RESAMPLES,
            "bootstrap_seed": BOOTSTRAP_SEED,
        },
        metrics=metrics,
    )
    session.add(run)
    session.commit()
    return run


# --------------------------------------------------------------------------- report


def _n(v: Any, digits: int = 3) -> str:
    return "n/a" if v is None else f"{v:.{digits}f}"


def _p(v: Any) -> str:
    return "n/a" if v is None else ("<0.001" if v < 0.001 else f"{v:.3f}")


def _share(a: dict[str, Any]) -> str:
    return "n/a" if a["agreement"] is None else f"{a['agreement']:.1%} ({a['agree']}/{a['n']})"


def write_baseline_report(run: BaselineRun, out_dir: Path = REPORTS_DIR) -> Path:
    m = run.metrics
    cov, sp, ag = m["coverage"], m["spearman"], m["sign_agreement"]
    pred_lines = [
        "| Window | n | r (LLM) | r (dictionary) | LLM minus dictionary | 95% bootstrap CI |",
        "| --- | --- | --- | --- | --- | --- |",
    ]
    verdicts = []
    for window, label in (("next_day", "next day"), ("same_day", "same day")):
        c = m["prediction"][window]
        ci = f"[{_n(c['ci_low'])}, {_n(c['ci_high'])}]" if c["ci_low"] is not None else "n/a"
        pred_lines.append(
            f"| {label} | {c['n']} | {_n(c['r_llm'])} | {_n(c['r_dict'])} "
            f"| {_n(c['difference'])} | {ci} |"
        )
        if c["llm_beats_dictionary"] is not None:
            verdicts.append(
                f"- {label.capitalize()}: the LLM "
                + (
                    "beat the dictionary (the whole interval is above 0)."
                    if c["llm_beats_dictionary"]
                    else "did not beat the dictionary (the interval includes 0 or is below it)."
                )
            )
    text = f"""# Dictionary baseline for Fed tone

Generated by `python -m marketpulse baseline` at {run.run_at:%Y-%m-%d %H:%M} UTC.
Pre-registered in SPEC 8.6 on 2026-12-05. Word lists: `{run.params["dict_version"]}`.

Score = (hawkish matches - dovish matches) / (hawkish + dovish), 0 when nothing matched.

## 1. Coverage

{cov["matched"]} of {m["statements"]} statements ({_n(cov["share"] and cov["share"] * 100, 1)}%)
contain at least one listed phrase.

## 2. Agreement with the LLM score

Spearman rank correlation between the dictionary score and the LLM score: {_n(sp["rho"])}
(p = {_p(sp["p"])}, n = {sp["n"]}).

## 3. Sign agreement with the actual rate decision

Actual decision = change in the fed funds target from FRED (DFEDTAR, then DFEDTARU from
2008-12-16) between the last date before and the first date after each statement. Found
{m["decisions"]["hike"]} hikes, {m["decisions"]["cut"]} cuts and {m["decisions"]["hold"]} holds.

- Dictionary: {_share(ag["dictionary"])}
- LLM: {_share(ag["llm"])}

## 4. Which tone shift lines up better with the 2-year yield?

Pearson correlation of each tone shift with the 2-year yield's move, on the same meetings.
The interval comes from {run.params["bootstrap_resamples"]:,} paired bootstrap resamples
(seed {run.params["bootstrap_seed"]}).

{chr(10).join(pred_lines)}

{chr(10).join(verdicts) or "Not enough scored meetings to compare yet."}
"""
    out_dir.mkdir(parents=True, exist_ok=True)
    path = out_dir / "tone_baseline.md"
    path.write_text(text, encoding="utf-8")
    return path
