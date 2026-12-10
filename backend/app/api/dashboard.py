"""Dashboard aggregates (plan section 11.1). Filters: program, district, date range (enrollment start)."""
from __future__ import annotations

from collections import Counter, defaultdict
from datetime import date, datetime, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..db import get_db
from ..models import (
    AppLog,
    AppUser,
    AuditLog,
    Beneficiary,
    Enrollment,
    MatchCandidate,
    MergeRequest,
    NextStageSuggestion,
    Notification,
    OcrDocument,
    Portal,
    Program,
    Project,
    ProjectAssignment,
    SourceRecord,
    utcnow,
)
from ..security import (
    accessible_beneficiary_ids,
    accessible_project_ids,
    admin_required,
    field_or_admin_required,
    normalize_role,
    pm_or_admin_required,
)
from .common import iso

router = APIRouter(tags=["dashboard"])
ACTIVITY_ACTIONS = ["import", "merge", "unmerge", "unlink", "send", "ocr_verify", "ocr_reject", "review_same", "review_different",
                    "update_rule", "refresh_suggestions"]


def _in_range(d: date | None, start: date | None, end: date | None) -> bool:
    if start is None and end is None:
        return True
    if d is None:
        return False
    return (start is None or d >= start) and (end is None or d <= end)


@router.get("/api/dashboard")
def dashboard(program: str | None = None, district: str | None = None, state: str | None = None,
              date_from: date | None = None, date_to: date | None = None,
              db: Session = Depends(get_db), _: AppUser = Depends(admin_required)):
    progs = {p.id: p for p in db.scalars(select(Program).order_by(Program.stage_order))}
    code_of = {pid: p.code for pid, p in progs.items()}
    portals = {p.id: p for p in db.scalars(select(Portal).order_by(Portal.id))}

    # ---- population in scope
    bens = {b.id: b for b in db.scalars(select(Beneficiary).where(Beneficiary.status == "active"))}
    enr_by: dict[int, list[Enrollment]] = defaultdict(list)
    for e in db.scalars(select(Enrollment)):
        if e.beneficiary_id in bens:
            enr_by[e.beneficiary_id].append(e)

    def in_scope(bid: int) -> bool:
        b = bens[bid]
        if district and b.district != district:
            return False
        if state and b.state != state:
            return False
        es = enr_by.get(bid, [])
        if program and not any(code_of[e.program_id] == program for e in es):
            return False
        if (date_from or date_to) and not any(_in_range(e.start_date, date_from, date_to) for e in es):
            return False
        return True

    scope = {bid for bid in bens if in_scope(bid)}
    enrollments = [e for bid in scope for e in enr_by.get(bid, [])
                   if (not program or code_of[e.program_id] == program) and _in_range(e.start_date, date_from, date_to)]
    codes_by = {bid: {code_of[e.program_id] for e in enr_by.get(bid, [])} for bid in scope}

    # ---- source records
    recs = db.execute(select(SourceRecord.id, SourceRecord.portal_id, SourceRecord.master_id, SourceRecord.match_status,
                             SourceRecord.normalized_json, SourceRecord.confidence_note, SourceRecord.source_mode)).all()
    recs = [r for r in recs if r.master_id in scope]
    per_portal = Counter(portals[r.portal_id].code for r in recs)

    # ---- KPIs
    open_sugg = db.scalar(select(func.count()).select_from(NextStageSuggestion).where(NextStageSuggestion.status == "open")
                          .where(NextStageSuggestion.beneficiary_id.in_(scope) if (program or district or state or date_from or date_to) else True))
    review = db.scalar(select(func.count()).select_from(MatchCandidate).where(MatchCandidate.status == "pending"))
    month_start = datetime.now().replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    sent_month = db.scalar(select(func.count()).select_from(Notification).where(
        Notification.status.in_(["sent", "dry_run"]), Notification.sent_at >= month_start))
    kpis = {
        "beneficiaries": len(scope),
        "source_records": len(recs),
        "records_per_portal": {p.code: per_portal.get(p.code, 0) for p in portals.values()},
        "multi_program": sum(1 for c in codes_by.values() if len(c) >= 2),
        "active_enrollments": sum(1 for e in enrollments if e.status == "active"),
        "open_suggestions": open_sugg,
        "review_queue": review,
        "messages_this_month": sent_month,
    }

    # ---- journey flow (people, not enrollments)
    def has(bid, code, statuses=None):
        return any(code_of[e.program_id] == code and (statuses is None or e.status in statuses) for e in enr_by.get(bid, []))

    sa = [b for b in scope if "SA" in codes_by[b]]
    sd = [b for b in scope if "SD" in codes_by[b]]
    open_by_target = Counter(code_of[s.to_program_id] for s in db.scalars(
        select(NextStageSuggestion).where(NextStageSuggestion.status.in_(["open", "contacted"]))) if s.beneficiary_id in scope)
    flows = {
        "SA->SD": sum(1 for b in sa if "SD" in codes_by[b]),
        "SA->IH (direct)": sum(1 for b in sa if "IH" in codes_by[b] and "SD" not in codes_by[b]),
        "SA dropped out": sum(1 for b in sa if has(b, "SA", {"dropped_out"}) and len(codes_by[b]) == 1),
        "SA still active": sum(1 for b in sa if has(b, "SA", {"active"}) and len(codes_by[b]) == 1),
        "SA completed, not yet in SD": sum(1 for b in sa if has(b, "SA", {"completed"}) and len(codes_by[b]) == 1),
        "SD->IH": sum(1 for b in sd if "IH" in codes_by[b]),
        "SD dropped out": sum(1 for b in sd if has(b, "SD", {"dropped_out"}) and "IH" not in codes_by[b]),
        "SD active / completed, not yet in IH": sum(1 for b in sd if not has(b, "SD", {"dropped_out"}) and "IH" not in codes_by[b]),
    }
    funnel = {
        "stages": [{"code": p.code, "name": p.name, "people": sum(1 for c in codes_by.values() if p.code in c)}
                   for p in progs.values()],
        "flows": flows,
        "eligible_not_enrolled": dict(open_by_target),
    }

    # ---- trend + status
    trend: dict[str, Counter] = defaultdict(Counter)
    status = {p.code: Counter() for p in progs.values()}
    for e in enrollments:
        c = code_of[e.program_id]
        status[c][e.status] += 1
        if e.start_date:
            trend[e.start_date.strftime("%Y-%m")][c] += 1
    months = sorted(trend)
    trend_rows = [{"month": m, **{p.code: trend[m].get(p.code, 0) for p in progs.values()}} for m in months]

    # ---- data quality per portal
    dq = {}
    for p in portals.values():
        rs = [r for r in recs if r.portal_id == p.id]
        n = len(rs) or 1
        nj = [r.normalized_json or {} for r in rs]
        dq[p.code] = {
            "records": len(rs),
            "missing_phone_pct": round(100 * sum(1 for x in nj if not x.get("phones")) / n, 1),
            "missing_dob_pct": round(100 * sum(1 for x in nj if not x.get("dob")) / n, 1),
            "exact_dob_pct": round(100 * sum(1 for x in nj if x.get("dob_precision") == "exact") / n, 1),
            "missing_guardian_pct": round(100 * sum(1 for x in nj if not x.get("guardian")) / n, 1),
            "invalid_phone": sum(1 for r in rs if "phone_invalid" in (r.confidence_note or "")),
        }
    match_mix = Counter(r.match_status for r in recs)
    ocr = dict(db.execute(select(OcrDocument.status, func.count()).group_by(OcrDocument.status)).all())
    decided = ocr.get("verified", 0) + ocr.get("rejected", 0)
    quality = {
        "per_portal": dq,
        "match_status": dict(match_mix),
        "ocr": {**ocr, "approval_rate": round(100 * ocr.get("verified", 0) / decided, 1) if decided else None},
        "invalid_phone_total": sum(v["invalid_phone"] for v in dq.values()),
    }

    # ---- geography
    geo: dict[str, Counter] = defaultdict(Counter)
    for bid in scope:
        d = bens[bid].district or "Unknown"
        geo[d]["total"] += 1
        for c in codes_by[bid]:
            geo[d][c] += 1
    geography = sorted(({"district": d, **dict(c)} for d, c in geo.items()), key=lambda r: -r["total"])

    # ---- activity
    users = {u.id: u.email for u in db.scalars(select(AppUser))}
    acts = db.scalars(select(AuditLog).where(AuditLog.action.in_(ACTIVITY_ACTIONS)).order_by(AuditLog.id.desc()).limit(15))
    activity = [{"id": a.id, "ts": iso(a.ts), "action": a.action, "entity_type": a.entity_type, "entity_id": a.entity_id,
                 "user": users.get(a.user_id, "system"), "summary": _summary(a)} for a in acts]

    districts = sorted({b.district for b in bens.values() if b.district})
    states = sorted({b.state for b in bens.values() if b.state})
    return {"kpis": kpis, "funnel": funnel, "trend": trend_rows,
            "status": {k: dict(v) for k, v in status.items()}, "quality": quality, "geography": geography,
            "activity": activity, "districts": districts, "states": states,
            "programs": [{"code": p.code, "name": p.name} for p in progs.values()],
            "filters": {"program": program, "district": district, "state": state, "date_from": iso(date_from), "date_to": iso(date_to)}}


def _summary(a: AuditLog) -> str:
    d = a.detail or {}
    if a.action == "import":
        s = d.get("stats") or {}
        what = d.get("filename") or d.get("mode", "")
        if s:
            return f"Imported {what}: {s.get('new_records', s.get('normalized', 0))} records, {s.get('auto_linked', 0)} linked, {s.get('review', 0)} to review"
        return f"Uploaded {d.get('files', '')} scan(s)" if d.get("mode") == "ocr" else f"Imported {what}"
    if a.action == "send":
        st = d.get("stats") or {}
        return f"Campaign '{d.get('template', '')}' via {d.get('channel', '')}: {st.get('queued', 0)} queued" if st else "Messages re-queued"
    if a.action in ("merge", "unmerge", "unlink"):
        return f"{a.action.title()} beneficiary #{a.entity_id}"
    if a.action in ("review_same", "review_different"):
        return f"Review: candidate #{a.entity_id} marked {'same person' if a.action == 'review_same' else 'different people'}"
    if a.action == "ocr_verify":
        return f"Verified scan #{a.entity_id} ({d.get('records', 0)} records)"
    return a.action.replace("_", " ")


@router.get("/api/dashboard/admin")
def dashboard_admin(
    program: str | None = None,
    district: str | None = None,
    state: str | None = None,
    date_from: date | None = None,
    date_to: date | None = None,
    db: Session = Depends(get_db),
    user: AppUser = Depends(admin_required),
):
    base = dashboard(program=program, district=district, state=state, date_from=date_from, date_to=date_to, db=db, _=user)

    users = list(db.scalars(select(AppUser)))
    users_by_role = dict(Counter(normalize_role(u.role) for u in users))
    total_projects = db.scalar(select(func.count()).select_from(Project)) or 0
    pending_merge_requests = (
        db.scalar(select(func.count()).select_from(MergeRequest).where(MergeRequest.status == "pending")) or 0
    )

    # Deduplicated dropout rate across active beneficiaries (zero double counting of merged profiles)
    active_ben_ids = set(db.scalars(select(Beneficiary.id).where(Beneficiary.status == "active")))
    dropped_bens = set(
        db.scalars(
            select(Enrollment.beneficiary_id)
            .join(Beneficiary, Beneficiary.id == Enrollment.beneficiary_id)
            .where(Beneficiary.status == "active", Enrollment.status == "dropped_out")
            .distinct()
        )
    )
    total_active = len(active_ben_ids)
    dropout_rate = round((100.0 * len(dropped_bens) / total_active), 1) if total_active else 0.0

    # Per-program unique beneficiary funnel (distinct active beneficiaries per program)
    progs = list(db.scalars(select(Program).order_by(Program.stage_order)))
    program_funnel = []
    for p in progs:
        prog_bens = set(
            db.scalars(
                select(Enrollment.beneficiary_id)
                .join(Beneficiary, Beneficiary.id == Enrollment.beneficiary_id)
                .where(Beneficiary.status == "active", Enrollment.program_id == p.id)
                .distinct()
            )
        )
        prog_dropped = set(
            db.scalars(
                select(Enrollment.beneficiary_id)
                .join(Beneficiary, Beneficiary.id == Enrollment.beneficiary_id)
                .where(Beneficiary.status == "active", Enrollment.program_id == p.id, Enrollment.status == "dropped_out")
                .distinct()
            )
        )
        prog_completed = set(
            db.scalars(
                select(Enrollment.beneficiary_id)
                .join(Beneficiary, Beneficiary.id == Enrollment.beneficiary_id)
                .where(Beneficiary.status == "active", Enrollment.program_id == p.id, Enrollment.status == "completed")
                .distinct()
            )
        )
        program_funnel.append(
            {
                "code": p.code,
                "name": p.name,
                "beneficiaries": len(prog_bens),
                "completed": len(prog_completed),
                "dropped_out": len(prog_dropped),
                "dropout_rate": round((100.0 * len(prog_dropped) / len(prog_bens)), 1) if prog_bens else 0.0,
            }
        )

    recent_logs = [
        {
            "id": l.id,
            "actor": l.actor,
            "action": l.action,
            "table_name": l.table_name,
            "record_id": l.record_id,
            "old_value": l.old_value,
            "new_value": l.new_value,
            "created_at": iso(l.created_at),
        }
        for l in db.scalars(select(AppLog).order_by(AppLog.id.desc()).limit(15))
    ]

    return {
        **base,
        "summary": {
            "total_beneficiaries": total_active,
            "total_projects": total_projects,
            "users_by_role": users_by_role,
            "total_users": len(users),
            "pending_merge_requests": pending_merge_requests,
            "pending_review_queue": base["kpis"]["review_queue"],
            "dropout_rate": dropout_rate,
            "dropped_out_beneficiaries": len(dropped_bens),
        },
        "program_funnel": program_funnel,
        "recent_app_logs": recent_logs,
    }


@router.get("/api/dashboard/pm")
def dashboard_pm(db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    pids = accessible_project_ids(db, user)
    proj_stmt = select(Project).order_by(Project.id.desc())
    if pids is not None:
        proj_stmt = proj_stmt.where(Project.id.in_(pids)) if pids else proj_stmt.where(Project.id == -1)
    projects = list(db.scalars(proj_stmt))
    progs = {p.id: p for p in db.scalars(select(Program))}
    users = {u.id: u for u in db.scalars(select(AppUser))}
    proj_ids = {p.id for p in projects}

    # All enrollments in managed projects belonging to active beneficiaries (prevents double counting merged profiles)
    enrs = (
        list(
            db.scalars(
                select(Enrollment)
                .join(Beneficiary, Beneficiary.id == Enrollment.beneficiary_id)
                .where(Enrollment.project_id.in_(proj_ids), Beneficiary.status == "active")
            )
        )
        if proj_ids
        else []
    )
    managed_ben_ids = {e.beneficiary_id for e in enrs}

    # Per-project funnel (distinct beneficiaries per status)
    funnel_per_project = []
    project_cards = []
    for p in projects:
        p_enrs = [e for e in enrs if e.project_id == p.id]
        total_b = len({e.beneficiary_id for e in p_enrs})
        active_b = len({e.beneficiary_id for e in p_enrs if e.status == "active"})
        comp_b = len({e.beneficiary_id for e in p_enrs if e.status == "completed"})
        drop_b = len({e.beneficiary_id for e in p_enrs if e.status == "dropped_out"})
        prog = progs.get(p.program_id)
        project_cards.append(
            {
                "id": p.id,
                "name": p.name,
                "program_code": prog.code if prog else None,
                "program_name": prog.name if prog else None,
                "centre": p.centre,
                "cohort": p.cohort,
                "status": p.status,
                "beneficiaries": total_b,
            }
        )
        funnel_per_project.append(
            {
                "project_id": p.id,
                "project_name": p.name,
                "program_code": prog.code if prog else None,
                "total_beneficiaries": total_b,
                "active": active_b,
                "completed": comp_b,
                "dropped_out": drop_b,
                "dropout_rate": round(100.0 * drop_b / total_b, 1) if total_b else 0.0,
            }
        )

    # Pending merge requests scoped to managed projects
    pending_mrs = []
    for mr in db.scalars(select(MergeRequest).where(MergeRequest.status == "pending").order_by(MergeRequest.id.desc())):
        if normalize_role(user.role) == "admin" or mr.primary_beneficiary_id in managed_ben_ids or mr.duplicate_beneficiary_id in managed_ben_ids:
            p_ben = db.get(Beneficiary, mr.primary_beneficiary_id)
            d_ben = db.get(Beneficiary, mr.duplicate_beneficiary_id)
            pending_mrs.append(
                {
                    "id": mr.id,
                    "match_score": mr.match_score,
                    "reason": mr.reason,
                    "created_at": iso(mr.created_at),
                    "primary_name": p_ben.full_name if p_ben else "",
                    "primary_id": mr.primary_beneficiary_id,
                    "duplicate_name": d_ben.full_name if d_ben else "",
                    "duplicate_id": mr.duplicate_beneficiary_id,
                }
            )

    # Dropout alerts
    dropout_alerts = []
    proj_map = {p.id: p for p in projects}
    for e in enrs:
        if e.status == "dropped_out":
            b = db.get(Beneficiary, e.beneficiary_id)
            if b:
                dropout_alerts.append(
                    {
                        "beneficiary_id": b.id,
                        "nirmaan_id": b.nirmaan_id,
                        "full_name": b.full_name,
                        "project_id": e.project_id,
                        "project_name": proj_map[e.project_id].name if e.project_id in proj_map else e.project_name,
                        "exit_date": iso(e.end_date or e.exit_date),
                    }
                )

    # Eligibility alerts for next program
    eligibility_alerts = []
    if managed_ben_ids:
        suggs = db.scalars(
            select(NextStageSuggestion)
            .where(
                NextStageSuggestion.beneficiary_id.in_(managed_ben_ids),
                NextStageSuggestion.status.in_(["open", "contacted"]),
            )
            .order_by(NextStageSuggestion.id.desc())
            .limit(25)
        )
        for s in suggs:
            b = db.get(Beneficiary, s.beneficiary_id)
            if b and b.status == "active":
                eligibility_alerts.append(
                    {
                        "id": s.id,
                        "beneficiary_id": b.id,
                        "nirmaan_id": b.nirmaan_id,
                        "full_name": b.full_name,
                        "to_program": progs[s.to_program_id].code if s.to_program_id in progs else "",
                        "to_program_name": progs[s.to_program_id].name if s.to_program_id in progs else "",
                        "reasons": s.reasons,
                        "status": s.status,
                    }
                )

    # Assigned field operators
    assigns = (
        list(
            db.scalars(
                select(ProjectAssignment).where(
                    ProjectAssignment.project_id.in_(proj_ids), ProjectAssignment.role == "field_operator"
                )
            )
        )
        if proj_ids
        else []
    )
    field_ops = []
    seen_fo = set()
    for a in assigns:
        u = users.get(a.user_id)
        if u and (u.id, a.project_id) not in seen_fo:
            seen_fo.add((u.id, a.project_id))
            field_ops.append(
                {
                    "user_id": u.id,
                    "name": u.name or u.email.split("@")[0],
                    "email": u.email,
                    "project_id": a.project_id,
                    "project_name": proj_map[a.project_id].name if a.project_id in proj_map else "",
                }
            )

    week_ago = utcnow() - timedelta(days=7)
    added_this_week = (
        db.scalar(
            select(func.count(func.distinct(Beneficiary.id)))
            .where(Beneficiary.id.in_(managed_ben_ids), Beneficiary.status == "active", Beneficiary.created_at >= week_ago)
        )
        if managed_ben_ids
        else 0
    )

    return {
        "kpis": {
            "managed_projects": len(projects),
            "total_beneficiaries": len(managed_ben_ids),
            "pending_merge_approvals": len(pending_mrs),
            "dropout_alerts": len(dropout_alerts),
            "eligibility_alerts": len(eligibility_alerts),
            "assigned_field_operators": len({f["user_id"] for f in field_ops}),
            "beneficiaries_added_this_week": added_this_week or 0,
        },
        "projects": project_cards,
        "pending_merge_approvals": pending_mrs,
        "funnel_per_project": funnel_per_project,
        "dropout_alerts": dropout_alerts[:25],
        "eligibility_alerts": eligibility_alerts,
        "assigned_field_operators": field_ops,
    }


@router.get("/api/dashboard/field")
def dashboard_field(db: Session = Depends(get_db), user: AppUser = Depends(field_or_admin_required)):
    pids = accessible_project_ids(db, user)
    proj_stmt = select(Project).order_by(Project.id.desc())
    if pids is not None:
        proj_stmt = proj_stmt.where(Project.id.in_(pids)) if pids else proj_stmt.where(Project.id == -1)
    projects = list(db.scalars(proj_stmt))
    progs = {p.id: p for p in db.scalars(select(Program))}
    proj_ids = {p.id for p in projects}

    assigned_projects = [
        {
            "id": p.id,
            "name": p.name,
            "program_code": progs[p.program_id].code if p.program_id in progs else None,
            "program_name": progs[p.program_id].name if p.program_id in progs else None,
            "centre": p.centre,
            "cohort": p.cohort,
            "status": p.status,
        }
        for p in projects
    ]

    ben_ids = accessible_beneficiary_ids(db, user)
    if ben_ids is None:
        bens = list(db.scalars(select(Beneficiary).where(Beneficiary.status == "active").order_by(Beneficiary.id.desc())))
    elif ben_ids:
        bens = list(
            db.scalars(
                select(Beneficiary)
                .where(Beneficiary.id.in_(ben_ids), Beneficiary.status == "active")
                .order_by(Beneficiary.id.desc())
            )
        )
    else:
        bens = []

    today_start = datetime.combine(date.today(), datetime.min.time())
    entered_today = [
        {"id": b.id, "nirmaan_id": b.nirmaan_id, "full_name": b.full_name, "phone": b.primary_phone, "created_at": iso(b.created_at)}
        for b in bens
        if b.created_at and b.created_at >= today_start
    ]
    incomplete_profiles = [
        {
            "id": b.id,
            "nirmaan_id": b.nirmaan_id,
            "full_name": b.full_name,
            "missing": [
                f
                for f, val in (("phone", b.primary_phone), ("dob", b.dob), ("gender", b.gender))
                if not val
            ],
        }
        for b in bens
        if not b.primary_phone or not b.dob or not b.gender
    ]

    active_ids = [b.id for b in bens]
    pending_mr_bens = set()
    if active_ids:
        for mr in db.scalars(
            select(MergeRequest).where(
                MergeRequest.status == "pending",
                (MergeRequest.primary_beneficiary_id.in_(active_ids))
                | (MergeRequest.duplicate_beneficiary_id.in_(active_ids)),
            )
        ):
            pending_mr_bens.add(mr.duplicate_beneficiary_id)

    pending_entries = [
        {
            "id": b.id,
            "nirmaan_id": b.nirmaan_id,
            "full_name": b.full_name,
            "reason": "Pending duplicate check by Project Manager"
            if b.id in pending_mr_bens
            else "Incomplete profile fields",
        }
        for b in bens
        if b.id in pending_mr_bens or not b.primary_phone or not b.dob
    ]

    return {
        "kpis": {
            "assigned_projects": len(assigned_projects),
            "total_beneficiaries": len(bens),
            "entered_today": len(entered_today),
            "incomplete_profiles": len(incomplete_profiles),
            "pending_entries": len(pending_entries),
        },
        "assigned_projects": assigned_projects,
        "entered_today": entered_today[:20],
        "incomplete_profiles": incomplete_profiles[:20],
        "pending_entries": pending_entries[:20],
        "recent_beneficiaries": [
            {
                "id": b.id,
                "nirmaan_id": b.nirmaan_id,
                "full_name": b.full_name,
                "gender": b.gender,
                "dob": iso(b.dob),
                "phone": b.primary_phone,
                "district": b.district,
                "state": b.state,
            }
            for b in bens[:25]
        ],
    }
