"""Next-stage suggestions and eligibility rules."""
from __future__ import annotations

from datetime import date

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel
from rapidfuzz import fuzz
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..db import get_db
from ..eligibility.engine import evaluate_rule_for, refresh_suggestions
from ..eligibility.evaluator import RuleError, validate
from ..models import AppUser, Beneficiary, EligibilityRule, Event, NextStageSuggestion, Program
from ..normalize.contact import mask_phone
from ..normalize.names import name_features
from ..security import accessible_beneficiary_ids, admin_required, pm_or_admin_required, require_beneficiary_access
from .common import Page, iso

router = APIRouter(tags=["suggestions"])
TRANSITIONS = {
    "open": {"contacted", "enrolled", "declined", "dismissed"},
    "contacted": {"enrolled", "declined", "dismissed", "open"},
    "declined": {"open"},
    "dismissed": {"open"},
    "enrolled": {"open"},
}


def suggestion_filter(stmt, status=None, program=None, district=None, q=None, db=None, ids=None, consent_only=False, state=None):
    stmt = stmt.join(Beneficiary, Beneficiary.id == NextStageSuggestion.beneficiary_id).where(Beneficiary.status == "active")
    if ids:
        stmt = stmt.where(NextStageSuggestion.id.in_(ids))
    if status:
        stmt = stmt.where(NextStageSuggestion.status == status)
    if program:
        stmt = stmt.join(Program, Program.id == NextStageSuggestion.to_program_id).where(Program.code == program)
    if district:
        stmt = stmt.where(Beneficiary.district == district)
    if state:
        stmt = stmt.where(Beneficiary.state == state)
    if consent_only:
        stmt = stmt.where(Beneficiary.consent_contact.is_(True), Beneficiary.consent_cross_program.is_(True))
    if q:
        key = name_features(q)["sorted_key"]
        pool = db.execute(select(Beneficiary.id, Beneficiary.name_key).where(Beneficiary.status == "active")).all()
        hit = [bid for bid, k in pool if k and fuzz.WRatio(key, k) >= 80]
        stmt = stmt.where(Beneficiary.id.in_(hit))
    return stmt


def _out(db: Session, s: NextStageSuggestion, progs: dict[int, Program]) -> dict:
    b = db.get(Beneficiary, s.beneficiary_id)
    consent = b.consent_cross_program
    return {
        "id": s.id, "status": s.status, "to_program": progs[s.to_program_id].code,
        "to_program_name": progs[s.to_program_id].name, "rule_id": s.rule_id, "rule_version": s.rule_version,
        "reasons": s.reasons if consent else ["A record exists in another program (no cross-program consent)"],
        "created_at": iso(s.created_at), "updated_at": iso(s.updated_at),
        "beneficiary": {"id": b.id, "nirmaan_id": b.nirmaan_id, "full_name": b.full_name, "district": b.district, "state": b.state,
                        "phone": mask_phone(b.primary_phone or b.guardian_phone), "consent_contact": b.consent_contact,
                        "consent_cross_program": consent, "preferred_language": b.preferred_language},
    }


@router.get("/api/suggestions")
def list_suggestions(page: Page = Depends(), status: str | None = "open", program: str | None = None,
                     district: str | None = None, state: str | None = None, q: str | None = None,
                     db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    progs = {p.id: p for p in db.scalars(select(Program))}
    allowed = accessible_beneficiary_ids(db, user)
    stmt = suggestion_filter(select(NextStageSuggestion), status or None, program, district, q, db, state=state)
    if allowed is not None:
        stmt = stmt.where(NextStageSuggestion.beneficiary_id.in_(allowed)) if allowed else stmt.where(NextStageSuggestion.id == -1)
    total = db.scalar(select(func.count()).select_from(stmt.subquery()))
    rows = db.scalars(stmt.order_by(NextStageSuggestion.id).offset(page.offset).limit(page.page_size)).all()
    count_stmt = select(NextStageSuggestion.status, func.count()).group_by(NextStageSuggestion.status)
    if allowed is not None:
        count_stmt = count_stmt.where(NextStageSuggestion.beneficiary_id.in_(allowed)) if allowed else count_stmt.where(NextStageSuggestion.id == -1)
    counts = dict(db.execute(count_stmt).all())
    return {"items": [_out(db, s, progs) for s in rows], "total": total, "page": page.page,
            "page_size": page.page_size, "counts": counts}


@router.post("/api/suggestions/refresh")
def refresh(db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    allowed = accessible_beneficiary_ids(db, user)
    stats = refresh_suggestions(db, list(allowed) if allowed is not None else None)
    audit(db, user.id, "refresh_suggestions", "next_stage_suggestion", None, stats)
    db.commit()
    return stats


class PatchIn(BaseModel):
    status: str
    note: str | None = None


@router.patch("/api/suggestions/{sid}")
def patch(sid: int, body: PatchIn, db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    s = db.get(NextStageSuggestion, sid)
    if s is None:
        raise HTTPException(404)
    require_beneficiary_access(db, user, s.beneficiary_id)
    if body.status not in TRANSITIONS.get(s.status, set()):
        raise HTTPException(409, f"cannot move from {s.status} to {body.status}")
    old = s.status
    s.status = body.status
    prog = db.get(Program, s.to_program_id)
    db.add(Event(beneficiary_id=s.beneficiary_id, type="note",
                 description=f"Suggestion for {prog.name}: {old} -> {body.status}" + (f" ({body.note})" if body.note else ""),
                 event_date=date.today(), meta={"suggestion_id": s.id}))
    audit(db, user.id, "suggestion_status", "next_stage_suggestion", s.id, {"from": old, "to": body.status})
    db.commit()
    # moving to enrolled prompts the admin to create the enrollment
    return {"id": s.id, "status": s.status, "prompt_create_enrollment": body.status == "enrolled",
            "beneficiary_id": s.beneficiary_id, "program_code": prog.code}


# ---------------------------------------------------------------- rules


def _rule_out(r: EligibilityRule) -> dict:
    return {"id": r.id, "name": r.name, "from_program": r.from_program.code if r.from_program else None,
            "to_program": r.to_program.code, "rule_json": r.rule_json, "active": r.active, "version": r.version}


@router.get("/api/eligibility-rules")
def list_rules(db: Session = Depends(get_db), _: AppUser = Depends(admin_required)):
    return [_rule_out(r) for r in db.scalars(select(EligibilityRule).order_by(EligibilityRule.id))]


class RuleIn(BaseModel):
    name: str | None = None
    from_program: str | None = None
    to_program: str | None = None
    rule_json: dict | None = None
    active: bool | None = None


def _prog(db: Session, code: str | None) -> Program | None:
    if not code:
        return None
    p = db.scalars(select(Program).where(Program.code == code)).one_or_none()
    if p is None:
        raise HTTPException(422, f"unknown program {code}")
    return p


@router.put("/api/eligibility-rules/{rid}")
def update_rule(rid: int, body: RuleIn, db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    r = db.get(EligibilityRule, rid)
    if r is None:
        raise HTTPException(404)
    if body.rule_json is not None:
        try:
            validate(body.rule_json)
        except RuleError as e:
            raise HTTPException(422, str(e)) from e
        if body.rule_json != r.rule_json:
            r.rule_json = body.rule_json
            r.version += 1
    if body.name is not None:
        r.name = body.name
    if body.active is not None:
        r.active = body.active
    if body.from_program is not None:
        r.from_program_id = _prog(db, body.from_program).id if body.from_program else None
    if body.to_program:
        r.to_program_id = _prog(db, body.to_program).id
    audit(db, user.id, "update_rule", "eligibility_rule", r.id, {"version": r.version})
    db.commit()
    db.refresh(r)
    return _rule_out(r)


@router.post("/api/eligibility-rules")
def create_rule(body: RuleIn, db: Session = Depends(get_db), user: AppUser = Depends(admin_required)):
    if not body.rule_json or not body.to_program:
        raise HTTPException(422, "rule_json and to_program are required")
    try:
        validate(body.rule_json)
    except RuleError as e:
        raise HTTPException(422, str(e)) from e
    fp = _prog(db, body.from_program)
    r = EligibilityRule(name=body.name or "", from_program_id=fp.id if fp else None,
                        to_program_id=_prog(db, body.to_program).id, rule_json=body.rule_json,
                        active=body.active if body.active is not None else True, version=1)
    db.add(r)
    audit(db, user.id, "create_rule", "eligibility_rule", None, {"name": r.name})
    db.commit()
    db.refresh(r)
    return _rule_out(r)


class RuleTestIn(BaseModel):
    beneficiary_id: int | None = None
    nirmaan_id: str | None = None
    rule_id: int | None = None
    rule_json: dict | None = None
    from_program: str | None = None


@router.post("/api/eligibility-rules/test")
def test_rule(body: RuleTestIn, db: Session = Depends(get_db), _: AppUser = Depends(admin_required)):
    b = None
    if body.beneficiary_id:
        b = db.get(Beneficiary, body.beneficiary_id)
    elif body.nirmaan_id:
        b = db.scalars(select(Beneficiary).where(Beneficiary.nirmaan_id == body.nirmaan_id.strip().upper())).one_or_none()
    if b is None:
        raise HTTPException(404, "beneficiary not found")
    rule_json, fp = body.rule_json, _prog(db, body.from_program) if body.from_program else None
    if body.rule_id:
        r = db.get(EligibilityRule, body.rule_id)
        if r is None:
            raise HTTPException(404, "rule not found")
        rule_json = rule_json or r.rule_json
        fp = fp or r.from_program
    if not rule_json:
        raise HTTPException(422, "rule_json or rule_id required")
    try:
        validate(rule_json)
    except RuleError as e:
        raise HTTPException(422, str(e)) from e
    res = evaluate_rule_for(db, rule_json, b, fp)
    res["beneficiary"] = {"id": b.id, "nirmaan_id": b.nirmaan_id, "full_name": b.full_name}
    return res
