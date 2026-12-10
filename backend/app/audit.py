from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from .models import AuditLog


def audit(
    db: Session,
    user_id: int | None,
    action: str,
    entity_type: str,
    entity_id: Any = None,
    detail: dict | None = None,
) -> None:
    """Append an audit entry. Caller commits. Never put raw Aadhaar / full phone here."""
    db.add(
        AuditLog(
            user_id=user_id,
            action=action,
            entity_type=entity_type,
            entity_id=None if entity_id is None else str(entity_id),
            detail=detail or {},
        )
    )
