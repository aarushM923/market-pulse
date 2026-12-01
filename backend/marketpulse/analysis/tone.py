"""Fed tone scoring with an LLM (SPEC 8.1).

Each FOMC statement gets a score from -1 (leans toward cutting / loose policy) to +1
(leans toward raising / tight policy), plus a confidence, the rate decision and a
one-sentence reason. The statement's date is never put in the prompt, to limit
look-ahead bias (the model "remembering" what happened next).
"""

from __future__ import annotations

import datetime as dt
import itertools
import json
import logging
import random
from dataclasses import dataclass
from typing import Any, Literal

from pydantic import BaseModel, Field, ValidationError
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.analysis.llm import LLM, LLMError, estimate_cost
from marketpulse.db import upsert
from marketpulse.models import FomcStatement, ToneScore, utcnow

log = logging.getLogger(__name__)

# Bump PROMPT_VERSION whenever PROMPT_V1's text changes, so old and new scores never mix.
PROMPT_VERSION = "v1"
PROMPT_V1 = (
    "You are a monetary policy analyst. Read this FOMC statement and judge only from its "
    "text which direction it leans on the federal funds rate. Score from -1.0 (strongly "
    "leans toward cutting or keeping policy very loose) through 0.0 (balanced) to +1.0 "
    "(strongly leans toward raising or keeping policy very tight). Consider the rate "
    "decision itself, guidance about future moves, and how the Committee describes "
    "inflation and employment risks. Do not use any knowledge of what happened after this "
    "statement. Return JSON with fields: score (number), confidence (number 0 to 1), "
    "rate_decision (one of hike, cut, hold, other), reason (one sentence, under 30 words, "
    "quoting or paraphrasing the statement)."
)

# The JSON shape we ask the provider to enforce. Ranges are checked by pydantic below,
# because providers' structured-output modes do not enforce numeric minimum/maximum.
TONE_SCHEMA: dict[str, Any] = {
    "type": "object",
    "properties": {
        "score": {"type": "number"},
        "confidence": {"type": "number"},
        "rate_decision": {"type": "string", "enum": ["hike", "cut", "hold", "other"]},
        "reason": {"type": "string"},
    },
    "required": ["score", "confidence", "rate_decision", "reason"],
    "additionalProperties": False,
}

STABILITY_SAMPLE = 25
STABILITY_RUNS = 3
STABILITY_SEED = 42
EST_OUTPUT_TOKENS = 300  # generous: reason sentence plus any model reasoning tokens
COST_CAP_USD = 10.0  # SPEC 12 hard cap


class ToneResult(BaseModel):
    """Validated LLM answer. Out-of-range values raise instead of being clamped."""

    score: float = Field(ge=-1.0, le=1.0)
    confidence: float = Field(ge=0.0, le=1.0)
    rate_decision: Literal["hike", "cut", "hold", "other"]
    reason: str = Field(min_length=1)


@dataclass
class ScoreOutcome:
    result: ToneResult | None  # None means the statement failed twice
    attempts: list[dict[str, Any]]  # raw model replies, kept for the audit trail
    error: str | None = None


def score_text(llm: LLM, statement_text: str) -> ScoreOutcome:
    """Score one statement. On bad JSON or out-of-range values, retry once with the error."""
    attempts: list[dict[str, Any]] = []
    user = statement_text
    error = ""
    for _ in range(2):
        try:
            resp = llm.complete_json(PROMPT_V1, user, TONE_SCHEMA)
        except LLMError as exc:
            error = str(exc)
            attempts.append({"error": error})
            break  # provider-level failure (e.g. refusal): no point retrying the same text
        attempts.append(
            {
                "text": resp.text,
                "input_tokens": resp.input_tokens,
                "output_tokens": resp.output_tokens,
            }
        )
        try:
            return ScoreOutcome(ToneResult.model_validate(json.loads(resp.text)), attempts)
        except (json.JSONDecodeError, ValidationError) as exc:
            error = f"{type(exc).__name__}: {exc}"
            user = (
                f"{statement_text}\n\nYour previous reply was invalid: {error}\n"
                "Reply again with valid JSON that follows the instructions exactly."
            )
    return ScoreOutcome(None, attempts, error)


def _done_keys(session: Session, model: str, run_index: int) -> set[int]:
    rows = session.scalars(
        select(ToneScore.statement_id).where(
            ToneScore.model == model,
            ToneScore.prompt_version == PROMPT_VERSION,
            ToneScore.run_index == run_index,
            ToneScore.status == "ok",
        )
    )
    return set(rows)


def score_statements(
    session: Session,
    llm: LLM,
    run_index: int = 0,
    statement_ids: list[int] | None = None,
) -> dict[str, int]:
    """Score every statement that lacks an ok score for this model and prompt version.

    Idempotent: rerunning skips finished statements and retries only failed ones.
    """
    done = _done_keys(session, llm.model, run_index)
    query = select(FomcStatement).order_by(FomcStatement.meeting_date)
    if statement_ids is not None:
        query = query.where(FomcStatement.id.in_(statement_ids))
    todo = [s for s in session.scalars(query) if s.id not in done]
    counts = {"skipped": len(done), "ok": 0, "failed": 0}
    for st in todo:
        outcome = score_text(llm, st.clean_text)
        r = outcome.result
        row = {
            "statement_id": st.id,
            "model": llm.model,
            "prompt_version": PROMPT_VERSION,
            "run_index": run_index,
            "status": "ok" if r else "failed",
            "score": r.score if r else None,
            "confidence": r.confidence if r else None,
            "reason": r.reason if r else outcome.error,
            "rate_decision": r.rate_decision if r else None,
            "raw_response": {
                "attempts": outcome.attempts,
                "meeting_date": st.meeting_date.isoformat(),
            },
            "created_at": utcnow(),
        }
        upsert(
            session,
            ToneScore.__table__,
            [row],
            key_columns=["statement_id", "model", "prompt_version", "run_index"],
        )
        session.commit()  # commit each one so a crash halfway keeps finished work
        counts["ok" if r else "failed"] += 1
        log.info("%s run %d: %s", st.meeting_date, run_index, row["status"])
    return counts


# --------------------------------------------------------------------------- dry run


def estimate_tokens(text: str) -> int:
    """Rough token count: English averages about 4 characters per token."""
    return max(1, len(text) // 4)


def dry_run(session: Session, model: str) -> dict[str, Any]:
    """Count statements and tokens and estimate cost before spending anything (gate H3)."""
    done = _done_keys(session, model, 0)
    statements = [s for s in session.scalars(select(FomcStatement)) if s.id not in done]
    prompt_tokens = estimate_tokens(PROMPT_V1)
    per_statement = [prompt_tokens + estimate_tokens(s.clean_text) for s in statements]
    avg = sum(per_statement) / len(per_statement) if per_statement else 0.0
    stability_calls = STABILITY_SAMPLE * (STABILITY_RUNS - 1)  # run 0 is the main pass
    calls = len(statements) + stability_calls
    input_tokens = int(sum(per_statement) + stability_calls * avg)
    output_tokens = calls * EST_OUTPUT_TOKENS
    cost = estimate_cost(model, input_tokens, output_tokens)
    return {
        "model": model,
        "statements_to_score": len(statements),
        "stability_calls": stability_calls,
        "total_calls": calls,
        "est_input_tokens": input_tokens,
        "est_output_tokens": output_tokens,
        "est_cost_usd": round(cost, 4),
        "over_cap": cost > COST_CAP_USD,
    }


# --------------------------------------------------------------------------- checks


def mean_abs_run_difference(runs: dict[int, list[float]]) -> float:
    """Average |score_a - score_b| over every pair of runs of every statement.

    runs maps statement id -> its scores from runs 0, 1, 2. With scores (0.5, 0.6, 0.5)
    the pairs differ by 0.1, 0.0, 0.1, so that statement contributes 0.0667.
    """
    diffs = [abs(a - b) for scores in runs.values() for a, b in itertools.combinations(scores, 2)]
    return sum(diffs) / len(diffs) if diffs else 0.0


def stability_sample_ids(all_ids: list[int], n: int = STABILITY_SAMPLE) -> list[int]:
    """The same random 25 statements every time (fixed seed), so the check is repeatable."""
    rng = random.Random(STABILITY_SEED)
    return sorted(rng.sample(sorted(all_ids), min(n, len(all_ids))))


def stability_check(session: Session, llm: LLM) -> dict[str, Any]:
    ids = stability_sample_ids(list(session.scalars(select(FomcStatement.id))))
    for run in range(STABILITY_RUNS):
        score_statements(session, llm, run_index=run, statement_ids=ids)
    rows = session.scalars(
        select(ToneScore).where(
            ToneScore.statement_id.in_(ids),
            ToneScore.model == llm.model,
            ToneScore.prompt_version == PROMPT_VERSION,
            ToneScore.status == "ok",
        )
    )
    runs: dict[int, list[float]] = {}
    for r in rows:
        if r.score is not None:
            runs.setdefault(r.statement_id, []).append(r.score)
    complete = {k: v for k, v in runs.items() if len(v) == STABILITY_RUNS}
    mad = mean_abs_run_difference(complete)
    return {
        "statements": len(complete),
        "mean_abs_diff": round(mad, 4),
        "target": 0.1,
        "passes": mad < 0.1,
    }


def sign_agreement(pairs: list[tuple[str, float]]) -> tuple[float, int]:
    """Share of hikes with score > 0 and cuts with score < 0. Returns (share, count)."""
    relevant = [(d, s) for d, s in pairs if d in ("hike", "cut")]
    if not relevant:
        return 0.0, 0
    hits = sum(1 for d, s in relevant if (s > 0 if d == "hike" else s < 0))
    return hits / len(relevant), len(relevant)


# Sanity anchors (SPEC 8.1).
ANCHOR_DOVISH = dt.date(2008, 12, 16)  # cut to 0 to 0.25%: must be below -0.5
ANCHOR_HAWKISH = dt.date(2022, 6, 15)  # 75 bp hike: must be above +0.5
# Holds in 2011-2015 with calendar-based guidance ("at least through mid-2013", etc.).
ANCHOR_CALENDAR_HOLDS = (
    dt.date(2011, 8, 9),
    dt.date(2012, 1, 25),
    dt.date(2012, 9, 13),
)


def check_anchors(scores: dict[dt.date, float]) -> dict[str, bool]:
    """Apply the three anchor rules to a {meeting_date: score} map."""
    return {
        "dec_2008_below_minus_0.5": scores.get(ANCHOR_DOVISH, 0.0) < -0.5,
        "jun_2022_above_plus_0.5": scores.get(ANCHOR_HAWKISH, 0.0) > 0.5,
        "calendar_guidance_hold_below_0": any(
            scores[d] < 0 for d in ANCHOR_CALENDAR_HOLDS if d in scores
        ),
    }


def primary_scores(
    session: Session, model: str | None = None
) -> list[tuple[FomcStatement, ToneScore]]:
    """Statement and its run-0 ok score for the current prompt, in date order.

    If model is None, use the model with the most scores (normally the only one).
    """
    if model is None:
        models = [
            m
            for m in session.scalars(
                select(ToneScore.model).where(
                    ToneScore.prompt_version == PROMPT_VERSION, ToneScore.status == "ok"
                )
            )
        ]
        if not models:
            return []
        model = max(set(models), key=models.count)
    rows = session.execute(
        select(FomcStatement, ToneScore)
        .join(ToneScore, ToneScore.statement_id == FomcStatement.id)
        .where(
            ToneScore.model == model,
            ToneScore.prompt_version == PROMPT_VERSION,
            ToneScore.run_index == 0,
            ToneScore.status == "ok",
        )
        .order_by(FomcStatement.meeting_date)
    )
    return [(s, t) for s, t in rows]


def quality_report(session: Session) -> dict[str, Any]:
    pairs = primary_scores(session)
    share, n = sign_agreement(
        [(t.rate_decision or "", t.score) for _, t in pairs if t.score is not None]
    )
    anchors = check_anchors({s.meeting_date: t.score for s, t in pairs if t.score is not None})
    return {
        "scored": len(pairs),
        "sign_agreement": round(share, 4),
        "sign_agreement_n": n,
        "anchors": anchors,
    }
