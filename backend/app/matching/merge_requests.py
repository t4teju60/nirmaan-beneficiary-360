"""Merge request detection, acceptance, rejection suppression, and Admin-only unmerge."""
from __future__ import annotations

import hashlib
import json
import secrets
from datetime import date

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..logs import log_app
from ..models import (
    AppUser,
    Beneficiary,
    Enrollment,
    Event,
    Identifier,
    IdentityLink,
    MergeLog,
    MergeRequest,
    Milestone,
    NextStageSuggestion,
    Notification,
    Program,
    Project,
    SourceRecord,
    utcnow,
)
from ..normalize.contact import normalize_phone
from ..normalize.dates import parse_dob
from ..normalize.misc import normalize_education, normalize_gender
from ..normalize.names import name_features
from ..normalize.places import infer_state_for_district, normalize_state
from .masters import rebuild_master
from .scoring import name_similarity


def _ben_centres(db: Session, ben_id: int) -> set[str]:
    centres: set[str] = set()
    rows = db.scalars(
        select(Project.centre)
        .join(Enrollment, Enrollment.project_id == Project.id)
        .where(Enrollment.beneficiary_id == ben_id)
    )
    for c in rows:
        if c:
            centres.add(c.strip().lower())
    ben = db.get(Beneficiary, ben_id)
    if ben and ben.district:
        centres.add(ben.district.strip().lower())
    return centres


def pair_fingerprint(db: Session, ben_a: Beneficiary, ben_b: Beneficiary) -> str:
    """Deterministic fingerprint of core profile fields for both beneficiaries."""
    items = []
    for b in sorted((ben_a, ben_b), key=lambda x: x.id):
        items.append(
            {
                "id": b.id,
                "full_name": (b.full_name or "").strip().lower(),
                "dob": b.dob.isoformat() if b.dob else "",
                "phone": b.primary_phone or "",
                "gender": b.gender or "",
                "district": (b.district or "").strip().lower(),
                "state": (b.state or "").strip().lower(),
                "centres": sorted(_ben_centres(db, b.id)),
            }
        )
    return hashlib.sha256(json.dumps(items, sort_keys=True).encode()).hexdigest()


def _should_suppress_pair(db: Session, ben_a: Beneficiary, ben_b: Beneficiary, fp: str) -> bool:
    """True if pair already has a pending request OR was rejected with unchanged data."""
    ids = [ben_a.id, ben_b.id]
    existing = list(
        db.scalars(
            select(MergeRequest).where(
                MergeRequest.primary_beneficiary_id.in_(ids),
                MergeRequest.duplicate_beneficiary_id.in_(ids),
            )
        )
    )
    for mr in existing:
        if mr.status == "pending":
            return True
        if mr.status == "rejected" and mr.data_fingerprint == fp:
            return True
    return False


def detect_duplicate_candidates(
    db: Session, new_ben: Beneficiary, project: Project, actor: AppUser
) -> list[MergeRequest]:
    """Check phone+dob, then name+dob+centre. Never auto-merge; emit pending merge_requests."""
    new_phone = new_ben.primary_phone
    new_dob = new_ben.dob
    new_nf = name_features(new_ben.full_name or "")
    new_centre = (project.centre or new_ben.district or "").strip().lower()

    candidates = list(
        db.scalars(
            select(Beneficiary).where(Beneficiary.status == "active", Beneficiary.id != new_ben.id)
        )
    )
    best_match: tuple[Beneficiary, float, str] | None = None
    for cand in candidates:
        score = 0.0
        reason = ""
        # 1. Phone + DOB
        if new_phone and new_dob and cand.primary_phone == new_phone and cand.dob == new_dob:
            score = 0.95
            reason = "Exact phone and DOB match"
        # 2. Name + DOB + Centre
        elif new_dob and new_centre and cand.dob == new_dob and new_nf.get("canon"):
            cand_nf = name_features(cand.full_name or "")
            sim = name_similarity(new_nf, cand_nf)
            cand_centres = _ben_centres(db, cand.id)
            if sim >= 0.85 and new_centre in cand_centres:
                score = round(min(0.92, 0.75 + sim * 0.15), 2)
                reason = f"Name, DOB, and centre match (name similarity {sim:.2f})"
        if score > 0 and (best_match is None or score > best_match[1]):
            best_match = (cand, score, reason)

    if best_match is None:
        return []

    primary, score, reason = best_match
    fp = pair_fingerprint(db, primary, new_ben)
    if _should_suppress_pair(db, primary, new_ben, fp):
        return []

    mr = MergeRequest(
        primary_beneficiary_id=primary.id,
        duplicate_beneficiary_id=new_ben.id,
        match_score=score,
        reason=reason,
        status="pending",
        data_fingerprint=fp,
        requested_by=actor.id,
    )
    db.add(mr)
    db.flush()
    log_app(
        db,
        actor,
        "merge_suggested",
        "merge_requests",
        mr.id,
        None,
        {
            "primary_beneficiary_id": primary.id,
            "duplicate_beneficiary_id": new_ben.id,
            "match_score": score,
            "reason": reason,
        },
    )
    audit(
        db,
        actor.id,
        "merge_suggested",
        "merge_requests",
        mr.id,
        {"primary_id": primary.id, "duplicate_id": new_ben.id, "score": score},
    )
    return [mr]


def recheck_beneficiary_duplicates(db: Session, ben: Beneficiary, actor: AppUser) -> list[MergeRequest]:
    """Re-evaluate duplicate matches after a beneficiary's profile data is updated."""
    enr = db.scalars(
        select(Enrollment).where(Enrollment.beneficiary_id == ben.id).order_by(Enrollment.id.desc())
    ).first()
    if enr and enr.project_id:
        proj = db.get(Project, enr.project_id)
    else:
        proj = Project(program_id=1, name="", centre=ben.district or "", cohort="")
    if proj is None:
        return []
    return detect_duplicate_candidates(db, ben, proj, actor)


def create_beneficiary_for_project(
    db: Session, user: AppUser, project: Project, data: dict
) -> dict:
    """Step 4 entry flow:
    1. Check identity_links for (source_db, source_id).
    2. If not found, create profile + identity_link + enrollment + milestone.
    3. Check phone+dob then name+dob+centre -> create pending merge_requests (never auto-merge).
    """
    full_name = (data.get("full_name") or "").strip()
    if not full_name:
        raise ValueError("full_name is required")

    source_db = (data.get("source_db") or f"project_{project.id}").strip()
    source_id = (data.get("source_id") or "").strip() or f"FLD-{project.id}-{secrets.token_hex(4).upper()}"

    raw_phone = data.get("phone") or data.get("primary_phone") or ""
    norm_phone, _ = normalize_phone(str(raw_phone)) if raw_phone else (None, None)
    raw_dob = data.get("dob")
    dob_info = parse_dob(raw_dob) if raw_dob else {"dob": None, "precision": None}
    dob_val, dob_prec = dob_info["dob"], dob_info["precision"]
    gender = normalize_gender(data.get("gender")) if data.get("gender") else None
    edu_label, edu_ord = normalize_education(data.get("education") or data.get("education_level"))
    enr_status = (data.get("status") or "active").strip().lower().replace(" ", "_")
    if enr_status not in ("active", "completed", "dropped_out", "on_hold"):
        enr_status = "active"
    start_date_val = data.get("start_date")
    if isinstance(start_date_val, str) and start_date_val:
        start_date_val = date.fromisoformat(start_date_val[:10])
    elif not isinstance(start_date_val, date):
        start_date_val = date.today()

    # Step 1: Check identity_links first for (source_db, source_id)
    existing_link = db.get(IdentityLink, (source_db, source_id))
    if existing_link is not None:
        ben = db.get(Beneficiary, existing_link.canonical_beneficiary_id)
        while ben and ben.merged_into_id:
            ben = db.get(Beneficiary, ben.merged_into_id)
        if ben is None:
            raise ValueError("identity_links points to missing beneficiary")
        enr = db.scalars(
            select(Enrollment).where(
                Enrollment.beneficiary_id == ben.id,
                Enrollment.project_id == project.id,
                Enrollment.source_db == source_db,
                Enrollment.source_id == source_id,
            )
        ).first()
        if enr is None:
            enr = Enrollment(
                beneficiary_id=ben.id,
                program_id=project.program_id,
                project_id=project.id,
                project_name=project.name,
                status=enr_status,
                start_date=start_date_val,
                source_db=source_db,
                source_id=source_id,
            )
            db.add(enr)
            db.flush()
            db.add(
                Milestone(
                    enrollment_id=enr.id,
                    event_type="enrolled" if enr_status == "active" else enr_status,
                    event_date=start_date_val,
                    notes=f"Linked via identity_links ({source_db}:{source_id})",
                )
            )
        db.flush()
        return {
            "beneficiary": ben,
            "enrollment": enr,
            "existing_via_identity_link": True,
            "merge_requests": [],
        }

    # Step 2: Create new beneficiary profile + identity_links + enrollment + milestone
    nf = name_features(full_name)
    district_val = (data.get("district") or project.centre or "").strip() or None
    state_val = normalize_state(data.get("state")) if data.get("state") else infer_state_for_district(district_val)
    ben = Beneficiary(
        nirmaan_id=f"TMP-FLD-{secrets.token_hex(4)}",
        full_name=full_name,
        name_key=nf["sorted_key"],
        dob=dob_val,
        dob_precision=dob_prec,
        gender=gender,
        guardian_name=(data.get("guardian_name") or "").strip() or None,
        primary_phone=norm_phone,
        primary_email=(data.get("email") or "").strip().lower() or None,
        district=district_val,
        state=state_val,
        village=(data.get("village") or "").strip() or None,
        education_level=edu_label,
        education_ordinal=edu_ord,
        status="active",
        created_by=user.id,
    )
    db.add(ben)
    db.flush()
    ben.nirmaan_id = f"NOP-{ben.id:06d}"

    db.add(
        IdentityLink(
            canonical_beneficiary_id=ben.id,
            source_db=source_db,
            source_table="beneficiaries",
            source_id=source_id,
            match_score=1.0,
        )
    )
    if norm_phone:
        db.add(
            Identifier(
                beneficiary_id=ben.id,
                type="phone",
                value_normalized=norm_phone,
                portal_code=source_db,
                is_primary=True,
            )
        )
    db.add(
        Identifier(
            beneficiary_id=ben.id,
            type="portal_id",
            value_normalized=f"{source_db}:{source_id}",
            portal_code=source_db,
            is_primary=False,
        )
    )

    enr = Enrollment(
        beneficiary_id=ben.id,
        program_id=project.program_id,
        project_id=project.id,
        project_name=project.name,
        status=enr_status,
        start_date=start_date_val,
        source_db=source_db,
        source_id=source_id,
    )
    db.add(enr)
    db.flush()

    db.add(
        Milestone(
            enrollment_id=enr.id,
            event_type="enrolled" if enr_status == "active" else enr_status,
            event_date=start_date_val,
            notes=f"Entered in {project.name}",
        )
    )
    prog = db.get(Program, project.program_id)
    db.add(
        Event(
            beneficiary_id=ben.id,
            enrollment_id=enr.id,
            type="enrolled" if enr_status == "active" else enr_status,
            description=f"Enrolled in {prog.name if prog else 'program'} ({project.name})",
            event_date=start_date_val,
            meta={"project_id": project.id, "source_db": source_db, "source_id": source_id},
        )
    )
    log_app(
        db,
        user,
        "create",
        "beneficiaries",
        ben.id,
        None,
        {
            "nirmaan_id": ben.nirmaan_id,
            "full_name": ben.full_name,
            "project_id": project.id,
            "source_db": source_db,
            "source_id": source_id,
        },
    )
    audit(db, user.id, "create_beneficiary", "beneficiary", ben.id, {"project_id": project.id})

    # Step 3: Check for duplicates (phone+dob, then name+dob+centre). Never auto-merge.
    mrs = detect_duplicate_candidates(db, ben, project, user)
    db.flush()
    return {
        "beneficiary": ben,
        "enrollment": enr,
        "existing_via_identity_link": False,
        "merge_requests": mrs,
    }


def accept_merge_request(db: Session, mr: MergeRequest, reviewer: AppUser) -> MergeLog:
    if mr.status != "pending":
        raise ValueError(f"merge_request #{mr.id} is already {mr.status}")
    primary = db.get(Beneficiary, mr.primary_beneficiary_id)
    dup = db.get(Beneficiary, mr.duplicate_beneficiary_id)
    if primary is None or dup is None:
        raise ValueError("beneficiary missing")
    while primary.merged_into_id:
        primary = db.get(Beneficiary, primary.merged_into_id)
    if dup.status != "active" or primary.status != "active" or primary.id == dup.id:
        raise ValueError("both beneficiaries must be distinct and active")

    dup_links = list(db.scalars(select(IdentityLink).where(IdentityLink.canonical_beneficiary_id == dup.id)))
    dup_enrs = list(db.scalars(select(Enrollment).where(Enrollment.beneficiary_id == dup.id)))
    dup_recs = list(db.scalars(select(SourceRecord).where(SourceRecord.master_id == dup.id)))
    dup_events = list(db.scalars(select(Event).where(Event.beneficiary_id == dup.id, Event.derived.is_(False))))
    dup_suggs = list(db.scalars(select(NextStageSuggestion).where(NextStageSuggestion.beneficiary_id == dup.id)))
    dup_notes = list(db.scalars(select(Notification).where(Notification.beneficiary_id == dup.id)))
    dup_idents = list(db.scalars(select(Identifier).where(Identifier.beneficiary_id == dup.id)))

    snapshot = {
        "from": {
            "full_name": dup.full_name,
            "dob": dup.dob.isoformat() if dup.dob else None,
            "gender": dup.gender,
            "primary_phone": dup.primary_phone,
            "district": dup.district,
            "state": dup.state,
        },
        "identity_links": [
            {
                "source_db": l.source_db,
                "source_table": l.source_table,
                "source_id": l.source_id,
                "match_score": l.match_score,
            }
            for l in dup_links
        ],
        "enrollment_ids": [e.id for e in dup_enrs],
        "source_record_ids": [r.id for r in dup_recs],
        "event_ids": [ev.id for ev in dup_events],
        "suggestion_ids": [s.id for s in dup_suggs],
        "notification_ids": [n.id for n in dup_notes],
        "identifier_ids": [i.id for i in dup_idents],
    }

    # Link both source IDs to one canonical_beneficiary_id in identity_links
    for l in dup_links:
        l.canonical_beneficiary_id = primary.id
        l.match_score = mr.match_score

    # Ensure provenance identity_links exist for enrollments that have source_db/source_id
    for e in list(db.scalars(select(Enrollment).where(Enrollment.beneficiary_id == primary.id))) + dup_enrs:
        if e.source_db and e.source_id:
            if db.get(IdentityLink, (e.source_db, e.source_id)) is None:
                db.add(
                    IdentityLink(
                        canonical_beneficiary_id=primary.id,
                        source_db=e.source_db,
                        source_table="beneficiaries",
                        source_id=e.source_id,
                        match_score=1.0,
                    )
                )

    # Move enrollments (and their milestones follow via enrollment_id) to canonical beneficiary
    for e in dup_enrs:
        e.beneficiary_id = primary.id
    for r in dup_recs:
        r.master_id = primary.id
    for ev in dup_events:
        ev.beneficiary_id = primary.id
    for s in dup_suggs:
        # Avoid violating unique constraint (beneficiary_id, to_program_id, rule_id, rule_version)
        conflict = db.scalars(
            select(NextStageSuggestion).where(
                NextStageSuggestion.beneficiary_id == primary.id,
                NextStageSuggestion.to_program_id == s.to_program_id,
                NextStageSuggestion.rule_id == s.rule_id,
                NextStageSuggestion.rule_version == s.rule_version,
            )
        ).first()
        if conflict is None:
            s.beneficiary_id = primary.id
        else:
            db.delete(s)
    for n in dup_notes:
        n.beneficiary_id = primary.id
    for i in dup_idents:
        i.beneficiary_id = primary.id

    dup.status = "merged"
    dup.merged_into_id = primary.id

    mlog = MergeLog(
        from_beneficiary_id=dup.id,
        into_beneficiary_id=primary.id,
        reason=mr.reason or f"merge_request #{mr.id}",
        snapshot=snapshot,
        created_by=reviewer.id,
    )
    db.add(mlog)
    db.flush()

    if dup_recs or db.scalars(select(SourceRecord).where(SourceRecord.master_id == primary.id)).first():
        rebuild_master(db, primary)

    mr.status = "approved"
    mr.reviewed_by = reviewer.id
    mr.reviewed_at = utcnow()
    mr.merge_log_id = mlog.id

    db.add(
        Event(
            beneficiary_id=primary.id,
            type="merged",
            description=f"Merged {dup.nirmaan_id} into {primary.nirmaan_id} (merge request #{mr.id})",
            event_date=date.today(),
            meta={"merge_request_id": mr.id, "merge_log_id": mlog.id, "from": dup.nirmaan_id},
        )
    )
    log_app(
        db,
        reviewer,
        "merge_approved",
        "merge_requests",
        mr.id,
        {"status": "pending", "duplicate_status": "active"},
        {
            "status": "approved",
            "canonical_beneficiary_id": primary.id,
            "duplicate_beneficiary_id": dup.id,
            "merge_log_id": mlog.id,
        },
    )
    audit(
        db,
        reviewer.id,
        "merge",
        "beneficiary",
        primary.id,
        {"from": dup.nirmaan_id, "into": primary.nirmaan_id, "merge_request_id": mr.id},
    )
    db.flush()
    return mlog


def reject_merge_request(db: Session, mr: MergeRequest, reviewer: AppUser) -> MergeRequest:
    if mr.status != "pending":
        raise ValueError(f"merge_request #{mr.id} is already {mr.status}")
    primary = db.get(Beneficiary, mr.primary_beneficiary_id)
    dup = db.get(Beneficiary, mr.duplicate_beneficiary_id)
    mr.status = "rejected"
    mr.reviewed_by = reviewer.id
    mr.reviewed_at = utcnow()
    if primary and dup:
        mr.data_fingerprint = pair_fingerprint(db, primary, dup)
    log_app(
        db,
        reviewer,
        "merge_rejected",
        "merge_requests",
        mr.id,
        {"status": "pending"},
        {"status": "rejected", "data_fingerprint": mr.data_fingerprint},
    )
    audit(
        db,
        reviewer.id,
        "merge_reject",
        "merge_requests",
        mr.id,
        {"primary_id": mr.primary_beneficiary_id, "duplicate_id": mr.duplicate_beneficiary_id},
    )
    db.flush()
    return mr


def unmerge_merge_request(db: Session, mr: MergeRequest, admin_user: AppUser) -> dict:
    """Admin-only: remove one identity_links row and restore separate profiles without deleting data."""
    if mr.status != "approved" or not mr.merge_log_id:
        raise ValueError("Only approved merges can be unmerged")
    mlog = db.get(MergeLog, mr.merge_log_id)
    if mlog is None or mlog.undone_at is not None:
        raise ValueError("Merge already undone")
    primary = db.get(Beneficiary, mlog.into_beneficiary_id)
    dup = db.get(Beneficiary, mlog.from_beneficiary_id)
    if primary is None or dup is None:
        raise ValueError("Beneficiaries not found")

    snap = mlog.snapshot or {}
    removed_links = []
    # Remove one identity_links row that linked dup's source into primary (without deleting profile/enrollment data)
    for link_info in snap.get("identity_links", [])[:1]:
        link = db.get(IdentityLink, (link_info["source_db"], link_info["source_id"]))
        if link is not None and link.canonical_beneficiary_id == primary.id:
            removed_links.append({"source_db": link.source_db, "source_id": link.source_id})
            db.delete(link)
    # Restore any additional links (if >1) back to dup
    for link_info in snap.get("identity_links", [])[1:]:
        link = db.get(IdentityLink, (link_info["source_db"], link_info["source_id"]))
        if link is not None:
            link.canonical_beneficiary_id = dup.id

    # Restore enrollments (and milestones follow via enrollment_id), source_records, events, etc.
    for eid in snap.get("enrollment_ids", []):
        e = db.get(Enrollment, eid)
        if e is not None:
            e.beneficiary_id = dup.id
    for rid in snap.get("source_record_ids", []):
        r = db.get(SourceRecord, rid)
        if r is not None:
            r.master_id = dup.id
    for evid in snap.get("event_ids", []):
        ev = db.get(Event, evid)
        if ev is not None:
            ev.beneficiary_id = dup.id
    for sid in snap.get("suggestion_ids", []):
        s = db.get(NextStageSuggestion, sid)
        if s is not None:
            s.beneficiary_id = dup.id
    for nid in snap.get("notification_ids", []):
        n = db.get(Notification, nid)
        if n is not None:
            n.beneficiary_id = dup.id
    for iid in snap.get("identifier_ids", []):
        i = db.get(Identifier, iid)
        if i is not None:
            i.beneficiary_id = dup.id

    dup.status = "active"
    dup.merged_into_id = None
    mlog.undone_at = utcnow()
    mr.status = "rejected"
    mr.reviewed_by = admin_user.id
    mr.reviewed_at = utcnow()
    mr.data_fingerprint = pair_fingerprint(db, primary, dup)

    db.flush()
    if db.scalars(select(SourceRecord).where(SourceRecord.master_id == primary.id)).first():
        rebuild_master(db, primary)
    if db.scalars(select(SourceRecord).where(SourceRecord.master_id == dup.id)).first():
        rebuild_master(db, dup)

    for b in (primary, dup):
        db.add(
            Event(
                beneficiary_id=b.id,
                type="unmerged",
                description=f"Unmerged {dup.nirmaan_id} from {primary.nirmaan_id}",
                event_date=date.today(),
                meta={"merge_request_id": mr.id, "merge_log_id": mlog.id},
            )
        )
    log_app(
        db,
        admin_user,
        "unmerge",
        "identity_links",
        str(mr.id),
        {"canonical_beneficiary_id": primary.id, "removed_identity_links": removed_links},
        {"restored_beneficiary_id": dup.id, "status": "active"},
    )
    audit(
        db,
        admin_user.id,
        "unmerge",
        "beneficiary",
        primary.id,
        {"merge_request_id": mr.id, "restored": dup.nirmaan_id, "removed_links": removed_links},
    )
    db.flush()
    return {
        "merge_request_id": mr.id,
        "primary_beneficiary_id": primary.id,
        "restored_beneficiary_id": dup.id,
        "removed_identity_links": removed_links,
    }

