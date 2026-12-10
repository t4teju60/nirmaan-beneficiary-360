"""Merge requests API: list, accept, reject (PM/Admin), unmerge (Admin only)."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..db import get_db
from ..matching.merge_requests import accept_merge_request, reject_merge_request, unmerge_merge_request
from ..models import AppUser, Beneficiary, Enrollment, MergeRequest, Project
from ..security import accessible_project_ids, admin_required, normalize_role, pm_or_admin_required
from .common import iso

router = APIRouter(prefix="/api/merge-requests", tags=["merge-requests"])


def _ben_summary(db: Session, ben_id: int) -> dict | None:
    b = db.get(Beneficiary, ben_id)
    if b is None:
        return None
    enrs = list(db.scalars(select(Enrollment).where(Enrollment.beneficiary_id == b.id)))
    proj_ids = [e.project_id for e in enrs if e.project_id]
    projs = [db.get(Project, pid) for pid in proj_ids]
    return {
        "id": b.id,
        "nirmaan_id": b.nirmaan_id,
        "full_name": b.full_name,
        "dob": iso(b.dob),
        "gender": b.gender,
        "phone": b.primary_phone,
        "district": b.district,
        "state": b.state,
        "status": b.status,
        "project_ids": proj_ids,
        "projects": [{"id": p.id, "name": p.name, "centre": p.centre} for p in projs if p],
    }


def _mr_out(db: Session, mr: MergeRequest) -> dict:
    return {
        "id": mr.id,
        "primary_beneficiary_id": mr.primary_beneficiary_id,
        "duplicate_beneficiary_id": mr.duplicate_beneficiary_id,
        "match_score": mr.match_score,
        "reason": mr.reason,
        "status": mr.status,
        "merge_log_id": mr.merge_log_id,
        "requested_by": mr.requested_by,
        "reviewed_by": mr.reviewed_by,
        "created_at": iso(mr.created_at),
        "reviewed_at": iso(mr.reviewed_at),
        "primary": _ben_summary(db, mr.primary_beneficiary_id),
        "duplicate": _ben_summary(db, mr.duplicate_beneficiary_id),
    }


def _pm_can_access_mr(db: Session, user: AppUser, mr: MergeRequest) -> bool:
    if normalize_role(user.role) == "admin":
        return True
    pids = accessible_project_ids(db, user) or set()
    if not pids:
        return False
    hit = db.scalars(
        select(Enrollment.id).where(
            Enrollment.beneficiary_id.in_([mr.primary_beneficiary_id, mr.duplicate_beneficiary_id]),
            Enrollment.project_id.in_(pids),
        )
    ).first()
    return hit is not None


@router.get("")
def list_merge_requests(
    status: str | None = None,
    db: Session = Depends(get_db),
    user: AppUser = Depends(pm_or_admin_required),
):
    stmt = select(MergeRequest).order_by(MergeRequest.id.desc())
    if status:
        stmt = stmt.where(MergeRequest.status == status)
    all_mrs = list(db.scalars(stmt))
    visible = [mr for mr in all_mrs if _pm_can_access_mr(db, user, mr)]
    counts = {"pending": 0, "approved": 0, "rejected": 0}
    for mr in db.scalars(select(MergeRequest)):
        if _pm_can_access_mr(db, user, mr):
            counts[mr.status] = counts.get(mr.status, 0) + 1
    return {"items": [_mr_out(db, mr) for mr in visible], "total": len(visible), "counts": counts}


@router.post("/{mr_id}/accept")
def accept(mr_id: int, db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    mr = db.get(MergeRequest, mr_id)
    if mr is None:
        raise HTTPException(404, "Merge request not found")
    if not _pm_can_access_mr(db, user, mr):
        raise HTTPException(403, "You do not manage the projects for this merge request")
    try:
        mlog = accept_merge_request(db, mr, user)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    db.commit()
    return {"ok": True, "merge_log_id": mlog.id, "item": _mr_out(db, mr)}


@router.post("/{mr_id}/reject")
def reject(mr_id: int, db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    mr = db.get(MergeRequest, mr_id)
    if mr is None:
        raise HTTPException(404, "Merge request not found")
    if not _pm_can_access_mr(db, user, mr):
        raise HTTPException(403, "You do not manage the projects for this merge request")
    try:
        reject_merge_request(db, mr, user)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    db.commit()
    return {"ok": True, "item": _mr_out(db, mr)}


@router.post("/{mr_id}/unmerge")
def unmerge(mr_id: int, db: Session = Depends(get_db), admin_user: AppUser = Depends(admin_required)):
    mr = db.get(MergeRequest, mr_id)
    if mr is None:
        raise HTTPException(404, "Merge request not found")
    try:
        res = unmerge_merge_request(db, mr, admin_user)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    db.commit()
    return {"ok": True, **res, "item": _mr_out(db, mr)}

