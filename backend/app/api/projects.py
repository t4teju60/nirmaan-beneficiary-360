"""Projects, cohorts, and project assignment endpoints with strict RBAC."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..logs import log_app
from ..models import AppUser, Beneficiary, Enrollment, Program, Project, ProjectAssignment
from ..security import (
    accessible_project_ids,
    admin_required,
    current_user,
    normalize_role,
    pm_or_admin_required,
    require_project_access,
)
from .common import iso

router = APIRouter(prefix="/api/projects", tags=["projects"])


class ProjectCreateIn(BaseModel):
    program_id: int | None = None
    program_code: str | None = None
    name: str
    centre: str = ""
    cohort: str = ""
    status: str = "active"


class ProjectPatchIn(BaseModel):
    name: str | None = None
    centre: str | None = None
    cohort: str | None = None
    status: str | None = None


class AssignIn(BaseModel):
    user_id: int
    role: str = "field_operator"


def _proj_out(db: Session, p: Project, progs: dict[int, Program], users: dict[int, AppUser]) -> dict:
    assigns = list(db.scalars(select(ProjectAssignment).where(ProjectAssignment.project_id == p.id)))
    ben_count = len(
        set(
            db.scalars(
                select(Enrollment.beneficiary_id)
                .join(Beneficiary, Beneficiary.id == Enrollment.beneficiary_id)
                .where(Enrollment.project_id == p.id, Beneficiary.status == "active")
            )
        )
    )
    prog = progs.get(p.program_id)
    creator = users.get(p.created_by) if p.created_by else None
    return {
        "id": p.id,
        "program_id": p.program_id,
        "program_code": prog.code if prog else None,
        "program_name": prog.name if prog else None,
        "name": p.name,
        "centre": p.centre,
        "cohort": p.cohort,
        "status": p.status,
        "created_by": p.created_by,
        "created_by_email": creator.email if creator else None,
        "created_at": iso(p.created_at),
        "beneficiary_count": ben_count,
        "assignments": [
            {
                "id": a.id,
                "user_id": a.user_id,
                "name": users[a.user_id].name if a.user_id in users else "",
                "email": users[a.user_id].email if a.user_id in users else "",
                "role": normalize_role(a.role),
            }
            for a in assigns
            if a.user_id in users
        ],
    }


@router.get("")
def list_projects(db: Session = Depends(get_db), user: AppUser = Depends(current_user)):
    pids = accessible_project_ids(db, user)
    stmt = select(Project).order_by(Project.id.desc())
    if pids is not None:
        stmt = stmt.where(Project.id.in_(pids)) if pids else stmt.where(Project.id == -1)
    progs = {p.id: p for p in db.scalars(select(Program))}
    users = {u.id: u for u in db.scalars(select(AppUser))}
    projects = list(db.scalars(stmt))
    field_operators = [
        {"id": u.id, "name": u.name or u.email.split("@")[0], "email": u.email, "role": normalize_role(u.role)}
        for u in users.values()
        if normalize_role(u.role) == "field_operator"
    ]
    programs = [{"id": p.id, "code": p.code, "name": p.name} for p in sorted(progs.values(), key=lambda x: x.stage_order)]
    return {
        "items": [_proj_out(db, p, progs, users) for p in projects],
        "programs": programs,
        "field_operators": field_operators if normalize_role(user.role) in ("admin", "project_manager") else [],
    }


@router.post("", status_code=201)
def create_project(body: ProjectCreateIn, db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    if not body.name.strip():
        raise HTTPException(422, "Project name is required")
    prog = None
    if body.program_id:
        prog = db.get(Program, body.program_id)
    elif body.program_code:
        prog = db.scalars(select(Program).where(Program.code == body.program_code.upper())).one_or_none()
    if prog is None:
        raise HTTPException(422, "Valid program_id or program_code is required")
    p = Project(
        program_id=prog.id,
        name=body.name.strip(),
        centre=body.centre.strip(),
        cohort=body.cohort.strip(),
        status=body.status or "active",
        created_by=user.id,
    )
    db.add(p)
    db.flush()
    if normalize_role(user.role) == "project_manager":
        db.add(ProjectAssignment(project_id=p.id, user_id=user.id, role="project_manager", assigned_by=user.id))
    audit(db, user.id, "create_project", "projects", p.id, {"name": p.name, "program": prog.code})
    log_app(
        db,
        user,
        "create",
        "projects",
        p.id,
        None,
        {"name": p.name, "program_id": p.program_id, "centre": p.centre, "cohort": p.cohort},
    )
    db.commit()
    progs = {pr.id: pr for pr in db.scalars(select(Program))}
    users = {u.id: u for u in db.scalars(select(AppUser))}
    return _proj_out(db, p, progs, users)


@router.post("/{project_id}/terminate")
def terminate_project(
    project_id: int,
    db: Session = Depends(get_db),
    user: AppUser = Depends(admin_required),
):
    p = db.get(Project, project_id)
    if p is None:
        raise HTTPException(404, "Project not found")
    if p.status == "terminated":
        raise HTTPException(409, "Project is already terminated")
    old = {"name": p.name, "centre": p.centre, "cohort": p.cohort, "status": p.status}
    p.status = "terminated"
    new = {"name": p.name, "centre": p.centre, "cohort": p.cohort, "status": p.status}
    audit(db, user.id, "terminate_project", "projects", p.id, new)
    log_app(db, user, "terminate", "projects", p.id, old, new)
    db.commit()
    progs = {pr.id: pr for pr in db.scalars(select(Program))}
    users = {u.id: u for u in db.scalars(select(AppUser))}
    return _proj_out(db, p, progs, users)


@router.get("/{project_id}")
def get_project(project_id: int, db: Session = Depends(get_db), user: AppUser = Depends(current_user)):
    p = require_project_access(db, user, project_id, manage=False)
    progs = {pr.id: pr for pr in db.scalars(select(Program))}
    users = {u.id: u for u in db.scalars(select(AppUser))}
    return _proj_out(db, p, progs, users)


@router.post("/{project_id}/terminate")
def terminate_project(
    project_id: int,
    db: Session = Depends(get_db),
    user: AppUser = Depends(admin_required),
):
    p = db.get(Project, project_id)
    if p is None:
        raise HTTPException(404, "Project not found")
    if p.status == "terminated":
        raise HTTPException(409, "Project is already terminated")
    old = {"name": p.name, "centre": p.centre, "cohort": p.cohort, "status": p.status}
    p.status = "terminated"
    new = {"name": p.name, "centre": p.centre, "cohort": p.cohort, "status": p.status}
    audit(db, user.id, "terminate_project", "projects", p.id, new)
    log_app(db, user, "terminate", "projects", p.id, old, new)
    db.commit()
    progs = {pr.id: pr for pr in db.scalars(select(Program))}
    users = {u.id: u for u in db.scalars(select(AppUser))}
    return _proj_out(db, p, progs, users)


@router.patch("/{project_id}")
def update_project(
    project_id: int,
    body: ProjectPatchIn,
    db: Session = Depends(get_db),
    user: AppUser = Depends(pm_or_admin_required),
):
    p = require_project_access(db, user, project_id, manage=True)
    old = {"name": p.name, "centre": p.centre, "cohort": p.cohort, "status": p.status}
    if body.name is not None:
        p.name = body.name.strip()
    if body.centre is not None:
        p.centre = body.centre.strip()
    if body.cohort is not None:
        p.cohort = body.cohort.strip()
    if body.status is not None:
        if body.status == "terminated" and normalize_role(user.role) != "admin":
            raise HTTPException(403, "Only Admins can terminate projects")
        p.status = body.status
    new = {"name": p.name, "centre": p.centre, "cohort": p.cohort, "status": p.status}
    audit(db, user.id, "update_project", "projects", p.id, new)
    log_app(db, user, "update", "projects", p.id, old, new)
    db.commit()
    progs = {pr.id: pr for pr in db.scalars(select(Program))}
    users = {u.id: u for u in db.scalars(select(AppUser))}
    return _proj_out(db, p, progs, users)


@router.post("/{project_id}/terminate")
def terminate_project(
    project_id: int,
    db: Session = Depends(get_db),
    user: AppUser = Depends(admin_required),
):
    p = db.get(Project, project_id)
    if p is None:
        raise HTTPException(404, "Project not found")
    if p.status == "terminated":
        raise HTTPException(409, "Project is already terminated")
    old = {"name": p.name, "centre": p.centre, "cohort": p.cohort, "status": p.status}
    p.status = "terminated"
    new = {"name": p.name, "centre": p.centre, "cohort": p.cohort, "status": p.status}
    audit(db, user.id, "terminate_project", "projects", p.id, new)
    log_app(db, user, "terminate", "projects", p.id, old, new)
    db.commit()
    progs = {pr.id: pr for pr in db.scalars(select(Program))}
    users = {u.id: u for u in db.scalars(select(AppUser))}
    return _proj_out(db, p, progs, users)


@router.post("/{project_id}/assignments")
def assign_user(
    project_id: int,
    body: AssignIn,
    db: Session = Depends(get_db),
    user: AppUser = Depends(pm_or_admin_required),
):
    p = require_project_access(db, user, project_id, manage=True)
    target = db.get(AppUser, body.user_id)
    if target is None:
        raise HTTPException(404, "Target user not found")
    target_role = normalize_role(target.role)
    if normalize_role(user.role) == "project_manager" and target_role != "field_operator":
        raise HTTPException(403, "Project Managers can only assign Field Operators")
    existing = db.scalars(
        select(ProjectAssignment).where(ProjectAssignment.project_id == p.id, ProjectAssignment.user_id == target.id)
    ).one_or_none()
    if existing is None:
        db.add(ProjectAssignment(project_id=p.id, user_id=target.id, role=target_role, assigned_by=user.id))
        audit(db, user.id, "assign_project", "projects", p.id, {"user_id": target.id, "email": target.email})
        log_app(
            db,
            user,
            "assign",
            "project_assignments",
            f"{p.id}:{target.id}",
            None,
            {"project_id": p.id, "user_id": target.id, "role": target_role},
        )
        db.commit()
    progs = {pr.id: pr for pr in db.scalars(select(Program))}
    users = {u.id: u for u in db.scalars(select(AppUser))}
    return _proj_out(db, p, progs, users)


@router.post("/{project_id}/terminate")
def terminate_project(
    project_id: int,
    db: Session = Depends(get_db),
    user: AppUser = Depends(admin_required),
):
    p = db.get(Project, project_id)
    if p is None:
        raise HTTPException(404, "Project not found")
    if p.status == "terminated":
        raise HTTPException(409, "Project is already terminated")
    old = {"name": p.name, "centre": p.centre, "cohort": p.cohort, "status": p.status}
    p.status = "terminated"
    new = {"name": p.name, "centre": p.centre, "cohort": p.cohort, "status": p.status}
    audit(db, user.id, "terminate_project", "projects", p.id, new)
    log_app(db, user, "terminate", "projects", p.id, old, new)
    db.commit()
    progs = {pr.id: pr for pr in db.scalars(select(Program))}
    users = {u.id: u for u in db.scalars(select(AppUser))}
    return _proj_out(db, p, progs, users)


@router.delete("/{project_id}/assignments/{target_user_id}")
def unassign_user(
    project_id: int,
    target_user_id: int,
    db: Session = Depends(get_db),
    user: AppUser = Depends(pm_or_admin_required),
):
    p = require_project_access(db, user, project_id, manage=True)
    row = db.scalars(
        select(ProjectAssignment).where(
            ProjectAssignment.project_id == p.id, ProjectAssignment.user_id == target_user_id
        )
    ).one_or_none()
    if row is None:
        raise HTTPException(404, "Assignment not found")
    db.delete(row)
    audit(db, user.id, "unassign_project", "projects", p.id, {"user_id": target_user_id})
    log_app(
        db,
        user,
        "unassign",
        "project_assignments",
        f"{p.id}:{target_user_id}",
        {"project_id": p.id, "user_id": target_user_id},
        None,
    )
    db.commit()
    return {"ok": True}

