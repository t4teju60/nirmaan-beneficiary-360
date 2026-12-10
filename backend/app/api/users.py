"""Admin user and role management endpoints."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..logs import log_app
from ..models import AppUser
from ..security import ROLES, admin_required, hash_password, normalize_role, role_label
from .common import iso

router = APIRouter(prefix="/api/users", tags=["users"])


class UserCreateIn(BaseModel):
    name: str
    email: str
    password: str
    role: str = "field_operator"


class UserPatchIn(BaseModel):
    name: str | None = None
    role: str | None = None
    password: str | None = None


def _out(u: AppUser) -> dict:
    r = normalize_role(u.role)
    return {
        "id": u.id,
        "name": u.name or u.email.split("@")[0],
        "email": u.email,
        "role": r,
        "role_label": role_label(r),
        "created_at": iso(u.created_at),
    }


@router.get("")
def list_users(db: Session = Depends(get_db), _: AppUser = Depends(admin_required)):
    return {"items": [_out(u) for u in db.scalars(select(AppUser).order_by(AppUser.id))]}


@router.post("", status_code=201)
def create_user(body: UserCreateIn, db: Session = Depends(get_db), admin: AppUser = Depends(admin_required)):
    email = body.email.strip().lower()
    if not email or "@" not in email:
        raise HTTPException(422, "Valid email required")
    if len(body.password) < 4:
        raise HTTPException(422, "Password must be at least 4 characters")
    role = normalize_role(body.role)
    if role not in ROLES:
        raise HTTPException(422, f"Role must be one of {sorted(ROLES)}")
    if db.query(AppUser).filter(AppUser.email == email).one_or_none():
        raise HTTPException(409, "User with this email already exists")
    u = AppUser(name=body.name.strip(), email=email, password_hash=hash_password(body.password), role=role)
    db.add(u)
    db.flush()
    audit(db, admin.id, "create_user", "app_user", u.id, {"email": email, "role": role})
    log_app(db, admin, "create", "users", u.id, None, {"name": u.name, "email": email, "role": role})
    db.commit()
    return _out(u)


@router.patch("/{user_id}")
def update_user(user_id: int, body: UserPatchIn, db: Session = Depends(get_db), admin: AppUser = Depends(admin_required)):
    u = db.get(AppUser, user_id)
    if u is None:
        raise HTTPException(404, "User not found")
    old = _out(u)
    if body.name is not None:
        u.name = body.name.strip()
    if body.role is not None:
        role = normalize_role(body.role)
        if role not in ROLES:
            raise HTTPException(422, f"Role must be one of {sorted(ROLES)}")
        u.role = role
    if body.password:
        u.password_hash = hash_password(body.password)
    new = _out(u)
    audit(db, admin.id, "update_user", "app_user", u.id, {"role": u.role})
    log_app(db, admin, "update", "users", u.id, old, new)
    db.commit()
    return new


@router.delete("/{user_id}")
def delete_user(user_id: int, db: Session = Depends(get_db), admin: AppUser = Depends(admin_required)):
    if user_id == admin.id:
        raise HTTPException(409, "Cannot delete your own account")
    u = db.get(AppUser, user_id)
    if u is None:
        raise HTTPException(404, "User not found")
    old = _out(u)
    db.delete(u)
    audit(db, admin.id, "delete_user", "app_user", user_id, {"email": old["email"]})
    log_app(db, admin, "delete", "users", user_id, old, None)
    db.commit()
    return {"ok": True}

