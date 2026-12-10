"""Password hashing, JWT sessions, RBAC dependencies, and project-scoped access helpers."""
from __future__ import annotations

import hashlib
import hmac
from datetime import datetime, timedelta, timezone

import bcrypt
import jwt
from fastapi import Depends, Header, HTTPException, status
from fastapi.security import HTTPAuthorizationCredentials, HTTPBearer
from sqlalchemy import select
from sqlalchemy.orm import Session

from .config import get_settings
from .db import get_db
from .models import AppUser, Beneficiary, Enrollment, Portal, Project, ProjectAssignment

_bearer = HTTPBearer(auto_error=False)

ROLES = {"admin", "project_manager", "field_operator"}

ROLE_ALIASES = {
    "admin": "admin",
    "project_manager": "project_manager",
    "project manager": "project_manager",
    "pm": "project_manager",
    "field_operator": "field_operator",
    "field operator": "field_operator",
    "field": "field_operator",
}

ROLE_LABELS = {
    "admin": "Admin",
    "project_manager": "Project Manager",
    "field_operator": "Field Operator",
}

DASHBOARD_PATHS = {
    "admin": "/dashboard/admin",
    "project_manager": "/dashboard/pm",
    "field_operator": "/dashboard/field",
}


def normalize_role(role: str | None) -> str:
    if not role:
        return ""
    key = role.strip().lower().replace("-", "_")
    return ROLE_ALIASES.get(key, ROLE_ALIASES.get(key.replace("_", " "), key))


def role_label(role: str | None) -> str:
    norm = normalize_role(role)
    return ROLE_LABELS.get(norm, role or "")


def dashboard_path_for(role: str | None) -> str:
    return DASHBOARD_PATHS.get(normalize_role(role), "/dashboard/field")


def hash_password(pw: str) -> str:
    return bcrypt.hashpw(pw.encode(), bcrypt.gensalt()).decode()


def verify_password(pw: str, hashed: str) -> bool:
    try:
        return bcrypt.checkpw(pw.encode(), hashed.encode())
    except ValueError:
        return False


def hash_api_key(key: str) -> str:
    s = get_settings()
    return hmac.new(s.secret_key.encode(), key.encode(), hashlib.sha256).hexdigest()


def create_token(user: AppUser) -> str:
    s = get_settings()
    norm_role = normalize_role(user.role)
    payload = {
        "sub": str(user.id),
        "email": user.email,
        "role": norm_role,
        "exp": datetime.now(timezone.utc) + timedelta(minutes=s.jwt_expiry_minutes),
    }
    return jwt.encode(payload, s.secret_key, algorithm="HS256")


def current_user(
    creds: HTTPAuthorizationCredentials | None = Depends(_bearer), db: Session = Depends(get_db)
) -> AppUser:
    if creds is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Not authenticated")
    try:
        payload = jwt.decode(creds.credentials, get_settings().secret_key, algorithms=["HS256"])
    except jwt.PyJWTError as e:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from e
    user = db.get(AppUser, int(payload["sub"]))
    if user is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Unknown user")
    return user


def require_role(*roles: str):
    allowed = {normalize_role(r) for r in roles}

    def dep(user: AppUser = Depends(current_user)) -> AppUser:
        if normalize_role(user.role) not in allowed:
            raise HTTPException(status.HTTP_403_FORBIDDEN, "Insufficient role")
        return user

    return dep


admin_required = require_role("admin")
pm_or_admin_required = require_role("admin", "project_manager")
field_or_admin_required = require_role("admin", "field_operator")


def accessible_project_ids(db: Session, user: AppUser) -> set[int] | None:
    """Return None for Admin (all projects), or the set of project IDs this user can access."""
    r = normalize_role(user.role)
    if r == "admin":
        return None
    assigned = set(db.scalars(select(ProjectAssignment.project_id).where(ProjectAssignment.user_id == user.id)))
    if r == "project_manager":
        created = set(db.scalars(select(Project.id).where(Project.created_by == user.id)))
        return assigned | created
    return assigned


def require_project_access(db: Session, user: AppUser, project_id: int, manage: bool = False) -> Project:
    proj = db.get(Project, project_id)
    if proj is None:
        raise HTTPException(404, "Project not found")
    r = normalize_role(user.role)
    if r == "admin":
        return proj
    if manage and r != "project_manager":
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Only Admins or Project Managers can manage projects")
    allowed = accessible_project_ids(db, user)
    if allowed is not None and project_id not in allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You do not have access to this project")
    return proj


def accessible_beneficiary_ids(db: Session, user: AppUser) -> set[int] | None:
    """Return None for Admin (all beneficiaries), or active beneficiary IDs enrolled in accessible projects."""
    pids = accessible_project_ids(db, user)
    if pids is None:
        return None
    if not pids:
        return set()
    return set(db.scalars(select(Enrollment.beneficiary_id).where(Enrollment.project_id.in_(pids))))


def require_beneficiary_access(db: Session, user: AppUser, ben_id: int) -> Beneficiary:
    b = db.get(Beneficiary, ben_id)
    if b is None:
        raise HTTPException(404, "beneficiary not found")
    allowed = accessible_beneficiary_ids(db, user)
    if allowed is not None and b.id not in allowed:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "Access denied for this beneficiary")
    return b


def portal_from_api_key(
    portal_code: str, x_api_key: str | None = Header(default=None), db: Session = Depends(get_db)
) -> Portal:
    portal = db.query(Portal).filter(Portal.code == portal_code.upper()).one_or_none()
    if portal is None:
        raise HTTPException(404, "Unknown portal")
    if not x_api_key or not portal.api_key_hash or not hmac.compare_digest(
        hash_api_key(x_api_key), portal.api_key_hash
    ):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid API key")
    return portal
