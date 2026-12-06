"""Monthly Taylor rule versus the actual fed funds rate."""

import datetime as dt
from typing import Annotated, Any

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, ConfigDict
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.analysis.taylor import OKUN
from marketpulse.analysis.taylor_estimate import implied_target
from marketpulse.api.deps import get_session
from marketpulse.models import TaylorEstimate, TaylorMonthly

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


def _coef(block: dict[str, Any] | None, name: str) -> tuple[float | None, float | None]:
    if not block or name not in block:
        return None, None
    return block[name]["estimate"], block[name]["se"]


@router.get("/taylor/estimate")
def taylor_estimate(session: Annotated[Session, Depends(get_session)]) -> dict[str, Any]:
    """Estimated rule (SPEC 8.7): every sample, the rolling coefficients, and the implied
    target from the primary (ex_zlb) estimate for every month."""
    rows = list(session.scalars(select(TaylorEstimate).order_by(TaylorEstimate.id)))
    if not rows:
        raise HTTPException(404, "No estimate yet. Run `python -m marketpulse taylor-estimate`.")
    samples = {r.sample: {**r.coefficients, **r.metrics} for r in rows if r.sample != "rolling"}
    rolling = []
    windows = [r for r in rows if r.sample == "rolling" and r.window_end is not None]
    for r in sorted(windows, key=lambda r: r.window_end or dt.date.min):
        rho, rho_se = _coef(r.coefficients["reduced"], "rho")
        beta, beta_se = _coef(r.coefficients["long_run"], "beta")
        gamma, gamma_se = _coef(r.coefficients["long_run"], "gamma")
        rolling.append(
            {
                "window_end": r.window_end,
                "n": r.metrics["n"],
                "rho": rho,
                "rho_se": rho_se,
                "beta": beta,
                "beta_se": beta_se,
                "gamma": gamma,
                "gamma_se": gamma_se,
            }
        )
    primary = samples.get("ex_zlb", {}).get("long_run")
    implied = [
        {
            "month": m.month,
            "implied": implied_target(primary, m.core_pce_yoy, OKUN * (m.u_star - m.unemployment)),
        }
        for m in session.scalars(select(TaylorMonthly).order_by(TaylorMonthly.month))
    ]
    return {"run_at": rows[0].run_at, "samples": samples, "rolling": rolling, "implied": implied}
