"""Series data for the dashboard, with optional date range and transforms."""

import datetime as dt
from typing import Annotated, Literal

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.analysis.taylor import months_back, yoy_percent
from marketpulse.api.deps import get_session
from marketpulse.models import Observation, Series

router = APIRouter(tags=["dashboard"])

Transform = Literal["level", "yoy", "diff"]


class Point(BaseModel):
    date: dt.date
    value: float


class SeriesInfo(BaseModel):
    id: str
    title: str
    units: str
    frequency: str
    last_fetched_at: dt.datetime | None


class SeriesData(BaseModel):
    id: str
    title: str
    units: str
    transform: Transform
    points: list[Point]
    latest: Point | None


def apply_transform(points: list[tuple[dt.date, float]], transform: Transform) -> list[Point]:
    """level: as is. yoy: % change vs 12 months earlier (monthly series). diff: change vs
    the previous observation (used for monthly payroll change, in thousands of jobs)."""
    if transform == "level":
        return [Point(date=d, value=v) for d, v in points]
    if transform == "diff":
        return [
            Point(date=b[0], value=round(b[1] - a[1], 6))
            for a, b in zip(points, points[1:], strict=False)
        ]
    by_date = dict(points)
    out = []
    for d, v in points:
        base = by_date.get(months_back(d, 12))
        if base:
            out.append(Point(date=d, value=round(yoy_percent(v, base), 6)))
    return out


def thin(points: list[Point], max_points: int | None) -> list[Point]:
    """Keep every k-th point so long daily series stay fast to draw; always keep the last."""
    if not max_points or len(points) <= max_points:
        return points
    step = -(-len(points) // max_points)  # ceiling division
    kept = points[::step]
    if kept[-1] != points[-1]:
        kept.append(points[-1])
    return kept


@router.get("/series", response_model=list[SeriesInfo])
def list_series(session: Annotated[Session, Depends(get_session)]) -> list[Series]:
    return list(session.scalars(select(Series).order_by(Series.id)))


@router.get("/series/{series_id}", response_model=SeriesData)
def get_series(
    series_id: str,
    session: Annotated[Session, Depends(get_session)],
    start: dt.date | None = None,
    end: dt.date | None = None,
    transform: Transform = "level",
    max_points: Annotated[int | None, Query(ge=10, le=20000)] = None,
) -> SeriesData:
    meta = session.get(Series, series_id.upper())
    if meta is None:
        raise HTTPException(404, f"Unknown series {series_id}")
    rows = session.execute(
        select(Observation.date, Observation.value)
        .where(Observation.series_id == meta.id, Observation.value.is_not(None))
        .order_by(Observation.date)
    )
    raw = [(d, float(v)) for d, v in rows if v is not None]
    # Transform the full history first (yoy needs data from before `start`), then filter.
    pts = apply_transform(raw, transform)
    pts = [p for p in pts if (start is None or p.date >= start) and (end is None or p.date <= end)]
    return SeriesData(
        id=meta.id,
        title=meta.title,
        units="Percent change from year ago" if transform == "yoy" else meta.units,
        transform=transform,
        points=thin(pts, max_points),
        latest=pts[-1] if pts else None,
    )
