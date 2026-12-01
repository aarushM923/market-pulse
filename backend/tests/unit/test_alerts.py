"""2s10s alerts: threshold edges, inversions, backfill, 3-email cap and senders."""

import datetime as dt
import smtplib

import httpx
import pytest
import respx
from sqlalchemy import select
from sqlalchemy.orm import Session

from marketpulse.alerts import curve
from marketpulse.alerts.notify import (
    ConsoleNotifier,
    NotifyError,
    ResendNotifier,
    SmtpNotifier,
    make_notifier,
)
from marketpulse.config import Settings
from marketpulse.models import CurveAlert

D = dt.date


@pytest.mark.parametrize(
    ("prev", "today", "expected"),
    [
        (50.0, 59.9, ()),  # +9.9 bps: no alert
        (50.0, 60.0, ()),  # +10.0 exactly: no alert (strictly greater)
        (50.0, 60.1, ("big_move",)),  # +10.1: alert
        (50.0, 40.1, ()),  # -9.9: no alert
        (50.0, 40.0, ()),  # -10.0: no alert
        (50.0, 39.9, ("big_move",)),  # -10.1: alert on a negative move too
    ],
)
def test_threshold_edges(prev: float, today: float, expected: tuple[str, ...]) -> None:
    assert curve.classify(prev, today)[1] == expected


def test_float_noise_cannot_trigger_alert() -> None:
    # In floating point, (0.55 - 0.45) * 100 = 10.000000000000009, which would wrongly alert.
    alerts = curve.detect_alerts({D(2024, 1, 2): 0.45, D(2024, 1, 3): 0.55})
    assert alerts == []


def test_inversion_uninversion_and_combined_flags() -> None:
    spread = {
        D(2022, 7, 1): 0.06,
        D(2022, 7, 4): None,  # holiday: skipped, not zero
        D(2022, 7, 5): -0.05,  # inversion (-11 bps also a big move)
        D(2022, 7, 6): -0.02,
        D(2022, 7, 7): 0.00,  # back to >= 0: uninversion
    }
    alerts = curve.detect_alerts(spread, start=D(2022, 1, 1))
    assert [(a.date, a.kind, a.change_bps) for a in alerts] == [
        (D(2022, 7, 5), "big_move,inversion", -11.0),
        (D(2022, 7, 7), "uninversion", 2.0),
    ]


def test_detect_respects_backfill_start() -> None:
    alerts = curve.detect_alerts(
        {D(1999, 12, 30): 0.0, D(1999, 12, 31): 0.5, D(2000, 1, 3): 0.0}, start=D(2000, 1, 1)
    )
    assert [a.date for a in alerts] == [D(2000, 1, 3)]


def make_alert(day: dt.date, change: float = 12.4) -> curve.Alert:
    return curve.Alert(day, 50.0, change, ("big_move",))


def test_first_run_backfill_is_not_emailed(session: Session) -> None:
    history = [make_alert(D(2001, 1, 3)), make_alert(D(2008, 10, 8))]
    assert curve.store_alerts(session, history) == []
    rows = session.scalars(select(CurveAlert)).all()
    assert all(r.notified_at is not None and r.channel == "backfill" for r in rows)
    notifier = ConsoleNotifier()
    assert curve.notify_pending(session, notifier, "http://x") == []


def test_new_alerts_are_emailed_at_most_three_per_run(session: Session) -> None:
    curve.store_alerts(session, [make_alert(D(2001, 1, 3))])  # backfill
    new_days = [D(2026, 11, d) for d in (2, 3, 4, 5, 6)]
    new = curve.store_alerts(
        session, [make_alert(D(2001, 1, 3))] + [make_alert(d) for d in new_days]
    )
    assert [a.date for a in new] == new_days

    notifier = ConsoleNotifier()
    sent = curve.notify_pending(session, notifier, "http://x")
    assert sent == [D(2026, 11, 6), D(2026, 11, 5), D(2026, 11, 4)]  # newest first, cap 3
    assert len(notifier.sent) == 3
    # Next run sends the remaining two and nothing twice.
    assert curve.notify_pending(session, ConsoleNotifier(), "http://x") == [
        D(2026, 11, 3),
        D(2026, 11, 2),
    ]
    assert curve.notify_pending(session, ConsoleNotifier(), "http://x") == []


def test_rerun_keeps_notified_at(session: Session) -> None:
    curve.store_alerts(session, [make_alert(D(2001, 1, 3))])
    first = session.get(CurveAlert, D(2001, 1, 3))
    stamp = first.notified_at  # type: ignore[union-attr]
    curve.store_alerts(session, [make_alert(D(2001, 1, 3), change=13.0)])
    again = session.get(CurveAlert, D(2001, 1, 3))
    assert again.notified_at == stamp and again.change_bps == 13.0  # type: ignore[union-attr]


def test_dry_run_prints_but_leaves_alert_pending(session: Session) -> None:
    curve.store_alerts(session, [make_alert(D(2001, 1, 3))])
    curve.store_alerts(session, [make_alert(D(2026, 12, 3))])
    dry = ConsoleNotifier(dry_run=True)
    assert curve.notify_pending(session, dry, "http://x") == [D(2026, 12, 3)]
    assert session.get(CurveAlert, D(2026, 12, 3)).notified_at is None  # type: ignore[union-attr]


def test_email_subject_and_body() -> None:
    row = CurveAlert(date=D(2026, 12, 3), spread_bps=35.0, change_bps=12.4, kind="big_move")
    subject, body = curve.format_email(row, 4.10, 4.45, "http://localhost:3000")
    assert subject == "Market Pulse: 2s10s moved +12.4 bps on 2026-12-03"
    assert "+35.0 bps" in body and "4.10%" in body and "4.45%" in body
    assert "http://localhost:3000/alerts" in body
    inv = CurveAlert(date=D(2022, 7, 5), spread_bps=-5.0, change_bps=-3.0, kind="inversion")
    assert (
        curve.format_email(inv, None, None, "u")[0] == "Market Pulse: 2s10s inverted on 2022-07-05"
    )


@respx.mock
def test_resend_notifier_posts_and_raises_on_error() -> None:
    route = respx.post(ResendNotifier.URL).mock(return_value=httpx.Response(200, json={"id": "1"}))
    ResendNotifier("re_key", "from@x.dev", "to@x.dev").send("Subject", "Body")
    sent = route.calls[0].request
    assert sent.headers["Authorization"] == "Bearer re_key"
    assert b'"subject":"Subject"' in sent.content
    route.mock(return_value=httpx.Response(403))
    with pytest.raises(NotifyError, match="403"):
        ResendNotifier("re_key", "f", "t").send("s", "b")


def test_smtp_notifier_uses_starttls_and_login(monkeypatch: pytest.MonkeyPatch) -> None:
    calls: list[str] = []

    class FakeSMTP:
        def __init__(self, host: str, port: int, timeout: int) -> None:
            calls.append(f"connect {host}:{port}")

        def __enter__(self) -> "FakeSMTP":
            return self

        def __exit__(self, *a: object) -> None:
            pass

        def starttls(self) -> None:
            calls.append("starttls")

        def login(self, user: str, pw: str) -> None:
            calls.append(f"login {user}")

        def send_message(self, msg: object) -> None:
            calls.append("send")

    monkeypatch.setattr(smtplib, "SMTP", FakeSMTP)
    SmtpNotifier("smtp.gmail.com", 587, "me", "app-pw", "me", "me").send("s", "b")
    assert calls == ["connect smtp.gmail.com:587", "starttls", "login me", "send"]


def test_make_notifier_choices() -> None:
    assert make_notifier(Settings(alert_channel="console")).channel == "console"
    assert make_notifier(Settings(alert_channel="smtp"), dry_run=True).dry_run
    with pytest.raises(NotifyError, match="ALERT_EMAIL_TO"):
        make_notifier(Settings(alert_channel="smtp", alert_email_to=None))
    with pytest.raises(NotifyError, match="SMTP_USER"):
        make_notifier(Settings(alert_channel="smtp", alert_email_to="a@b.c", smtp_user=None))
    assert (
        make_notifier(
            Settings(alert_channel="resend", alert_email_to="a@b.c", resend_api_key="k")
        ).channel
        == "resend"
    )
    with pytest.raises(NotifyError, match="Unknown"):
        make_notifier(Settings(alert_channel="pigeon", alert_email_to="a@b.c"))
