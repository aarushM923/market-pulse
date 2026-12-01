"""Tone scores for every statement, and the full text of one statement."""

import datetime as dt
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.analysis.tone import PROMPT_VERSION, primary_scores, quality_report
from marketpulse.api.deps import get_session
from marketpulse.models import FomcStatement, ToneScore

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


@router.get("/tone", response_model=list[ToneRow])
def list_tone(session: Annotated[Session, Depends(get_session)]) -> list[ToneRow]:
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
        )
        for s, t in primary_scores(session)
    ]


@router.get("/tone/quality")
def tone_quality(session: Annotated[Session, Depends(get_session)]) -> dict[str, Any]:
    return quality_report(session)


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
    )
