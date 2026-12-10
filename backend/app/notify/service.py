"""Notifications: recipient resolution, template rendering, campaign planning and sending (plan section 10)."""
from __future__ import annotations

import logging
import re
import time
from datetime import timedelta

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import as_of, get_settings
from ..models import (Beneficiary, Campaign, Event, MessageTemplate, NextStageSuggestion, Notification, OptOut, Program,
                      utcnow)
from ..normalize.dates import age_on
from ..worker import handler
from .adapters import get_adapter

log = logging.getLogger("notify")
SKIP_REASONS = ["skipped_no_consent", "skipped_no_contact", "skipped_opted_out", "skipped_duplicate"]
MAX_ATTEMPTS = 3


def resolve_recipient(b: Beneficiary, channel: str) -> tuple[str | None, str]:
    """Minors, and people without their own contact, are reached through the guardian."""
    minor = b.dob is not None and age_on(b.dob, as_of()) < 18
    if channel == "email":
        if b.primary_email and not minor:
            return b.primary_email, "self"
        return (b.guardian_email, "guardian") if b.guardian_email else (None, "none")
    if b.primary_phone and not minor:
        return b.primary_phone, "self"
    if b.guardian_phone:
        return b.guardian_phone, "guardian"
    if b.primary_phone:  # a minor with only their own number on file
        return b.primary_phone, "self"
    return None, "none"


def find_template(db: Session, code: str, channel: str, language: str) -> MessageTemplate | None:
    for lang in (language, "en"):
        t = db.scalars(select(MessageTemplate).where(MessageTemplate.code == code, MessageTemplate.channel == channel,
                                                     MessageTemplate.language == lang)).first()
        if t:
            return t
    return None


def render(text: str, variables: dict) -> str:
    return re.sub(r"\{\{\s*(\w+)\s*\}\}", lambda m: str(variables.get(m.group(1), "")), text or "")


def variables_for(b: Beneficiary, program: Program | None) -> dict:
    s = get_settings()
    return {"name": b.full_name, "program_name": program.name if program else "", "guardian_name": b.guardian_name or "",
            "apply_link": s.apply_link, "contact_phone": s.contact_phone}


def _opted_out(db: Session) -> set[str]:
    return {o.contact for o in db.scalars(select(OptOut))}


def _recent(db: Session, template_code: str) -> set[int]:
    since = utcnow() - timedelta(days=get_settings().dedupe_window_days)
    q = select(Notification.beneficiary_id).where(
        Notification.template_code == template_code,
        Notification.status.in_(["queued", "sent", "dry_run"]),
        Notification.scheduled_at >= since)
    return set(db.scalars(q))


def plan(db: Session, suggestions: list[NextStageSuggestion], template_code: str, channel: str,
         language: str | None) -> list[dict]:
    """One planned message per beneficiary: status queued or a skip reason, plus the rendered text."""
    opted, recent = _opted_out(db), _recent(db, template_code)
    progs = {p.id: p for p in db.scalars(select(Program))}
    out, seen = [], set()
    for s in suggestions:
        if s.beneficiary_id in seen:
            continue
        seen.add(s.beneficiary_id)
        b = db.get(Beneficiary, s.beneficiary_id)
        lang = language or b.preferred_language or "en"
        to, rtype = resolve_recipient(b, channel)
        t = find_template(db, template_code, channel, lang)
        status = "queued"
        if not b.consent_contact:
            status = "skipped_no_consent"
        elif to is None:
            status = "skipped_no_contact"
        elif to in opted:
            status = "skipped_opted_out"
        elif b.id in recent:
            status = "skipped_duplicate"
        v = variables_for(b, progs.get(s.to_program_id))
        out.append({"beneficiary": b, "suggestion": s, "recipient": to, "recipient_type": rtype, "status": status,
                    "language": t.language if t else lang, "template": t,
                    "subject": render(t.subject, v) if t else "", "body": render(t.body, v) if t else ""})
    return out


def create_campaign(db: Session, user_id: int | None, name: str, planned: list[dict], template_code: str, channel: str,
                    language: str | None, filt: dict) -> Campaign:
    c = Campaign(name=name, template_code=template_code, channel=channel, language=language, filter_json=filt,
                 status="queued", created_by=user_id)
    db.add(c)
    db.flush()
    for p in planned:
        db.add(Notification(beneficiary_id=p["beneficiary"].id, suggestion_id=p["suggestion"].id, campaign_id=c.id,
                            recipient_type=p["recipient_type"], recipient=p["recipient"], channel=channel,
                            language=p["language"], template_id=p["template"].id if p["template"] else None,
                            template_code=template_code, subject=p["subject"], rendered_body=p["body"], status=p["status"]))
    db.flush()
    c.stats = campaign_stats(db, c.id)
    audit(db, user_id, "send", "campaign", c.id, {"template": template_code, "channel": channel, "stats": c.stats,
                                                  "dry_run": get_settings().dry_run})
    return c


def campaign_stats(db: Session, campaign_id: int) -> dict:
    from sqlalchemy import func

    rows = db.execute(select(Notification.status, func.count()).where(Notification.campaign_id == campaign_id)
                      .group_by(Notification.status)).all()
    return {k: v for k, v in rows}


def send_one(db: Session, n: Notification) -> None:
    s = get_settings()
    n.attempts += 1
    try:
        if s.dry_run:
            n.provider_message_id = f"dry-run-{n.id}"
            n.status = "dry_run"
        else:
            n.provider_message_id = get_adapter(n.channel).send(n.recipient, n.rendered_body, n.subject)
            n.status = "sent"
        n.sent_at, n.error = utcnow(), None
        b = db.get(Beneficiary, n.beneficiary_id)
        db.add(Event(beneficiary_id=n.beneficiary_id, type="contacted",
                     description=f"{n.channel.upper()} '{n.template_code}' to {n.recipient_type}"
                                 + (" (dry run)" if s.dry_run else ""),
                     event_date=as_of(), meta={"notification_id": n.id}))
        if n.suggestion_id:
            sg = db.get(NextStageSuggestion, n.suggestion_id)
            if sg and sg.status == "open":
                sg.status, sg.updated_at = "contacted", utcnow()
        del b
    except Exception as e:  # noqa: BLE001 - provider errors are recorded and retryable
        n.status, n.error = "failed", str(e)[:500]
        log.warning("send failed for notification %s: %s", n.id, e)


def send_queued(db: Session, ids: list[int] | None = None, campaign_id: int | None = None) -> dict:
    rate = get_settings().send_rate_per_second
    stmt = select(Notification).where(Notification.status == "queued").order_by(Notification.id)
    if ids:
        stmt = stmt.where(Notification.id.in_(ids))
    if campaign_id:
        stmt = stmt.where(Notification.campaign_id == campaign_id)
    done = 0
    for n in db.scalars(stmt).all():
        send_one(db, n)
        done += 1
        if done % 50 == 0:
            db.commit()
        if rate > 0:
            time.sleep(1.0 / rate)
    db.commit()
    return {"processed": done}


@handler("send_campaign")
def _send_campaign(db: Session, payload: dict) -> None:
    c = db.get(Campaign, payload["campaign_id"])
    c.status = "sending"
    db.commit()
    send_queued(db, campaign_id=c.id)
    c.stats = campaign_stats(db, c.id)
    c.status = "done"
    db.commit()


@handler("send_notifications")
def _send_some(db: Session, payload: dict) -> None:
    send_queued(db, ids=payload.get("ids"))
    for cid in set(db.scalars(select(Notification.campaign_id).where(Notification.id.in_(payload.get("ids") or [])))):
        if cid:
            c = db.get(Campaign, cid)
            c.stats = campaign_stats(db, cid)
    db.commit()
