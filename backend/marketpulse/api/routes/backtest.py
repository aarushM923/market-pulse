"""The most recent backtest run: parameters, metrics and the per-meeting table."""

import datetime as dt
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.api.deps import get_session
from marketpulse.models import BacktestResult

router = APIRouter(tags=["backtest"])


class BacktestOut(BaseModel):
    id: int
    run_at: dt.datetime
    params: dict[str, Any]
    metrics: dict[str, Any]
    rows: list[dict[str, Any]]


@router.get("/backtest", response_model=BacktestOut)
def latest_backtest(session: Annotated[Session, Depends(get_session)]) -> BacktestResult:
    result = session.scalar(select(BacktestResult).order_by(BacktestResult.id.desc()).limit(1))
    if result is None:
        raise HTTPException(404, "No backtest yet. Run `python -m marketpulse backtest`.")
    return result
