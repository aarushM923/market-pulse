"""Yield-curve PCA (SPEC 8.5): the latest run and the running total of each factor."""

import datetime as dt
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.analysis.curve_pca import MATURITY_LABELS
from marketpulse.api.deps import get_session
from marketpulse.models import CurveFactor, CurvePcaRun

router = APIRouter(tags=["curve"])


class FactorPoint(BaseModel):
    date: dt.date
    level: float
    slope: float
    curvature: float


class CurveOut(BaseModel):
    id: int
    run_at: dt.datetime
    maturities: list[str]
    loadings: dict[str, list[float]]
    explained_variance: list[float]
    metrics: dict[str, Any]
    history: list[FactorPoint]


@router.get("/curve", response_model=CurveOut)
def curve(
    session: Annotated[Session, Depends(get_session)],
    max_points: Annotated[int, Query(ge=10, le=20000)] = 1500,
) -> CurveOut:
    run = session.scalar(select(CurvePcaRun).order_by(CurvePcaRun.id.desc()).limit(1))
    if run is None:
        raise HTTPException(404, "No curve PCA yet. Run `python -m marketpulse curve`.")
    # Running totals show where each factor has taken the curve since 2000.
    totals = [0.0, 0.0, 0.0]
    history: list[FactorPoint] = []
    for f in session.scalars(select(CurveFactor).order_by(CurveFactor.date)):
        totals = [totals[0] + f.level, totals[1] + f.slope, totals[2] + f.curvature]
        history.append(
            FactorPoint(date=f.date, level=totals[0], slope=totals[1], curvature=totals[2])
        )
    # Thin long histories for the chart, always keeping the last point.
    step = max(1, len(history) // max_points)
    if step > 1:
        history = history[::step] + ([history[-1]] if (len(history) - 1) % step else [])
    return CurveOut(
        id=run.id,
        run_at=run.run_at,
        maturities=run.params.get("maturities", list(MATURITY_LABELS)),
        loadings=run.loadings,
        explained_variance=run.explained_variance,
        metrics=run.metrics,
        history=history,
    )
