"""2s10s yield-curve alerts (SPEC 8.4).

T10Y2Y is the 10-year Treasury yield minus the 2-year, in percent. We convert to basis
points and compare each day with the previous day that has a value.

  big_move     |daily change| > 10 bps (strictly: exactly 10.0 does not alert)
  inversion    spread goes from >= 0 to < 0
  uninversion  spread goes from < 0 to >= 0
"""

from __future__ import annotations

import datetime as dt
import logging
from dataclasses import dataclass

from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.alerts.notify import Notifier
from marketpulse.db import upsert
from marketpulse.models import CurveAlert, Observation, utcnow

log = logging.getLogger(__name__)

THRESHOLD_BPS = 10.0
MAX_EMAILS_PER_RUN = 3
BACKFILL_START = dt.date(2000, 1, 1)


@dataclass(frozen=True)
class Alert:
    date: dt.date
    spread_bps: float
    change_bps: float
    kinds: tuple[str, ...]

    @property
    def kind(self) -> str:
        return ",".join(self.kinds)


def to_bps(percent: float) -> float:
    # Round so float noise cannot push 10.0 to 10.000000000000002 and fire a false alert.
    return round(percent * 100.0, 6)


def classify(prev_bps: float, today_bps: float) -> tuple[float, tuple[str, ...]]:
    """Return (change in bps, flags) for one day versus the previous available day."""
    change = round(today_bps - prev_bps, 6)
    kinds: list[str] = []
    if abs(change) > THRESHOLD_BPS:
        kinds.append("big_move")
    if prev_bps >= 0 and today_bps < 0:
        kinds.append("inversion")
    if prev_bps < 0 and today_bps >= 0:
        kinds.append("uninversion")
    return change, tuple(kinds)


def detect_alerts(
    spread_percent: dict[dt.date, float | None], start: dt.date = BACKFILL_START
) -> list[Alert]:
    """Scan the whole series. Missing values (holidays) are skipped, not treated as zero."""
    days = sorted(d for d, v in spread_percent.items() if v is not None)
    alerts: list[Alert] = []
    for prev_day, day in zip(days, days[1:], strict=False):
        if day < start:
            continue
        prev_v, today_v = spread_percent[prev_day], spread_percent[day]
        assert prev_v is not None and today_v is not None
        today = to_bps(today_v)
        change, kinds = classify(to_bps(prev_v), today)
        if kinds:
            alerts.append(Alert(day, today, change, kinds))
    return alerts


def store_alerts(session: Session, alerts: list[Alert]) -> list[Alert]:
    """Save alerts; return the ones whose date was not stored before.

    On the very first run (empty table) the whole history is a backfill: those rows are
    marked as already notified with channel 'backfill', so nobody gets emailed about 2001.
    """
    existing = set(session.scalars(select(CurveAlert.date)))
    first_run = not existing
    new = [a for a in alerts if a.date not in existing]
    rows = [
        {"date": a.date, "spread_bps": a.spread_bps, "change_bps": a.change_bps, "kind": a.kind}
        for a in alerts
    ]
    # Only these three columns are overwritten, so notified_at survives reruns.
    upsert(session, CurveAlert.__table__, rows, key_columns=["date"])
    if first_run and new:
        for row in session.scalars(select(CurveAlert)):
            row.notified_at = utcnow()
            row.channel = "backfill"
    session.commit()
    return [] if first_run else new


def format_email(
    alert: CurveAlert, dgs2: float | None, dgs10: float | None, dashboard_url: str
) -> tuple[str, str]:
    kinds = alert.kind.split(",")
    day = alert.date.isoformat()
    if "big_move" in kinds:
        subject = f"Market Pulse: 2s10s moved {alert.change_bps:+.1f} bps on {day}"
    elif "inversion" in kinds:
        subject = f"Market Pulse: 2s10s inverted on {day}"
    else:
        subject = f"Market Pulse: 2s10s uninverted on {day}"

    def level(v: float | None) -> str:
        return f"{v:.2f}%" if v is not None else "n/a"

    body = (
        f"2s10s spread (10-year minus 2-year): {alert.spread_bps:+.1f} bps\n"
        f"Change from previous day: {alert.change_bps:+.1f} bps\n"
        f"Flags: {', '.join(kinds)}\n"
        f"2-year yield: {level(dgs2)}\n"
        f"10-year yield: {level(dgs10)}\n\n"
        f"Dashboard: {dashboard_url}/alerts\n"
    )
    return subject, body


def _value(session: Session, series_id: str, day: dt.date) -> float | None:
    return session.scalar(
        select(Observation.value).where(Observation.series_id == series_id, Observation.date == day)
    )


def notify_pending(
    session: Session, notifier: Notifier, dashboard_url: str, cap: int = MAX_EMAILS_PER_RUN
) -> list[dt.date]:
    """Email alerts that were never notified, newest first, at most `cap` per run."""
    pending = list(
        session.scalars(
            select(CurveAlert)
            .where(CurveAlert.notified_at.is_(None))
            .order_by(CurveAlert.date.desc())
        )
    )
    if len(pending) > cap:
        log.warning("%d alerts pending; sending only the newest %d", len(pending), cap)
    sent: list[dt.date] = []
    for alert in pending[:cap]:
        subject, body = format_email(
            alert,
            _value(session, "DGS2", alert.date),
            _value(session, "DGS10", alert.date),
            dashboard_url,
        )
        notifier.send(subject, body)
        if not notifier.dry_run:  # a dry run prints but leaves the alert pending
            alert.notified_at = utcnow()
            alert.channel = notifier.channel
        sent.append(alert.date)
    session.commit()
    return sent


def run_alerts(session: Session, notifier: Notifier, dashboard_url: str) -> dict[str, int]:
    rows = session.execute(
        select(Observation.date, Observation.value).where(Observation.series_id == "T10Y2Y")
    )
    alerts = detect_alerts({d: v for d, v in rows})
    new = store_alerts(session, alerts)
    sent = notify_pending(session, notifier, dashboard_url)
    return {"total_alerts": len(alerts), "new": len(new), "emailed": len(sent)}
