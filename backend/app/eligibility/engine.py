"""Eligibility engine and next-stage suggestions (plan section 9)."""
from __future__ import annotations

import logging
from collections import defaultdict
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..config import as_of
from ..models import Beneficiary, EligibilityRule, Enrollment, Event, NextStageSuggestion, Program, utcnow
from ..normalize.dates import age_on
from ..worker import handler
from .evaluator import evaluate

log = logging.getLogger("eligibility")
STATUS_WORD = {"completed": "Completed", "dropped_out": "Left", "active": "Currently in", "on_hold": "On hold in"}


def months_between(a: date | None, b: date) -> int | None:
    if a is None:
        return None
    return (b.year - a.year) * 12 + (b.month - a.month) - (1 if b.day < a.day else 0)


def _enr_ctx(e: Enrollment, today: date) -> dict:
    pd = dict(e.program_data or {})
    return {
        "status": e.status,
        "start_date": e.start_date.isoformat() if e.start_date else None,
        "exit_date": e.exit_date.isoformat() if e.exit_date else None,
        "months_since_exit": months_between(e.exit_date, today),
        "certified": bool(pd.get("certified")),
        "program_data": pd,
        "_obj": e,
    }


def build_context(b: Beneficiary, enrollments: list[Enrollment], programs: dict[int, Program],
                  from_program: Program | None, today: date | None = None) -> dict:
    today = today or as_of()
    latest: dict[str, Enrollment] = {}
    for e in sorted(enrollments, key=lambda e: (e.start_date or date.min, e.id)):
        latest[programs[e.program_id].code] = e
    enr = {code: _enr_ctx(e, today) for code, e in latest.items()}
    cur = enr.get(from_program.code) if from_program else None
    return {
        "age": age_on(b.dob, today) if b.dob else None,
        "education_ordinal": b.education_ordinal,
        "education_level": b.education_level,
        "district": b.district,
        "state": b.state,
        "village": b.village,
        "gender": b.gender,
        "dob_precision": b.dob_precision,
        "has_enrollment_in": set(latest),
        "certified": any(v["certified"] for v in enr.values()),
        "enrollment": enr,
        "current_enrollment": cur,
        "months_since_exit": cur["months_since_exit"] if cur else None,
    }


def reasons_for(ctx: dict, rule: EligibilityRule, programs_by_code: dict[str, Program]) -> list[str]:
    out = []
    cur = ctx.get("current_enrollment")
    if cur and rule.from_program:
        e: Enrollment = cur["_obj"]
        when = e.exit_date.strftime("%b %Y") if e.exit_date else None
        out.append(f"{STATUS_WORD.get(e.status, e.status)} {rule.from_program.name}" + (f" in {when}" if when else ""))
        if cur["certified"]:
            course = cur["program_data"].get("course")
            out.append(f"Certified{(' in ' + course) if course else ''}")
    if ctx.get("age") is not None:
        out.append(f"Age {ctx['age']}")
    if ctx.get("education_level"):
        lvl = ctx["education_level"]
        out.append(f"{lvl} passed" if lvl.startswith("Class") else lvl)
    out.append(f"Not yet in {rule.to_program.name}")
    return out


def _ctx_for_rule(b, enrollments, programs, rule):
    return build_context(b, enrollments, programs, rule.from_program)


def evaluate_rule_for(db: Session, rule_json: dict, b: Beneficiary, from_program: Program | None) -> dict:
    """Test a rule against one beneficiary (Settings -> 'test against beneficiary X')."""
    programs = {p.id: p for p in db.scalars(select(Program))}
    enrollments = list(db.scalars(select(Enrollment).where(Enrollment.beneficiary_id == b.id)))
    ctx = build_context(b, enrollments, programs, from_program)
    trace: list = []
    applicable = from_program is None or ctx["current_enrollment"] is not None
    passed = applicable and evaluate(rule_json, ctx, trace)
    clean = {k: (sorted(v) if isinstance(v, set) else v) for k, v in ctx.items() if k not in ("enrollment", "current_enrollment")}
    clean["current_enrollment"] = {k: v for k, v in (ctx["current_enrollment"] or {}).items() if k != "_obj"} or None
    return {"passed": bool(passed), "applicable": applicable, "trace": trace, "context": clean}


def refresh_suggestions(db: Session, beneficiary_ids: list[int] | None = None) -> dict:
    programs = {p.id: p for p in db.scalars(select(Program))}
    by_code = {p.code: p for p in programs.values()}
    rules = list(db.scalars(select(EligibilityRule).where(EligibilityRule.active.is_(True))))
    stmt = select(Beneficiary).where(Beneficiary.status == "active")
    if beneficiary_ids:
        stmt = stmt.where(Beneficiary.id.in_(beneficiary_ids))
    bens = list(db.scalars(stmt))
    ids = [b.id for b in bens]
    enr_by: dict[int, list[Enrollment]] = defaultdict(list)
    for i in range(0, len(ids), 900):
        for e in db.scalars(select(Enrollment).where(Enrollment.beneficiary_id.in_(ids[i:i + 900]))):
            enr_by[e.beneficiary_id].append(e)
    existing: dict[tuple, NextStageSuggestion] = {}
    for s in db.scalars(select(NextStageSuggestion)):
        existing[(s.beneficiary_id, s.to_program_id, s.rule_id)] = s
    by_target: dict[tuple, list[NextStageSuggestion]] = defaultdict(list)
    for s in existing.values():
        by_target[(s.beneficiary_id, s.to_program_id)].append(s)

    stats = {"evaluated": 0, "created": 0, "updated": 0, "closed_enrolled": 0, "dismissed_not_eligible": 0, "open": 0}
    today = as_of()
    for b in bens:
        enrs = enr_by.get(b.id, [])
        codes = {programs[e.program_id].code for e in enrs}
        for rule in rules:
            stats["evaluated"] += 1
            ctx = build_context(b, enrs, programs, rule.from_program, today)
            applicable = rule.from_program is None or ctx["current_enrollment"] is not None
            ok = applicable and evaluate(rule.rule_json, ctx)
            key = (b.id, rule.to_program_id, rule.id)
            s = existing.get(key)
            if ok:
                # one live suggestion per (beneficiary, target program); respect workflow decisions
                others = [x for x in by_target.get((b.id, rule.to_program_id), []) if x is not s]
                if s is None and any(x.status in ("open", "contacted", "enrolled", "declined") for x in others):
                    continue
                reasons = reasons_for(ctx, rule, by_code)
                cur = ctx["current_enrollment"]
                if s is None:
                    s = NextStageSuggestion(beneficiary_id=b.id, to_program_id=rule.to_program_id, rule_id=rule.id,
                                            rule_version=rule.version, reasons=reasons, status="open",
                                            from_enrollment_id=cur["_obj"].id if cur else None)
                    db.add(s)
                    existing[key] = s
                    by_target[(b.id, rule.to_program_id)].append(s)
                    db.add(Event(beneficiary_id=b.id, type="suggested",
                                 description=f"Suggested for {rule.to_program.name}", event_date=today,
                                 meta={"rule_id": rule.id, "rule_version": rule.version}))
                    stats["created"] += 1
                elif s.status == "open" and (s.rule_version != rule.version or s.reasons != reasons):
                    s.rule_version, s.reasons, s.updated_at = rule.version, reasons, utcnow()
                    stats["updated"] += 1
                elif s.status == "dismissed" and (s.reasons or [""])[-1].startswith("No longer eligible"):
                    s.status, s.reasons, s.rule_version = "open", reasons, rule.version
                    stats["updated"] += 1
            elif s is not None and s.status in ("open", "contacted"):
                target = programs[rule.to_program_id].code
                if target in codes:
                    s.status = "enrolled"
                    stats["closed_enrolled"] += 1
                elif s.status == "open":
                    s.status = "dismissed"
                    s.reasons = list(s.reasons or []) + [f"No longer eligible under rule v{rule.version} ({today.isoformat()})"]
                    stats["dismissed_not_eligible"] += 1
                s.updated_at = utcnow()
    db.flush()
    stats["open"] = db.query(NextStageSuggestion).filter(NextStageSuggestion.status == "open").count()
    db.commit()
    log.info("suggestions refreshed: %s", stats)
    return stats


@handler("refresh_suggestions")
def _job(db: Session, payload: dict) -> None:
    refresh_suggestions(db)
