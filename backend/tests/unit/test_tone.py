"""Tone scoring with FakeLLM: validation, retry path, idempotency, checks and anchors."""

import datetime as dt
import json
from pathlib import Path

import pytest
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.analysis import tone
from marketpulse.analysis.llm import FakeLLM, LLMError, estimate_cost
from marketpulse.models import FomcStatement, ToneScore

GOOD = {"score": 0.4, "confidence": 0.8, "rate_decision": "hike", "reason": "Raised rates."}


def add_statement(
    session: Session, day: dt.date, text: str = "The Committee raised the federal funds rate."
) -> FomcStatement:
    st = FomcStatement(
        meeting_date=day, is_scheduled=True, url="u", raw_html="", clean_text=text, text_sha256="x"
    )
    session.add(st)
    session.commit()
    return st


def test_valid_reply_is_accepted() -> None:
    out = tone.score_text(FakeLLM([GOOD]), "text")
    assert out.result is not None and out.result.score == 0.4
    assert len(out.attempts) == 1


def test_invalid_json_retries_once_with_error_appended() -> None:
    llm = FakeLLM(["not json {", GOOD])
    out = tone.score_text(llm, "STATEMENT")
    assert out.result is not None
    assert len(llm.calls) == 2
    assert "previous reply was invalid" in llm.calls[1][1]
    assert "JSONDecodeError" in llm.calls[1][1]


def test_out_of_range_score_is_not_clamped_and_fails_after_retry() -> None:
    bad = {**GOOD, "score": 1.4}
    out = tone.score_text(FakeLLM([bad, bad]), "text")
    assert out.result is None
    assert "less than or equal to 1" in (out.error or "")
    assert len(out.attempts) == 2


def test_bad_rate_decision_and_confidence_rejected() -> None:
    with pytest.raises(ValueError):
        tone.ToneResult.model_validate({**GOOD, "rate_decision": "pause"})
    with pytest.raises(ValueError):
        tone.ToneResult.model_validate({**GOOD, "confidence": -0.1})


def test_provider_error_marks_failure_without_retry() -> None:
    class Refuser(FakeLLM):
        def complete_json(self, system, user, schema):  # type: ignore[no-untyped-def]
            raise LLMError("refusal")

    out = tone.score_text(Refuser(), "text")
    assert out.result is None and out.error == "refusal" and len(out.attempts) == 1


def test_prompt_is_v1_and_date_is_not_sent(session: Session) -> None:
    add_statement(session, dt.date(2022, 6, 15))
    llm = FakeLLM(responder=lambda _: GOOD)
    tone.score_statements(session, llm)
    system, user = llm.calls[0]
    assert system == tone.PROMPT_V1
    assert "2022" not in system + user
    row = session.scalar(select(ToneScore))
    assert row is not None and row.raw_response["meeting_date"] == "2022-06-15"  # kept for records


def test_scoring_is_idempotent_and_retries_failures(session: Session) -> None:
    a = add_statement(session, dt.date(2020, 1, 29))
    add_statement(session, dt.date(2020, 3, 3))
    llm = FakeLLM(replies=[GOOD, "bad", "bad"])  # first ok, second fails twice
    assert tone.score_statements(session, llm) == {"skipped": 0, "ok": 1, "failed": 1}

    llm2 = FakeLLM(replies=[GOOD])
    assert tone.score_statements(session, llm2) == {"skipped": 1, "ok": 1, "failed": 0}
    assert len(llm2.calls) == 1  # only the failed one was rescored
    rows = session.scalars(select(ToneScore)).all()
    assert len(rows) == 2 and all(r.status == "ok" for r in rows)
    assert any(r.statement_id == a.id for r in rows)


def test_dry_run_estimate_math(session: Session) -> None:
    add_statement(session, dt.date(2020, 1, 29), text="x" * 4000)  # 1,000 tokens
    est = tone.dry_run(session, "gpt-4o-mini")
    prompt_tokens = len(tone.PROMPT_V1) // 4
    assert est["statements_to_score"] == 1
    assert est["stability_calls"] == 50  # 25 statements x 2 extra runs
    per = 1000 + prompt_tokens
    assert est["est_input_tokens"] == per + 50 * per
    assert est["est_output_tokens"] == 51 * tone.EST_OUTPUT_TOKENS
    assert not est["over_cap"]


def test_estimate_cost() -> None:
    # 1M input tokens at $0.15 + 1M output tokens at $0.60 = $0.75
    assert estimate_cost("gpt-4o-mini", 1_000_000, 1_000_000) == pytest.approx(0.75)
    assert estimate_cost("claude-haiku-5-5", 2_000_000, 0) == pytest.approx(0.20)


def test_mean_abs_run_difference_hand_value() -> None:
    # Statement 1: (0.5, 0.6, 0.5) -> pair diffs 0.1, 0.0, 0.1
    # Statement 2: (-0.2, -0.2, -0.2) -> 0, 0, 0
    # Mean of the six diffs = 0.2 / 6 = 0.0333...
    runs = {1: [0.5, 0.6, 0.5], 2: [-0.2, -0.2, -0.2]}
    assert tone.mean_abs_run_difference(runs) == pytest.approx(0.2 / 6)


def test_stability_sample_is_fixed_and_size_25() -> None:
    ids = list(range(1, 228))
    first = tone.stability_sample_ids(ids)
    assert first == tone.stability_sample_ids(list(reversed(ids)))
    assert len(first) == 25


def test_stability_check_with_fake(session: Session) -> None:
    for m in range(1, 13):
        add_statement(session, dt.date(2019, m, 1))
    out = tone.stability_check(session, FakeLLM(responder=lambda _: GOOD))
    assert out == {"statements": 12, "mean_abs_diff": 0.0, "target": 0.1, "passes": True}


def test_sign_agreement_hand_value() -> None:
    pairs = [("hike", 0.5), ("hike", -0.1), ("cut", -0.7), ("cut", -0.2), ("hold", 0.9)]
    share, n = tone.sign_agreement(pairs)
    assert n == 4 and share == pytest.approx(0.75)  # 3 of 4 hikes/cuts match


def test_anchor_rules_on_recorded_replies(fixtures_dir: Path) -> None:
    replies = json.loads((fixtures_dir / "llm" / "anchor_responses.json").read_text())
    scores = {}
    for day, reply in replies.items():
        if day.startswith("_"):
            continue
        scores[dt.date.fromisoformat(day)] = tone.ToneResult.model_validate(reply).score
    assert all(tone.check_anchors(scores).values())


def test_anchor_rules_fail_when_wrong() -> None:
    checks = tone.check_anchors({tone.ANCHOR_DOVISH: -0.2, tone.ANCHOR_HAWKISH: 0.5})
    assert checks == {
        "dec_2008_below_minus_0.5": False,
        "jun_2022_above_plus_0.5": False,
        "calendar_guidance_hold_below_0": False,
    }
