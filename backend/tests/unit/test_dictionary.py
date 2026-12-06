"""Dictionary baseline (SPEC 8.6): hand-counted phrases, word boundaries, the actual rate
decision from FRED, and the pre-registered comparisons."""

import datetime as dt
from pathlib import Path

import numpy as np
import pytest
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from marketpulse.analysis import dictionary as dc
from marketpulse.analysis.backtest import EventRow
from marketpulse.models import DictionaryScore, FomcStatement, Observation, Series, ToneScore

D = dt.date


def test_word_lists_match_the_spec() -> None:
    # SPEC 8.6 lists 15 hawkish and 17 dovish phrases; none may appear in both lists.
    assert len(dc.HAWKISH) == 15 and len(dc.DOVISH) == 17
    assert not set(dc.HAWKISH) & set(dc.DOVISH)


def test_dovish_statement_hand_count() -> None:
    text = (
        "The Committee decided today to lower its target for the federal funds rate. "
        "Downside risks remain, and weakness in housing and a weakening labor market point "
        "to slack. Inflation pressures have eased. The release of data was delayed."
    )
    r = dc.score_text(text)
    # Hawkish: "inflation pressures" (1).
    # Dovish: "lower its target", "downside risks", weak* x2 (weakness, weakening), "slack",
    # "eased" = 6. "release" must not count as "ease".
    assert (r.hawkish, r.dovish) == (1, 6)
    assert r.matched["weak*"] == 2 and "ease" not in r.matched
    assert r.score == pytest.approx((1 - 6) / 7)  # -0.714


def test_hawkish_statement_hand_count() -> None:
    text = (
        "Some further tightening may be needed. Further increases in the target range are "
        "likely given inflationary pressures and upside risks."
    )
    r = dc.score_text(text)
    # tighten* (tightening), "further increases", "inflationary pressures", "upside risks".
    # "inflationary pressures" must not also count as "inflation pressures".
    assert (r.hawkish, r.dovish) == (4, 0)
    assert "inflation pressures" not in r.matched
    assert r.score == 1.0


def test_phrases_match_across_line_breaks_and_capitals() -> None:
    r = dc.score_text("Policy remains highly\naccommodative. The Committee will be Patient.")
    assert r.matched == {"highly accommodative": 1, "patient": 1}


def test_score_formula() -> None:
    assert dc.dict_score(3, 1) == 0.5  # (3 - 1) / 4
    assert dc.dict_score(0, 0) == 0.0
    assert dc.dict_score(0, 2) == -1.0


def test_actual_decision_uses_both_target_series() -> None:
    target = dc.target_series(
        {D(2001, 1, 2): 6.5, D(2001, 1, 4): 6.0, D(2008, 12, 15): 1.0, D(2008, 12, 16): 1.0},
        {D(2008, 12, 16): 0.25, D(2008, 12, 17): 0.25, D(2015, 12, 15): 0.25, D(2015, 12, 17): 0.5},
    )
    assert D(2008, 12, 16) in target and target[D(2008, 12, 16)] == 0.25  # range from 12/16
    assert dc.actual_decision(D(2001, 1, 3), target) == "cut"  # 6.5 -> 6.0
    assert dc.actual_decision(D(2008, 12, 16), target) == "cut"  # 1.0 -> 0.25
    assert dc.actual_decision(D(2015, 12, 16), target) == "hike"  # 0.25 -> 0.5
    assert dc.actual_decision(D(2008, 12, 17), target) == "hold"  # 0.25 before and after
    assert dc.actual_decision(D(2030, 1, 1), target) is None  # nothing after


def test_sign_agreement_hand_example() -> None:
    # Hikes: 0.5 agrees, -0.2 does not. Cuts: -0.4 agrees, 0.0 does not. The hold is ignored.
    out = dc.sign_agreement(
        [(0.5, "hike"), (-0.2, "hike"), (-0.4, "cut"), (0.0, "cut"), (0.3, "hold"), (0.1, None)]
    )
    assert out == {"agreement": 0.5, "agree": 2, "n": 4}


def _event(date: str, shift: float, move: float) -> EventRow:
    return EventRow(date, True, 0.0, 0.0, shift, None, None, None, None, None, move, move)


def test_compare_prediction_llm_beats_a_noisy_dictionary() -> None:
    rng = np.random.default_rng(42)
    shifts = rng.normal(size=200)
    moves = 5 * shifts + rng.normal(size=200)  # the yield follows the LLM shift closely
    noisy = shifts + 3 * rng.normal(size=200)  # the dictionary sees it through noise
    dates = [f"{2000 + i // 8}-{1 + i % 8:02d}-15" for i in range(200)]
    llm = {d: _event(d, float(s), float(m)) for d, s, m in zip(dates, shifts, moves, strict=True)}
    dic = {d: _event(d, float(s), float(m)) for d, s, m in zip(dates, noisy, moves, strict=True)}
    out = dc.compare_prediction(llm, dic, "next_day_bps")
    assert out["n"] == 200
    assert out["r_llm"] > 0.9 > out["r_dict"]
    assert out["ci_low"] > 0 and out["llm_beats_dictionary"] is True
    assert dc.compare_prediction(llm, dic, "next_day_bps") == out  # seed 42: reproducible


def test_compare_prediction_too_few_meetings() -> None:
    out = dc.compare_prediction({}, {}, "next_day_bps")
    assert out["n"] == 0 and out["llm_beats_dictionary"] is None


def test_run_baseline_stores_scores_and_writes_report(session: Session, tmp_path: Path) -> None:
    rng = np.random.default_rng(0)
    session.add_all(
        [
            Series(id="DGS2", title="2y", units="Percent", frequency="D"),
            Series(id="DFEDTAR", title="t", units="Percent", frequency="D"),
            Series(id="DFEDTARU", title="u", units="Percent", frequency="D"),
        ]
    )
    texts = [
        "Further tightening is likely given inflation pressures.",
        "The Committee decided to lower its target; downside risks and weakness persist.",
        "Policy remains highly accommodative for an extended period.",
        "The Committee will be patient.",
        "Nothing to see here.",
    ]
    day = D(2005, 1, 3)
    level = 3.0
    target = 2.0
    for i in range(40):
        st = FomcStatement(
            meeting_date=day,
            is_scheduled=True,
            url="u",
            raw_html="",
            clean_text=texts[i % 5],
            text_sha256="x",
        )
        session.add(st)
        session.flush()
        session.add(
            ToneScore(
                statement_id=st.id,
                model="fake",
                prompt_version="v1",
                run_index=0,
                status="ok",
                score=float(np.clip(rng.normal(0, 0.5), -1, 1)),
            )
        )
        # The target rises after every 1st text (hawkish) and falls after every 2nd (dovish).
        session.add(Observation(series_id="DFEDTAR", date=day - dt.timedelta(days=1), value=target))
        target += {0: 0.25, 1: -0.25}.get(i % 5, 0.0)
        session.add(Observation(series_id="DFEDTAR", date=day + dt.timedelta(days=1), value=target))
        for k in range(2):
            session.add(
                Observation(
                    series_id="DGS2", date=day + dt.timedelta(days=k), value=round(level, 2)
                )
            )
            level += float(rng.normal(0, 0.05))
        day += dt.timedelta(days=7)
    session.commit()

    run = dc.run_baseline(session)
    m = run.metrics
    assert session.scalar(select(func.count()).select_from(DictionaryScore)) == 40
    assert m["coverage"] == {"matched": 32, "share": 0.8}  # every 5th text has no phrase
    assert m["decisions"] == {"hike": 8, "cut": 8, "hold": 24}
    # The word lists get every hike and cut right in this toy data.
    assert m["sign_agreement"]["dictionary"] == {"agreement": 1.0, "agree": 16, "n": 16}
    assert m["prediction"]["next_day"]["n"] == 39
    dc.run_baseline(session)  # rerun replaces the scores instead of adding more
    assert session.scalar(select(func.count()).select_from(DictionaryScore)) == 40

    text = dc.write_baseline_report(run, out_dir=tmp_path).read_text()
    assert "32 of 40 statements (80.0%)" in text
    assert "Dictionary: 100.0% (16/16)" in text


def test_run_baseline_without_statements_raises(session: Session) -> None:
    with pytest.raises(RuntimeError, match="ingest fomc"):
        dc.run_baseline(session)
