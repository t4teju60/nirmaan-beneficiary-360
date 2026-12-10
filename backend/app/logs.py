from __future__ import annotations

from typing import Any

from sqlalchemy.orm import Session

from .models import AppLog, AppUser


def log_app(
    db: Session,
    actor: AppUser | str | int | None,
    action: str,
    table_name: str,
    record_id: Any = None,
    old_value: dict | None = None,
    new_value: dict | None = None,
) -> None:
    """Write a structured change entry to `app_logs`. Caller commits."""
    if isinstance(actor, AppUser):
        actor_str = actor.email
    elif actor is None:
        actor_str = "system"
    else:
        actor_str = str(actor)
    db.add(
        AppLog(
            actor=actor_str,
            action=action,
            table_name=table_name,
            record_id=None if record_id is None else str(record_id),
            old_value=old_value,
            new_value=new_value,
        )
    )

