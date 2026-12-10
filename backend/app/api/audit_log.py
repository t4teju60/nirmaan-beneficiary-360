"""Audit log viewer."""
from __future__ import annotations

from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import AppLog, AppUser, AuditLog
from ..security import admin_required
from .common import Page, iso, paginate

router = APIRouter(tags=["audit"])


@router.get("/api/audit-log")
def audit_log(page: Page = Depends(), action: str | None = None, entity_type: str | None = None,
              entity_id: str | None = None, user_id: int | None = None, date_from: date | None = None,
              date_to: date | None = None, db: Session = Depends(get_db), _: AppUser = Depends(admin_required)):
    users = {u.id: u.email for u in db.scalars(select(AppUser))}
    stmt = select(AuditLog).order_by(AuditLog.id.desc())
    if action:
        stmt = stmt.where(AuditLog.action == action)
    if entity_type:
        stmt = stmt.where(AuditLog.entity_type == entity_type)
    if entity_id:
        stmt = stmt.where(AuditLog.entity_id == entity_id)
    if user_id:
        stmt = stmt.where(AuditLog.user_id == user_id)
    if date_from:
        stmt = stmt.where(AuditLog.ts >= datetime.combine(date_from, datetime.min.time()))
    if date_to:
        stmt = stmt.where(AuditLog.ts < datetime.combine(date_to + timedelta(days=1), datetime.min.time()))
    out = paginate(db, stmt, page, lambda a: {"id": a.id, "ts": iso(a.ts), "user": users.get(a.user_id, "system"),
                                              "action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id,
                                              "detail": a.detail})
    out["actions"] = [r for (r,) in db.execute(select(AuditLog.action).group_by(AuditLog.action).order_by(AuditLog.action))]
    out["entity_types"] = [r for (r,) in db.execute(select(AuditLog.entity_type).group_by(AuditLog.entity_type).order_by(AuditLog.entity_type))]
    out["total_all"] = db.scalar(select(func.count()).select_from(AuditLog))
    return out


@router.get("/api/app-logs")
def app_logs(
    page: Page = Depends(),
    action: str | None = None,
    table_name: str | None = None,
    db: Session = Depends(get_db),
    _: AppUser = Depends(admin_required),
):
    stmt = select(AppLog).order_by(AppLog.id.desc())
    if action:
        stmt = stmt.where(AppLog.action == action)
    if table_name:
        stmt = stmt.where(AppLog.table_name == table_name)
    return paginate(
        db,
        stmt,
        page,
        lambda l: {
            "id": l.id,
            "actor": l.actor,
            "action": l.action,
            "table_name": l.table_name,
            "record_id": l.record_id,
            "old_value": l.old_value,
            "new_value": l.new_value,
            "created_at": iso(l.created_at),
        },
    )
