from __future__ import annotations

from datetime import date, datetime
from typing import Any

from fastapi import Query
from sqlalchemy import func, select
from sqlalchemy.orm import Session


class Page:
    def __init__(self, page: int = Query(1, ge=1), page_size: int = Query(25, ge=1, le=200)):
        self.page = page
        self.page_size = page_size

    @property
    def offset(self) -> int:
        return (self.page - 1) * self.page_size


def paginate(db: Session, stmt, page: Page, mapper=lambda x: x) -> dict:
    total = db.scalar(select(func.count()).select_from(stmt.order_by(None).subquery()))
    rows = db.scalars(stmt.offset(page.offset).limit(page.page_size)).all()
    return {"items": [mapper(r) for r in rows], "total": total, "page": page.page, "page_size": page.page_size}


def iso(v: Any):
    if isinstance(v, (date, datetime)):
        return v.isoformat()
    return v
