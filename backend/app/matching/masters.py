"""Master beneficiary ("golden record") maintenance: create, rebuild (survivorship), merge, unmerge, unlink.

The master is derived: it can always be rebuilt from its member source records plus link decisions.
"""
from __future__ import annotations

import secrets

from datetime import date, datetime

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..logs import log_app
from ..models import (
    Beneficiary,
    Enrollment,
    Event,
    Identifier,
    MatchCandidate,
    MergeLog,
    NextStageSuggestion,
    Notification,
    Portal,
    Program,
    SourceRecord,
    utcnow,
)

RELIABILITY = {"manual": 3, "spreadsheet": 2, "api": 2, "ocr": 1}
PRECISION = {"exact": 3, "year": 2, "age_only": 1}
TERMINAL = {"completed": 2, "dropped_out": 2, "on_hold": 1, "active": 0}


def _d(s: str | None) -> date | None:
    return date.fromisoformat(s) if s else None


def new_master(db: Session) -> Beneficiary:
    b = Beneficiary(nirmaan_id=f"TMP-{secrets.token_hex(6)}")  # fits String(16); replaced by NOP-xxxxxx after flush
    db.add(b)
    db.flush()
    b.nirmaan_id = f"NOP-{b.id:06d}"
    return b


def _program_by_portal(db: Session) -> dict[int, Program]:
    return {p.portal_id: p for p in db.scalars(select(Program))}


def _rank(r: SourceRecord) -> tuple:
    return (RELIABILITY.get(r.source_mode, 1), r.normalized_json.get("ref_date") or "", r.received_at or datetime.min)


def rebuild_master(db: Session, ben: Beneficiary, programs: dict[int, Program] | None = None,
                   portals: dict[int, Portal] | None = None) -> None:
    programs = programs or _program_by_portal(db)
    portals = portals or {p.id: p for p in db.scalars(select(Portal))}
    recs = list(db.scalars(select(SourceRecord).where(SourceRecord.master_id == ben.id)))
    if not recs:
        return
    ranked = sorted(recs, key=_rank, reverse=True)

    def pick(fn):
        for r in ranked:
            v = fn(r.normalized_json)
            if v not in (None, "", []):
                return v
        return None

    ben.full_name = pick(lambda n: (n.get("name") or {}).get("display")) or ""
    ben.name_key = pick(lambda n: (n.get("name") or {}).get("sorted_key")) or ""
    by_prec = sorted(ranked, key=lambda r: PRECISION.get(r.normalized_json.get("dob_precision") or "", 0), reverse=True)
    best = next((r for r in by_prec if r.normalized_json.get("dob")), None)
    ben.dob = _d(best.normalized_json["dob"]) if best else None
    ben.dob_precision = best.normalized_json.get("dob_precision") if best else None
    ben.gender = pick(lambda n: n.get("gender"))
    ben.guardian_name = pick(lambda n: (n.get("guardian") or {}).get("display"))
    ben.district = pick(lambda n: n.get("district") if n.get("program") != "IH" else None) or pick(lambda n: n.get("district"))
    ben.state = pick(lambda n: n.get("state") if n.get("program") != "IH" else None) or pick(lambda n: n.get("state"))
    ben.village = pick(lambda n: (n.get("village") or {}).get("display"))
    ben.primary_email = pick(lambda n: n.get("email"))
    ben.primary_phone = pick(lambda n: next((p["value"] for p in n.get("phones") or [] if p["role"] in ("self",)), None)) \
        or pick(lambda n: next((p["value"] for p in n.get("phones") or [] if p["role"] in ("contact", "alt")), None))
    ben.guardian_phone = pick(lambda n: next((p["value"] for p in n.get("phones") or [] if p["role"] == "guardian"), None))
    edus = [(r.normalized_json.get("education") or {}) for r in recs]
    edus = [e for e in edus if e.get("ordinal")]
    if edus:
        top = max(edus, key=lambda e: e["ordinal"])
        ben.education_level, ben.education_ordinal = top["label"], top["ordinal"]
    else:
        ben.education_level = ben.education_ordinal = None
    lang = pick(lambda n: n.get("preferred_language"))
    if lang:
        ben.preferred_language = lang
    for fld in ("consent_cross_program", "consent_contact"):
        v = pick(lambda n, f=fld: n.get(f))
        if v is not None:
            setattr(ben, fld, bool(v))
    ben.updated_at = utcnow()

    # identifiers: every value is retained with source and timestamps
    for ident in list(ben.identifiers):
        db.delete(ident)
    db.flush()
    seen: dict[tuple[str, str], Identifier] = {}

    def ident(typ: str, val: str, r: SourceRecord, primary: bool = False):
        k = (typ, val)
        ts = r.received_at or utcnow()
        if k in seen:
            i = seen[k]
            i.first_seen, i.last_seen = min(i.first_seen, ts), max(i.last_seen, ts)
            i.is_primary = i.is_primary or primary
            return
        i = Identifier(beneficiary_id=ben.id, type=typ, value_normalized=val, source_record_id=r.id,
                       portal_code=portals[r.portal_id].code if r.portal_id in portals else None,
                       is_primary=primary, first_seen=ts, last_seen=ts)
        db.add(i)
        seen[k] = i

    for r in sorted(recs, key=lambda r: r.received_at or datetime.min):
        n = r.normalized_json
        code = portals[r.portal_id].code if r.portal_id in portals else "?"
        ident("portal_id", f"{code}:{r.portal_record_id}", r)
        for p in n.get("phones") or []:
            ident("phone", p["value"], r, p["value"] in (ben.primary_phone, ben.guardian_phone))
        if n.get("email"):
            ident("email", n["email"], r, n["email"] == ben.primary_email)
        if n.get("aadhaar"):
            ident("aadhaar_hash", n["aadhaar"]["hash"], r)
            ident("aadhaar_last4", n["aadhaar"]["last4"], r)

    # enrollments: one per (portal, portal_record_id), from the most advanced / latest record
    groups: dict[tuple[int, str], list[SourceRecord]] = {}
    for r in recs:
        groups.setdefault((r.portal_id, r.portal_record_id), []).append(r)
    keep_ids = set()
    for (portal_id, _pid), grp in groups.items():
        prog = programs.get(portal_id)
        if prog is None:
            continue
        latest = max(grp, key=lambda r: (
            TERMINAL.get(r.normalized_json["enrollment"]["status"], 0),
            r.normalized_json["enrollment"].get("exit_date") or "",
            r.normalized_json.get("ref_date") or "",
            r.received_at or datetime.min,
            r.id,
        ))
        grp_ids = [r.id for r in grp]
        found = list(db.scalars(select(Enrollment).where(Enrollment.source_record_id.in_(grp_ids)).order_by(Enrollment.id)))
        enr = found[0] if found else None
        for dup in found[1:]:  # two masters holding the same portal record were merged: collapse
            for ev in db.scalars(select(Event).where(Event.enrollment_id == dup.id)):
                ev.enrollment_id = enr.id
            for sg in db.scalars(select(NextStageSuggestion).where(NextStageSuggestion.from_enrollment_id == dup.id)):
                sg.from_enrollment_id = enr.id
            db.delete(dup)
        if found[1:]:
            db.flush()
        e = latest.normalized_json["enrollment"]
        if enr is None:
            enr = Enrollment(beneficiary_id=ben.id, program_id=prog.id)
            db.add(enr)
        enr.beneficiary_id = ben.id
        enr.program_id = prog.id
        enr.source_record_id = latest.id
        enr.status = e["status"]
        enr.start_date = _d(e.get("start_date"))
        enr.exit_date = _d(e.get("exit_date"))
        enr.project_name = e.get("project_name")
        enr.program_data = e.get("program_data") or {}
        enr.outcome = _outcome(prog.code, e)
        db.flush()
        keep_ids.add(enr.id)

    db.flush()
    db.expire(ben, ["identifiers", "enrollments"])

    # derived timeline events
    for ev in db.scalars(select(Event).where(Event.beneficiary_id == ben.id, Event.derived.is_(True))):
        db.delete(ev)
    db.flush()
    for enr in db.scalars(select(Enrollment).where(Enrollment.beneficiary_id == ben.id)):
        prog = db.get(Program, enr.program_id)
        _derive_events(db, ben, enr, prog)


def _outcome(code: str, e: dict) -> str | None:
    pd = e.get("program_data") or {}
    if code == "SD" and e["status"] == "completed":
        return "Certified" if pd.get("certified") else "Completed, not certified"
    if code == "IH":
        return f"{pd.get('designation') or 'Placed'} at {pd.get('employer') or 'employer'}"
    if code == "SA" and pd.get("class"):
        return f"Reached {pd['class']}"
    return None


def _derive_events(db: Session, ben: Beneficiary, enr: Enrollment, prog: Program) -> None:
    def ev(typ, desc, d):
        db.add(Event(beneficiary_id=ben.id, enrollment_id=enr.id, type=typ, description=desc, event_date=d,
                     derived=True, meta={"program": prog.code}))

    pd = enr.program_data or {}
    where = pd.get("school_name") or pd.get("course") or pd.get("employer") or enr.project_name or ""
    if prog.code == "IH":
        ev("placed", f"Placed as {pd.get('designation') or 'employee'} at {pd.get('employer') or 'employer'}", enr.start_date)
    else:
        ev("enrolled", f"Enrolled in {prog.name}" + (f" ({where})" if where else ""), enr.start_date)
    if enr.status == "completed" and enr.exit_date:
        ev("completed", f"Completed {prog.name}", enr.exit_date)
        if prog.code == "SD" and pd.get("certified"):
            ev("certified", f"Certified in {pd.get('course') or 'course'}", enr.exit_date)
    elif enr.status == "dropped_out":
        ev("dropped_out", f"Left {prog.name}", enr.exit_date)


# ------------------------------------------------------------------ merge / unmerge / unlink


def merge(db: Session, from_id: int, into_id: int, user_id: int | None, reason: str = "") -> MergeLog:
    if from_id == into_id:
        raise ValueError("cannot merge a beneficiary into itself")
    src, dst = db.get(Beneficiary, from_id), db.get(Beneficiary, into_id)
    if src is None or dst is None or src.status != "active" or dst.status != "active":
        raise ValueError("both beneficiaries must exist and be active")
    rec_ids = list(db.scalars(select(SourceRecord.id).where(SourceRecord.master_id == src.id)))
    manual_enr = list(db.scalars(select(Enrollment.id).where(Enrollment.beneficiary_id == src.id,
                                                             Enrollment.source_record_id.is_(None))))
    events = list(db.scalars(select(Event.id).where(Event.beneficiary_id == src.id, Event.derived.is_(False))))
    sugg = list(db.scalars(select(NextStageSuggestion.id).where(NextStageSuggestion.beneficiary_id == src.id)))
    notes = list(db.scalars(select(Notification.id).where(Notification.beneficiary_id == src.id)))
    cands = list(db.scalars(select(MatchCandidate.id).where(MatchCandidate.beneficiary_id == src.id)))
    snapshot = {
        "from": {c: _json(getattr(src, c)) for c in (
            "full_name", "dob", "dob_precision", "gender", "guardian_name", "primary_phone", "primary_email", "district",
            "state", "village", "consent_cross_program", "consent_contact", "preferred_language")},
        "source_record_ids": rec_ids,
        "manual_enrollment_ids": manual_enr,
        "event_ids": events,
        "suggestion_ids": sugg,
        "notification_ids": notes,
        "candidate_ids": cands,
    }
    for r in db.scalars(select(SourceRecord).where(SourceRecord.id.in_(rec_ids))):
        r.master_id = dst.id
    for model, ids in ((Enrollment, manual_enr), (Event, events), (NextStageSuggestion, sugg), (Notification, notes)):
        for row in db.scalars(select(model).where(model.id.in_(ids))):
            row.beneficiary_id = dst.id
    for c in db.scalars(select(MatchCandidate).where(MatchCandidate.id.in_(cands))):
        c.beneficiary_id = dst.id
    src.status, src.merged_into_id = "merged", dst.id
    log = MergeLog(from_beneficiary_id=src.id, into_beneficiary_id=dst.id, reason=reason, snapshot=snapshot,
                   created_by=user_id)
    db.add(log)
    db.flush()
    rebuild_master(db, dst)
    db.add(Event(beneficiary_id=dst.id, type="merged", description=f"Merged {src.nirmaan_id} into this record",
                 event_date=date.today(), meta={"merge_log_id": log.id, "from": src.nirmaan_id, "reason": reason}))
    # pending candidates that now sit inside one master are resolved by this merge
    _resolve_internal_candidates(db, dst.id, user_id)
    audit(db, user_id, "merge", "beneficiary", dst.id, {"from": src.nirmaan_id, "into": dst.nirmaan_id,
                                                         "merge_log_id": log.id, "reason": reason})
    log_app(db, user_id, "merge", "beneficiary", dst.id, {"from_id": src.id}, {"into_id": dst.id, "merge_log_id": log.id})
    return log


def _resolve_internal_candidates(db: Session, ben_id: int, user_id: int | None) -> None:
    rec_ids = set(db.scalars(select(SourceRecord.id).where(SourceRecord.master_id == ben_id)))
    for c in db.scalars(select(MatchCandidate).where(MatchCandidate.status == "pending",
                                                     MatchCandidate.record_a_id.in_(rec_ids))):
        if c.record_b_id in rec_ids or c.beneficiary_id == ben_id:
            c.status, c.reviewed_by, c.reviewed_at = "confirmed", user_id, utcnow()
            c.reason = (c.reason or "") + "|resolved_by_merge"
    refresh_record_statuses(db, rec_ids)


def unmerge(db: Session, log_id: int, user_id: int | None) -> MergeLog:
    log = db.get(MergeLog, log_id)
    if log is None or log.undone_at is not None:
        raise ValueError("merge not found or already undone")
    src, dst = db.get(Beneficiary, log.from_beneficiary_id), db.get(Beneficiary, log.into_beneficiary_id)
    if dst.status != "active":
        raise ValueError("the surviving record was itself merged later; undo that merge first")
    s = log.snapshot
    for r in db.scalars(select(SourceRecord).where(SourceRecord.id.in_(s["source_record_ids"]),
                                                   SourceRecord.master_id == dst.id)):
        r.master_id = src.id
        if r.match_status == "linked_manual":
            r.match_status = "pending_review"
    for model, key in ((Enrollment, "manual_enrollment_ids"), (Event, "event_ids"),
                       (NextStageSuggestion, "suggestion_ids"), (Notification, "notification_ids")):
        for row in db.scalars(select(model).where(model.id.in_(s.get(key, [])))):
            row.beneficiary_id = src.id
    for c in db.scalars(select(MatchCandidate).where(MatchCandidate.id.in_(s.get("candidate_ids", [])))):
        c.beneficiary_id = src.id
    # the review decision that caused the merge (and candidates it auto-resolved) go back to the queue
    tag = f"merge_log:{log.id}"
    involved = set(s["source_record_ids"]) | set(
        db.scalars(select(SourceRecord.id).where(SourceRecord.master_id == dst.id)))
    for c in db.scalars(select(MatchCandidate).where(MatchCandidate.status == "confirmed",
                                                     MatchCandidate.record_a_id.in_(involved))):
        reason = c.reason or ""
        if tag in reason or "resolved_by_merge" in reason:
            c.status, c.reviewed_by, c.reviewed_at = "pending", None, None
            c.reason = reason.split("|")[0] or None
    src.status, src.merged_into_id = "active", None
    log.undone_at = utcnow()
    db.flush()
    rebuild_master(db, dst)
    rebuild_master(db, src)
    refresh_record_statuses(db, s["source_record_ids"])
    for b, other in ((dst, src), (src, dst)):
        db.add(Event(beneficiary_id=b.id, type="unmerged", description=f"Unmerged {src.nirmaan_id} from {dst.nirmaan_id}",
                     event_date=date.today(), meta={"merge_log_id": log.id}))
    audit(db, user_id, "unmerge", "beneficiary", dst.id, {"merge_log_id": log.id, "restored": src.nirmaan_id})
    log_app(db, user_id, "unmerge", "beneficiary", dst.id, {"merge_log_id": log.id}, {"restored_id": src.id})
    return log


def unlink_record(db: Session, record_id: int, user_id: int | None) -> Beneficiary:
    """Detach a source record into its own new master and remember the pair as 'different people'."""
    r = db.get(SourceRecord, record_id)
    old = db.get(Beneficiary, r.master_id) if r.master_id else None
    others = list(db.scalars(select(SourceRecord).where(SourceRecord.master_id == r.master_id, SourceRecord.id != r.id)))
    if not others:
        raise ValueError("record is the only member of its master")
    b = new_master(db)
    if old is not None:
        b.consent_contact, b.consent_cross_program = old.consent_contact, old.consent_cross_program
    r.master_id = b.id
    r.match_status = "linked_manual"
    for o in others:
        db.add(MatchCandidate(record_a_id=r.id, record_b_id=o.id, beneficiary_id=old.id, score=0, decision="reject",
                              status="rejected", reason="unlinked", evidence=[], reviewed_by=user_id,
                              reviewed_at=utcnow()))
    db.flush()
    rebuild_master(db, b)
    if old:
        rebuild_master(db, old)
        db.add(Event(beneficiary_id=old.id, type="note", description=f"Source record {r.portal_record_id} unlinked to {b.nirmaan_id}",
                     event_date=date.today(), meta={"record_id": r.id}))
    audit(db, user_id, "unlink", "source_record", r.id, {"from": old.nirmaan_id if old else None, "to": b.nirmaan_id})
    return b


def refresh_record_statuses(db: Session, record_ids) -> None:
    """A record with no pending candidates gets its settled status back."""
    record_ids = list(record_ids)
    if not record_ids:
        return
    pending = set(db.scalars(select(MatchCandidate.record_a_id).where(MatchCandidate.status == "pending",
                                                                     MatchCandidate.record_a_id.in_(record_ids))))
    for r in db.scalars(select(SourceRecord).where(SourceRecord.id.in_(record_ids))):
        if r.id in pending:
            r.match_status = "pending_review"
        elif r.match_status == "pending_review":
            r.match_status = r.confidence_note.split("base_status=")[1].split(";")[0] \
                if r.confidence_note and "base_status=" in r.confidence_note else "new_master"


def _json(v):
    return v.isoformat() if isinstance(v, (date, datetime)) else v
