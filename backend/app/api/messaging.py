"""Campaigns, notifications, templates and opt-outs."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..models import AppUser, Campaign, MessageTemplate, NextStageSuggestion, Notification, OptOut
from ..normalize.contact import mask_email, mask_phone, normalize_email, normalize_phone
from ..notify.service import SKIP_REASONS, create_campaign, plan
from ..security import admin_required
from ..worker import enqueue
from .common import Page, iso, paginate
from .suggestions import suggestion_filter

router = APIRouter(tags=["messaging"])
CHANNELS = {"sms", "whatsapp", "email"}


class Selection(BaseModel):
    template_code: str
    channel: str
    language: str | None = None  # None = each beneficiary's preferred language
    suggestion_ids: list[int] | None = None
    filter: dict = Field(default_factory=dict)  # status, program, district, q
    name: str | None = None


def _select(db: Session, body: Selection) -> list[NextStageSuggestion]:
    if body.channel not in CHANNELS:
        raise HTTPException(422, f"channel must be one of {sorted(CHANNELS)}")
    if not db.scalars(select(MessageTemplate).where(MessageTemplate.code == body.template_code)).first():
        raise HTTPException(422, f"unknown template {body.template_code}")
    f = body.filter or {}
    stmt = suggestion_filter(select(NextStageSuggestion), f.get("status", "open") or None, f.get("program"),
                             f.get("district"), f.get("q"), db, ids=body.suggestion_ids, state=f.get("state"))
    return list(db.scalars(stmt.order_by(NextStageSuggestion.id)))


def _mask(to: str | None, channel: str) -> str | None:
    if not to:
        return None
    return mask_email(to) if channel == "email" else mask_phone(to)


@router.post("/api/campaigns/preview")
def preview(body: Selection, db: Session = Depends(get_db), _: AppUser = Depends(admin_required)):
    planned = plan(db, _select(db, body), body.template_code, body.channel, body.language)
    counts = {k: 0 for k in ["queued"] + SKIP_REASONS}
    for p in planned:
        counts[p["status"]] += 1
    samples = [{"beneficiary_id": p["beneficiary"].id, "name": p["beneficiary"].full_name,
                "recipient_type": p["recipient_type"], "recipient": _mask(p["recipient"], body.channel),
                "language": p["language"], "subject": p["subject"], "body": p["body"]}
               for p in planned if p["status"] == "queued"][:3]
    return {"total": len(planned), "will_send": counts["queued"], "skipped": {k: counts[k] for k in SKIP_REASONS},
            "samples": samples, "dry_run": get_settings().dry_run}


@router.post("/api/campaigns")
def send(body: Selection, db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    planned = plan(db, _select(db, body), body.template_code, body.channel, body.language)
    if not any(p["status"] == "queued" for p in planned):
        raise HTTPException(422, "nobody to send to after consent, contact, opt-out and duplicate checks")
    name = body.name or f"{body.template_code} via {body.channel}"
    c = create_campaign(db, user.id, name, planned, body.template_code, body.channel, body.language,
                        {**(body.filter or {}), "suggestion_ids": body.suggestion_ids})
    enqueue(db, "send_campaign", {"campaign_id": c.id})
    db.commit()
    return {"campaign_id": c.id, "stats": c.stats, "dry_run": get_settings().dry_run}


def _camp_out(c: Campaign) -> dict:
    return {"id": c.id, "name": c.name, "template_code": c.template_code, "channel": c.channel, "language": c.language,
            "status": c.status, "stats": c.stats, "created_at": iso(c.created_at), "filter": c.filter_json}


@router.get("/api/campaigns")
def list_campaigns(page: Page = Depends(), db: Session = Depends(get_db), _: AppUser = Depends(admin_required)):
    return paginate(db, select(Campaign).order_by(Campaign.id.desc()), page, _camp_out)


def _notif_out(n: Notification) -> dict:
    return {"id": n.id, "beneficiary_id": n.beneficiary_id, "beneficiary_name": n.beneficiary.full_name if n.beneficiary else None,
            "recipient_type": n.recipient_type, "recipient": _mask(n.recipient, n.channel), "channel": n.channel,
            "language": n.language, "status": n.status, "attempts": n.attempts, "error": n.error, "subject": n.subject,
            "body": n.rendered_body, "sent_at": iso(n.sent_at), "scheduled_at": iso(n.scheduled_at)}


@router.get("/api/campaigns/{cid}")
def get_campaign(cid: int, page: Page = Depends(), status: str | None = None, db: Session = Depends(get_db),
                 _: AppUser = Depends(admin_required)):
    c = db.get(Campaign, cid)
    if c is None:
        raise HTTPException(404)
    stmt = select(Notification).where(Notification.campaign_id == cid).order_by(Notification.id)
    if status:
        stmt = stmt.where(Notification.status == status)
    counts = dict(db.execute(select(Notification.status, func.count()).where(Notification.campaign_id == cid)
                             .group_by(Notification.status)).all())
    return {**_camp_out(c), "counts": counts, "notifications": paginate(db, stmt, page, _notif_out)}


class RetryIn(BaseModel):
    notification_ids: list[int] | None = None
    campaign_id: int | None = None


@router.post("/api/notifications/retry")
def retry(body: RetryIn, db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    stmt = select(Notification).where(Notification.status == "failed")
    if body.notification_ids:
        stmt = stmt.where(Notification.id.in_(body.notification_ids))
    elif body.campaign_id:
        stmt = stmt.where(Notification.campaign_id == body.campaign_id)
    else:
        raise HTTPException(422, "notification_ids or campaign_id required")
    ns = list(db.scalars(stmt))
    for n in ns:
        n.status = "queued"
    if ns:
        enqueue(db, "send_notifications", {"ids": [n.id for n in ns]})
    audit(db, user.id, "send", "notification", None, {"retry": [n.id for n in ns]})
    db.commit()
    return {"requeued": len(ns)}


@router.get("/api/notifications")
def list_notifications(page: Page = Depends(), status: str | None = None, db: Session = Depends(get_db),
                       _: AppUser = Depends(admin_required)):
    stmt = select(Notification).order_by(Notification.id.desc())
    if status:
        stmt = stmt.where(Notification.status == status)
    return paginate(db, stmt, page, _notif_out)


# ---------------------------------------------------------------- templates


def _tpl_out(t: MessageTemplate) -> dict:
    return {"id": t.id, "code": t.code, "channel": t.channel, "language": t.language, "subject": t.subject, "body": t.body,
            "variables": t.variables}


@router.get("/api/templates")
def list_templates(db: Session = Depends(get_db), _: AppUser = Depends(admin_required)):
    return [_tpl_out(t) for t in db.scalars(select(MessageTemplate).order_by(MessageTemplate.code, MessageTemplate.channel,
                                                                             MessageTemplate.language))]


class TemplateIn(BaseModel):
    subject: str | None = None
    body: str


@router.put("/api/templates/{tid}")
def update_template(tid: int, body: TemplateIn, db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    t = db.get(MessageTemplate, tid)
    if t is None:
        raise HTTPException(404)
    if not body.body.strip():
        raise HTTPException(422, "body required")
    t.body = body.body
    if body.subject is not None:
        t.subject = body.subject
    audit(db, user.id, "update_template", "message_template", t.id, None)
    db.commit()
    return _tpl_out(t)


# ---------------------------------------------------------------- opt-outs


class OptOutIn(BaseModel):
    contact: str
    reason: str = ""


def _norm_contact(raw: str) -> str:
    if "@" in raw:
        e = normalize_email(raw)
        e = e[0] if isinstance(e, tuple) else e
        if not e:
            raise HTTPException(422, "invalid email")
        return e
    p, _ = normalize_phone(raw)
    if not p:
        raise HTTPException(422, "invalid phone")
    return p


@router.get("/api/opt-outs")
def list_opt_outs(db: Session = Depends(get_db), _: AppUser = Depends(admin_required)):
    return [{"id": o.id, "contact": mask_email(o.contact) if "@" in o.contact else mask_phone(o.contact),
             "reason": o.reason, "created_at": iso(o.created_at)} for o in db.scalars(select(OptOut).order_by(OptOut.id.desc()))]


@router.post("/api/opt-outs")
def add_opt_out(body: OptOutIn, db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    c = _norm_contact(body.contact)
    if not db.scalars(select(OptOut).where(OptOut.contact == c)).first():
        db.add(OptOut(contact=c, reason=body.reason))
        audit(db, user.id, "opt_out", "opt_out", None, {"reason": body.reason})
        db.commit()
    return {"ok": True}


@router.delete("/api/opt-outs/{oid}")
def remove_opt_out(oid: int, db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    o = db.get(OptOut, oid)
    if o is None:
        raise HTTPException(404)
    db.delete(o)
    audit(db, user.id, "opt_out_removed", "opt_out", oid, None)
    db.commit()
    return {"ok": True}
