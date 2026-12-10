"""Review queue (plan 8.6): side-by-side comparison, evidence, decisions."""
from __future__ import annotations

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..matching.engine import resolve_candidate
from ..models import AppUser, Beneficiary, MatchCandidate, Portal, SourceRecord
from ..normalize.contact import mask_phone
from ..security import accessible_beneficiary_ids, normalize_role, pm_or_admin_required
from .common import Page, iso, paginate

router = APIRouter(prefix="/api/review-queue", tags=["review"])

COMPARE_FIELDS = [
    ("name", "Name"), ("dob", "Date of birth / age"), ("gender", "Gender"), ("guardian", "Guardian"),
    ("phones", "Phone"), ("email", "Email"), ("village", "Village"), ("district", "District / city"),
    ("state", "State"), ("education", "Education"), ("aadhaar", "Aadhaar"), ("program", "Program"), ("status", "Enrollment status"),
]
# which evidence signals speak for which field
SIGNAL_FIELD = {
    "name": "name", "name_initials": "name", "name_common": "name", "dob": "dob", "age": "dob", "guardian": "guardian",
    "gender": "gender", "phone": "phones", "email": "email", "village": "village", "district": "district", "state": "state",
    "aadhaar": "aadhaar",
}


def _field_values(n: dict) -> dict:
    dob = n.get("dob") if n.get("dob_precision") == "exact" else (
        f"age {n.get('age')} (~{n.get('birth_year')})" if n.get("dob_precision") == "age_only" else
        (str(n.get("birth_year")) if n.get("birth_year") else None))
    return {
        "name": (n.get("name") or {}).get("display"),
        "dob": dob,
        "gender": n.get("gender"),
        "guardian": (n.get("guardian") or {}).get("display"),
        "phones": ", ".join(mask_phone(p["value"]) for p in n.get("phones") or []) or None,
        "email": n.get("email"),
        "village": (n.get("village") or {}).get("display"),
        "district": n.get("district"),
        "state": n.get("state"),
        "education": (n.get("education") or {}).get("label"),
        "aadhaar": ("xxxx-" + n["aadhaar"]["last4"]) if n.get("aadhaar") else None,
        "program": n.get("program"),
        "status": (n.get("enrollment") or {}).get("status"),
    }


def _field_status(evidence: list[dict], a: dict, b: dict) -> dict:
    out = {}
    for f, _label in COMPARE_FIELDS:
        if a.get(f) in (None, "") or b.get(f) in (None, ""):
            out[f] = "missing"
            continue
        ws = [e["weight"] for e in evidence if SIGNAL_FIELD.get(e["signal"].split("_")[0]) == f
              and e["signal"] not in ("name_common",)]
        if not ws:
            out[f] = "match" if str(a[f]).lower() == str(b[f]).lower() else "neutral"
        elif max(ws) >= 2.5 or (f in ("gender", "district", "state", "village", "phones", "email") and max(ws) > 0):
            out[f] = "match"
        elif min(ws) < 0:
            out[f] = "conflict"
        else:
            out[f] = "near"
    return out


def _record_out(r: SourceRecord | None, portals: dict) -> dict | None:
    if r is None:
        return None
    return {"id": r.id, "portal": portals.get(r.portal_id), "portal_record_id": r.portal_record_id,
            "master_id": r.master_id, "source_mode": r.source_mode, "match_status": r.match_status,
            "received_at": iso(r.received_at), "fields": _field_values(r.normalized_json)}


def _cand_out(db: Session, c: MatchCandidate, portals: dict, full: bool = False) -> dict:
    ra = db.get(SourceRecord, c.record_a_id)
    rb = db.get(SourceRecord, c.record_b_id) if c.record_b_id else None
    ben = db.get(Beneficiary, c.beneficiary_id) if c.beneficiary_id else None
    out = {
        "id": c.id, "score": c.score, "status": c.status, "reason": (c.reason or "").split("|")[0] or None,
        "created_at": iso(c.created_at),
        "record_a": _record_out(ra, portals), "record_b": _record_out(rb, portals),
        "beneficiary": {"id": ben.id, "nirmaan_id": ben.nirmaan_id, "full_name": ben.full_name} if ben else None,
        "master_a": None,
    }
    if ra and ra.master_id:
        ma = db.get(Beneficiary, ra.master_id)
        out["master_a"] = {"id": ma.id, "nirmaan_id": ma.nirmaan_id, "full_name": ma.full_name}
    if full:
        out["evidence"] = c.evidence
        out["fields"] = [{"field": f, "label": lbl} for f, lbl in COMPARE_FIELDS]
        if ra and rb:
            out["field_status"] = _field_status(c.evidence, out["record_a"]["fields"], out["record_b"]["fields"])
    return out


@router.get("")
def queue(page: Page = Depends(), status: str = "pending", min_score: float | None = None,
          max_score: float | None = None, db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    portals = {p.id: p.code for p in db.scalars(select(Portal))}
    stmt = select(MatchCandidate).where(MatchCandidate.status == status)
    allowed = accessible_beneficiary_ids(db, user)
    if allowed is not None:
        if not allowed:
            stmt = stmt.where(MatchCandidate.id == -1)
        else:
            rec_ids = list(db.scalars(select(SourceRecord.id).where(SourceRecord.master_id.in_(allowed))))
            stmt = stmt.where(
                MatchCandidate.beneficiary_id.in_(allowed)
                | (MatchCandidate.record_a_id.in_(rec_ids) if rec_ids else False)
            )
    if min_score is not None:
        stmt = stmt.where(MatchCandidate.score >= min_score)
    if max_score is not None:
        stmt = stmt.where(MatchCandidate.score < max_score)
    stmt = stmt.order_by(MatchCandidate.score.desc(), MatchCandidate.id)
    res = paginate(db, stmt, page, lambda c: _cand_out(db, c, portals))
    counts = dict(db.execute(select(MatchCandidate.status, func.count()).group_by(MatchCandidate.status)).all())
    res["counts"] = counts
    return res


@router.get("/{cand_id}")
def detail(cand_id: int, db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    c = db.get(MatchCandidate, cand_id)
    if c is None:
        raise HTTPException(404)
    allowed = accessible_beneficiary_ids(db, user)
    if allowed is not None:
        ra = db.get(SourceRecord, c.record_a_id)
        if c.beneficiary_id not in allowed and (not ra or ra.master_id not in allowed):
            raise HTTPException(403, "Access denied for this review candidate")
    portals = {p.id: p.code for p in db.scalars(select(Portal))}
    return _cand_out(db, c, portals, full=True)


class DecisionIn(BaseModel):
    decision: str  # same | different | skip


@router.post("/{cand_id}/decision")
def decide(cand_id: int, body: DecisionIn, db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    c = db.get(MatchCandidate, cand_id)
    if c is None:
        raise HTTPException(404)
    allowed = accessible_beneficiary_ids(db, user)
    if allowed is not None:
        ra = db.get(SourceRecord, c.record_a_id)
        if c.beneficiary_id not in allowed and (not ra or ra.master_id not in allowed):
            raise HTTPException(403, "Access denied for this review candidate")
    try:
        res = resolve_candidate(db, c, body.decision, user.id)
    except ValueError as e:
        raise HTTPException(409, str(e)) from e
    if body.decision == "same":
        from ..worker import enqueue

        enqueue(db, "refresh_suggestions", {"reason": f"merge via review {cand_id}"})
    db.commit()
    nxt = db.scalars(select(MatchCandidate.id).where(MatchCandidate.status == "pending")
                     .order_by(MatchCandidate.score.desc(), MatchCandidate.id)).first()
    return {**res, "next_id": nxt}
