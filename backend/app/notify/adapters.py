"""Channel adapters: `send(to, body, subject) -> provider_id`. Real providers activate only via env vars."""
from __future__ import annotations

import logging
import smtplib
import uuid
from email.message import EmailMessage

from ..config import get_settings

log = logging.getLogger("notify")


class ConsoleAdapter:
    """Default: logs the message (the notification row is the record of it)."""

    name = "console"

    def send(self, to: str, body: str, subject: str | None = None) -> str:
        log.info("[console] to=%s subject=%s body=%s", to, subject or "", body[:160])
        return f"console-{uuid.uuid4().hex[:12]}"


class SmtpEmailAdapter:
    name = "smtp"

    def send(self, to: str, body: str, subject: str | None = None) -> str:
        s = get_settings()
        msg = EmailMessage()
        msg["From"], msg["To"], msg["Subject"] = s.smtp_from, to, subject or "Nirmaan"
        msg.set_content(body)
        with smtplib.SMTP(s.smtp_host, s.smtp_port, timeout=20) as smtp:
            smtp.starttls()
            if s.smtp_user:
                smtp.login(s.smtp_user, s.smtp_password)
            smtp.send_message(msg)
        return f"smtp-{uuid.uuid4().hex[:12]}"


class ProviderStub:
    """Placeholder for an SMS / WhatsApp gateway. Wire the provider's HTTP API here."""

    def __init__(self, channel: str, provider: str):
        self.name, self.channel, self.provider = f"{channel}:{provider}", channel, provider

    def send(self, to: str, body: str, subject: str | None = None) -> str:
        raise NotImplementedError(f"{self.channel} provider '{self.provider}' is not implemented in this build")


def get_adapter(channel: str):
    s = get_settings()
    if channel == "email" and s.smtp_host:
        return SmtpEmailAdapter()
    if channel == "sms" and s.sms_provider:
        return ProviderStub("sms", s.sms_provider)
    if channel == "whatsapp" and s.whatsapp_provider:
        return ProviderStub("whatsapp", s.whatsapp_provider)
    return ConsoleAdapter()
