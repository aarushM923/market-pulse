"""Monthly Taylor rule versus the actual fed funds rate."""

import datetime as dt
from typing import Annotated

from fastapi import APIRouter, Depends
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.api.deps import get_session
from marketpulse.models import TaylorMonthly

router = APIRouter(tags=["taylor"])


class TaylorOut(BaseModel):
    model_config = ConfigDict(from_attributes=True)  # build from SQLAlchemy rows

    month: dt.date
    core_pce_yoy: float
    unemployment: float
    u_star: float
    u_star_carried: bool
    taylor_rate: float
    actual_rate: float | None
    gap: float | None


@router.get("/taylor", response_model=list[TaylorOut])
def taylor(session: Annotated[Session, Depends(get_session)]) -> list[TaylorMonthly]:
    return list(session.scalars(select(TaylorMonthly).order_by(TaylorMonthly.month)))
