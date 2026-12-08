"""Backtest report writing, plus the end-to-end backtest on a tiny database."""

import datetime as dt
from pathlib import Path

import numpy as np
from sqlalchemy.orm import Session

from marketpulse.analysis import report
from marketpulse.analysis.backtest import run_backtest
from marketpulse.models import FomcStatement, Observation, Series, ToneScore

D = dt.date


def seed_meetings(session: Session, n: int = 30) -> None:
    """n statements, each followed by trading days, with yields that move with tone."""
    session.add(Series(id="DGS2", title="2y", units="Percent", frequency="D"))
    rng = np.random.default_rng(5)
    level = 2.0
    day = D(2010, 1, 4)
    tone = 0.0
    for _ in range(n):
        st = FomcStatement(
            meeting_date=day,
            is_scheduled=True,
            url="u",
            raw_html="",
            clean_text="Committee federal funds",
            text_sha256="x",
        )
        session.add(st)
        session.flush()
        new_tone = float(np.clip(tone + rng.normal(0, 0.3), -1, 1))
        session.add(
            ToneScore(
                statement_id=st.id,
                model="fake",
                prompt_version="v1",
                run_index=0,
                status="ok",
                score=round(new_tone, 2),
                confidence=0.9,
                rate_decision="hold",
                reason="r",
            )
        )
        move = 0.1 * (new_tone - tone) + float(rng.normal(0, 0.01))
        session.add(Observation(series_id="DGS2", date=day, value=round(level, 2)))
        session.add(
            Observation(
                series_id="DGS2", date=day + dt.timedelta(days=1), value=round(level + move, 2)
            )
        )
        level += move
        tone = new_tone
        day += dt.timedelta(days=7)
    session.commit()


def test_run_backtest_and_write_report(session: Session, tmp_path: Path) -> None:
    seed_meetings(session)
    result = run_backtest(session)
    m = result.metrics
    assert m["next_day"]["n"] == 29  # 30 statements, the first has no previous tone
    assert m["next_day"]["pearson_r"] > 0.8  # we built yields to follow tone shifts
    assert m["meets_min_n"] is False  # far below 200 in this toy example

    path = report.write_report(result, out_dir=tmp_path)
    text = path.read_text()
    assert "n | Pearson r" in text
    assert "statistically significant" in text
    assert "## Every meeting used (29)" in text
    assert (tmp_path / "backtest_scatter.svg").read_text().startswith("<svg")
    # SPEC 8.2.1 robustness section: all four tests appear.
    assert "Newey-West p | Permutation p" in text
    assert "Holm-adjusted p" in text
    assert "After correcting for the 8 tests run (Holm)" in text
    # All 29 toy meetings fall before 2015, so the out-of-sample test cannot run.
    assert "Not enough meetings on both sides of the split" in text


def test_interpretation_reports_null_result_honestly() -> None:
    m = {
        "next_day": {
            "n": 210,
            "pearson_r": 0.02,
            "pearson_p": 0.77,
            "hit_rate": 0.5,
            "hit_rate_p": 1.0,
        },
        "same_day": {"n": 210, "pearson_r": 0.31, "pearson_p": 0.00001},
    }
    text = report.interpretation(m)
    assert "not statistically distinguishable from zero" in text
    assert "same-day reaction is positive" in text
    assert "prices the statement's tone on the day itself" in text


def test_interpretation_when_neither_window_shows_a_link() -> None:
    # Both correlations near zero: the report must not claim the market prices tone same day.
    m = {
        "next_day": {
            "n": 224,
            "pearson_r": 0.04,
            "pearson_p": 0.52,
            "hit_rate": 0.52,
            "hit_rate_p": 0.79,
        },
        "same_day": {"n": 224, "pearson_r": 0.05, "pearson_p": 0.46},
    }
    text = report.interpretation(m)
    assert "Neither window shows a link" in text
    assert "on the day itself" not in text


def test_interpretation_flags_a_next_day_link_for_caution() -> None:
    m = {
        "next_day": {"n": 224, "pearson_r": 0.3, "pearson_p": 0.001, "hit_rate": None},
        "same_day": {"n": 224, "pearson_r": 0.05, "pearson_p": 0.46},
    }
    assert "check the Holm-adjusted p-value" in report.interpretation(m)


def test_scatter_svg_handles_empty() -> None:
    assert report.scatter_svg([], None).startswith("<svg")
