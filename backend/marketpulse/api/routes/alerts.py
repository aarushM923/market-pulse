"""Every 2s10s alert, with optional filters by kind and date."""

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.api.deps import get_session
from marketpulse.models import CurveAlert

router = APIRouter(tags=["alerts"])


class AlertOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    date: dt.date
    spread_bps: float
    change_bps: float
    kind: str
    notified_at: dt.datetime | None
    channel: str | None


@router.get("/alerts", response_model=list[AlertOut])
def list_alerts(
    session: Annotated[Session, Depends(get_session)],
    kind: Literal["big_move", "inversion", "uninversion"] | None = None,
    start: dt.date | None = None,
    end: dt.date | None = None,
) -> list[CurveAlert]:
    query = select(CurveAlert).order_by(CurveAlert.date.desc())
    if kind:
        query = query.where(CurveAlert.kind.contains(kind))
    if start:
        query = query.where(CurveAlert.date >= start)
    if end:
        query = query.where(CurveAlert.date <= end)
    return list(session.scalars(query))
