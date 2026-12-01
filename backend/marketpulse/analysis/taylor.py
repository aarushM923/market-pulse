"""The 1993 Taylor rule compared with the actual fed funds rate (SPEC 8.3).

    i = r* + pi + 0.5 * (pi - 2) + 0.5 * 2 * (u* - u)

  r*  = 2   neutral real interest rate
  pi  = core PCE inflation, year over year, percent
  2   = the Fed's inflation target
  u*  = natural rate of unemployment (CBO, FRED NROU)
  u   = unemployment rate (FRED UNRATE)
  2 * (u* - u) is the output gap estimated from the unemployment gap (Okun's law).

The rule is NOT floored at zero: negative values show how much easing the rule wanted
when rates were already at zero (2009, 2020).
"""

from __future__ import annotations

import datetime as dt
from collections import defaultdict
from dataclasses import dataclass

from sqlalchemy import delete, select
from sqlalchemy.orm import Session

from marketpulse.models import Observation, TaylorMonthly

R_STAR = 2.0
INFLATION_TARGET = 2.0
OKUN = 2.0
START = dt.date(2000, 1, 1)


def taylor_rate(pi: float, u: float, u_star: float) -> float:
    return R_STAR + pi + 0.5 * (pi - INFLATION_TARGET) + 0.5 * OKUN * (u_star - u)


def yoy_percent(now: float, year_ago: float) -> float:
    """Year-over-year percent change: 100 * (now / year_ago - 1)."""
    return 100.0 * (now / year_ago - 1.0)


def months_back(day: dt.date, n: int) -> dt.date:
    """First of the month n months before `day`'s month."""
    total = day.year * 12 + (day.month - 1) - n
    return dt.date(total // 12, total % 12 + 1, 1)


def quarter_start(day: dt.date) -> dt.date:
    return dt.date(day.year, 3 * ((day.month - 1) // 3) + 1, 1)


@dataclass(frozen=True)
class TaylorRow:
    month: dt.date
    core_pce_yoy: float
    unemployment: float
    u_star: float
    u_star_carried: bool
    taylor_rate: float
    actual_rate: float | None
    gap: float | None


def compute_taylor(
    pce: dict[dt.date, float],
    unrate: dict[dt.date, float],
    nrou: dict[dt.date, float],
    dff: dict[dt.date, float],
    start: dt.date = START,
) -> list[TaylorRow]:
    """Build monthly rows from raw series (dates are FRED's: first of month or quarter)."""
    # Monthly average of the daily effective fed funds rate.
    by_month: dict[dt.date, list[float]] = defaultdict(list)
    for day, value in dff.items():
        by_month[day.replace(day=1)].append(value)
    actual = {m: sum(v) / len(v) for m, v in by_month.items()}

    nrou_dates = sorted(nrou)
    rows: list[TaylorRow] = []
    for month in sorted(m for m in pce if m >= start and m in unrate):
        year_ago = months_back(month, 12)
        if year_ago not in pce:
            continue
        pi = yoy_percent(pce[month], pce[year_ago])
        q = quarter_start(month)
        carried = q not in nrou
        if carried:
            earlier = [d for d in nrou_dates if d <= q]
            if not earlier:
                continue
            u_star = nrou[earlier[-1]]  # carry the last known quarter forward, flagged
        else:
            u_star = nrou[q]
        u = unrate[month]
        rule = taylor_rate(pi, u, u_star)
        act = actual.get(month)
        rows.append(
            TaylorRow(
                month=month,
                core_pce_yoy=round(pi, 6),
                unemployment=u,
                u_star=u_star,
                u_star_carried=carried,
                taylor_rate=round(rule, 6),
                actual_rate=round(act, 6) if act is not None else None,
                gap=round(act - rule, 6) if act is not None else None,
            )
        )
    return rows


def _series(session: Session, series_id: str) -> dict[dt.date, float]:
    rows = session.execute(
        select(Observation.date, Observation.value).where(Observation.series_id == series_id)
    )
    return {d: v for d, v in rows if v is not None}


def run_taylor(session: Session) -> list[TaylorRow]:
    rows = compute_taylor(
        _series(session, "PCEPILFE"),
        _series(session, "UNRATE"),
        _series(session, "NROU"),
        _series(session, "DFF"),
    )
    session.execute(delete(TaylorMonthly))  # derived table: rebuild it fully each run
    session.add_all(TaylorMonthly(**r.__dict__) for r in rows)
    session.commit()
    return rows
