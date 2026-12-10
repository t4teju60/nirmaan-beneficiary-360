from __future__ import annotations

import time
from collections import defaultdict, deque

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..models import AppUser, Project
from ..security import (
    accessible_project_ids,
    create_token,
    current_user,
    dashboard_path_for,
    normalize_role,
    role_label,
    verify_password,
)

router = APIRouter(prefix="/api/auth", tags=["auth"])


class LoginIn(BaseModel):
    email: str
    password: str


class UserOut(BaseModel):
    id: int
    name: str
    email: str
    role: str
    role_label: str
    dashboard_path: str
    assigned_projects: list[dict] = []


class LoginOut(BaseModel):
    access_token: str
    token_type: str = "bearer"
    user: UserOut


_FAILS: dict[str, deque] = defaultdict(deque)
MAX_FAILS, WINDOW_S = 10, 300


def _throttled(email: str) -> bool:
    q, now = _FAILS[email], time.monotonic()
    while q and now - q[0] > WINDOW_S:
        q.popleft()
    return len(q) >= MAX_FAILS


def _user_out(db: Session, user: AppUser) -> UserOut:
    pids = accessible_project_ids(db, user)
    stmt = select(Project).order_by(Project.id)
    if pids is not None:
        stmt = stmt.where(Project.id.in_(pids)) if pids else stmt.where(Project.id == -1)
    projects = [{"id": p.id, "name": p.name, "centre": p.centre, "cohort": p.cohort} for p in db.scalars(stmt)]
    norm = normalize_role(user.role)
    return UserOut(
        id=user.id,
        name=user.name or user.email.split("@")[0],
        email=user.email,
        role=norm,
        role_label=role_label(norm),
        dashboard_path=dashboard_path_for(norm),
        assigned_projects=projects,
    )


@router.post("/login", response_model=LoginOut)
def login(body: LoginIn, db: Session = Depends(get_db)):
    email = body.email.strip().lower()
    if _throttled(email):
        raise HTTPException(429, "Too many failed attempts; try again in a few minutes")
    user = db.query(AppUser).filter(AppUser.email == email).one_or_none()
    if user is None or not verify_password(body.password, user.password_hash):
        _FAILS[email].append(time.monotonic())
        raise HTTPException(401, "Invalid email or password")
    _FAILS.pop(email, None)
    audit(db, user.id, "login", "app_user", user.id)
    db.commit()
    return LoginOut(access_token=create_token(user), user=_user_out(db, user))


@router.get("/me", response_model=UserOut)
def me(user: AppUser = Depends(current_user), db: Session = Depends(get_db)):
    return _user_out(db, user)
