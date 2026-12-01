"""Ways to deliver an alert: print it (console), Gmail SMTP, or the Resend email API.

ALERT_CHANNEL in .env picks one. --dry-run always prints instead of sending.
"""

from __future__ import annotations

import smtplib
from email.message import EmailMessage
from typing import Protocol

import httpx

from marketpulse.config import Settings


class NotifyError(RuntimeError):
    pass


class Notifier(Protocol):
    channel: str
    dry_run: bool

    def send(self, subject: str, body: str) -> None: ...


class ConsoleNotifier:
    def __init__(self, dry_run: bool = False) -> None:
        self.channel = "console"
        self.dry_run = dry_run
        self.sent: list[tuple[str, str]] = []

    def send(self, subject: str, body: str) -> None:
        self.sent.append((subject, body))
        prefix = "[dry run] " if self.dry_run else ""
        print(f"{prefix}{subject}\n{body}")


class SmtpNotifier:
    """Sends through an SMTP server, e.g. Gmail with an app password (not your login)."""

    def __init__(
        self, host: str, port: int, user: str, password: str, sender: str, to: str
    ) -> None:
        self.channel = "smtp"
        self.dry_run = False
        self._host, self._port, self._user, self._password = host, port, user, password
        self._sender, self._to = sender, to

    def send(self, subject: str, body: str) -> None:
        msg = EmailMessage()
        msg["Subject"], msg["From"], msg["To"] = subject, self._sender, self._to
        msg.set_content(body)
        try:
            with smtplib.SMTP(self._host, self._port, timeout=30) as smtp:
                smtp.starttls()  # encrypt the connection before sending the password
                smtp.login(self._user, self._password)
                smtp.send_message(msg)
        except (smtplib.SMTPException, OSError) as exc:
            # Never include the password; the exception text from smtplib does not.
            raise NotifyError(f"SMTP send failed: {type(exc).__name__}") from None


class ResendNotifier:
    """Sends through https://resend.com's HTTP API (free tier)."""

    URL = "https://api.resend.com/emails"

    def __init__(
        self, api_key: str, sender: str, to: str, http: httpx.Client | None = None
    ) -> None:
        self.channel = "resend"
        self.dry_run = False
        self._key, self._sender, self._to = api_key, sender, to
        self._http = http or httpx.Client(timeout=30.0)

    def send(self, subject: str, body: str) -> None:
        resp = self._http.post(
            self.URL,
            headers={"Authorization": f"Bearer {self._key}"},
            json={"from": self._sender, "to": [self._to], "subject": subject, "text": body},
        )
        if resp.status_code >= 300:
            raise NotifyError(f"Resend returned HTTP {resp.status_code}")


def make_notifier(settings: Settings, dry_run: bool = False) -> Notifier:
    channel = settings.alert_channel.lower()
    if dry_run or channel == "console":
        return ConsoleNotifier(dry_run=dry_run)
    to = settings.alert_email_to
    if not to:
        raise NotifyError("ALERT_EMAIL_TO is not set in .env (gate H4).")
    if channel == "smtp":
        if not (settings.smtp_user and settings.smtp_password):
            raise NotifyError("SMTP_USER and SMTP_PASSWORD must be set in .env.")
        return SmtpNotifier(
            settings.smtp_host,
            settings.smtp_port,
            settings.smtp_user,
            settings.smtp_password.get_secret_value(),
            settings.alert_email_from or settings.smtp_user,
            to,
        )
    if channel == "resend":
        if not settings.resend_api_key:
            raise NotifyError("RESEND_API_KEY must be set in .env.")
        return ResendNotifier(
            settings.resend_api_key.get_secret_value(),
            settings.alert_email_from or "Market Pulse <onboarding@resend.dev>",
            to,
        )
    raise NotifyError(f"Unknown ALERT_CHANNEL {channel!r}; use console, smtp or resend.")
