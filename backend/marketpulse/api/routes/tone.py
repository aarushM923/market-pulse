"""Tone scores for every statement, and the full text of one statement."""

import datetime as dt
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.analysis.dictionary import DICT_VERSION
from marketpulse.analysis.tone import PROMPT_VERSION, primary_scores, quality_report
from marketpulse.api.deps import get_session
from marketpulse.models import BaselineRun, DictionaryScore, FomcStatement, ToneScore

router = APIRouter(tags=["tone"])


class ToneRow(BaseModel):
    statement_id: int
    meeting_date: dt.date
    is_scheduled: bool
    score: float
    confidence: float | None
    rate_decision: str | None
    reason: str | None
    url: str
    dict_score: float | None = None  # word-count baseline (SPEC 8.6), once computed


class StatementDetail(BaseModel):
    id: int
    meeting_date: dt.date
    is_scheduled: bool
    url: str
    clean_text: str
    score: float | None
    confidence: float | None
    rate_decision: str | None
    reason: str | None
    model: str | None
    dict_score: float | None = None
    dict_terms: dict[str, int] | None = None


def dictionary_scores(session: Session) -> dict[int, DictionaryScore]:
    rows = session.scalars(
        select(DictionaryScore).where(DictionaryScore.dict_version == DICT_VERSION)
    )
    return {d.statement_id: d for d in rows}


@router.get("/tone", response_model=list[ToneRow])
def list_tone(session: Annotated[Session, Depends(get_session)]) -> list[ToneRow]:
    words = dictionary_scores(session)
    return [
        ToneRow(
            statement_id=s.id,
            meeting_date=s.meeting_date,
            is_scheduled=s.is_scheduled,
            score=t.score or 0.0,
            confidence=t.confidence,
            rate_decision=t.rate_decision,
            reason=t.reason,
            url=s.url,
            dict_score=words[s.id].score if s.id in words else None,
        )
        for s, t in primary_scores(session)
    ]


@router.get("/tone/quality")
def tone_quality(session: Annotated[Session, Depends(get_session)]) -> dict[str, Any]:
    return quality_report(session)


@router.get("/tone/baseline")
def tone_baseline(session: Annotated[Session, Depends(get_session)]) -> dict[str, Any]:
    run = session.scalar(select(BaselineRun).order_by(BaselineRun.id.desc()).limit(1))
    if run is None:
        raise HTTPException(404, "No baseline yet. Run `python -m marketpulse baseline`.")
    return {"id": run.id, "run_at": run.run_at, "params": run.params, "metrics": run.metrics}


@router.get("/statements/{statement_id}", response_model=StatementDetail)
def get_statement(
    statement_id: int, session: Annotated[Session, Depends(get_session)]
) -> StatementDetail:
    st = session.get(FomcStatement, statement_id)
    if st is None:
        raise HTTPException(404, "Statement not found")
    score = session.scalar(
        select(ToneScore).where(
            ToneScore.statement_id == st.id,
            ToneScore.run_index == 0,
            ToneScore.prompt_version == PROMPT_VERSION,
            ToneScore.status == "ok",
        )
    )
    words = session.scalar(
        select(DictionaryScore).where(
            DictionaryScore.statement_id == st.id, DictionaryScore.dict_version == DICT_VERSION
        )
    )
    return StatementDetail(
        id=st.id,
        meeting_date=st.meeting_date,
        is_scheduled=st.is_scheduled,
        url=st.url,
        clean_text=st.clean_text,
        score=score.score if score else None,
        confidence=score.confidence if score else None,
        rate_decision=score.rate_decision if score else None,
        reason=score.reason if score else None,
        model=score.model if score else None,
        dict_score=words.score if words else None,
        dict_terms=words.matched_terms if words else None,
    )
