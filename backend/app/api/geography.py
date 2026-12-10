"""Geographical Analysis & Planning API backed by `state_aliases` and `geo_state_program_agg`."""
from __future__ import annotations

from collections import defaultdict
from datetime import date, timedelta

from fastapi import APIRouter, Depends
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from ..config import as_of
from ..db import get_db
from ..geo_view import ensure_geo_view
from ..models import AppUser, StateAlias
from ..normalize.places import DISTRICTS, STATE_DISTRICTS, normalize_state
from ..security import current_user

router = APIRouter(prefix="/api/geo", tags=["geography"])

PROGRAM_KEY_MAP = {
    "SA": "school_adoption",
    "SD": "skill_development",
    "IH": "impact_hiring",
}
PROGRAM_INPUT_MAP = {
    "SA": "SA",
    "SCHOOL": "SA",
    "SCHOOL_ADOPTION": "SA",
    "SCHOOL ADOPTION": "SA",
    "SD": "SD",
    "SKILLS": "SD",
    "SKILL_DEVELOPMENT": "SD",
    "SKILL DEVELOPMENT": "SD",
    "IH": "IH",
    "HIRING": "IH",
    "IMPACT_HIRING": "IH",
    "IMPACT HIRING": "IH",
}
TIME_RANGES = {"all", "12m", "6m", "3m"}


def _norm_program(program: str | None) -> str | None:
    if not program:
        return None
    key = program.strip().upper()
    if key in ("", "ALL"):
        return None
    return PROGRAM_INPUT_MAP.get(key, key)


def _cutoff_date(time_range: str | None) -> date | None:
    tr = (time_range or "all").strip().lower()
    if tr not in TIME_RANGES or tr == "all":
        return None
    days = {"12m": 365, "6m": 180, "3m": 90}[tr]
    return as_of() - timedelta(days=days)


def _known_districts_for(state_name: str) -> list[str]:
    if state_name == "Karnataka":
        return sorted(DISTRICTS.keys())
    if state_name in STATE_DISTRICTS:
        return sorted(STATE_DISTRICTS[state_name].keys())
    return []


def _alias_map(db: Session) -> dict[str, str]:
    rows = db.execute(select(StateAlias.alias, StateAlias.canonical_state)).all()
    return {a: c for a, c in rows}


def _resolve_state(db: Session, raw: str | None, aliases: dict[str, str] | None = None) -> str:
    if not raw or not raw.strip():
        return ""
    cleaned = raw.strip()
    if cleaned.lower() == "india":
        return "India"
    amap = aliases if aliases is not None else _alias_map(db)
    low = cleaned.lower()
    if low in amap:
        return amap[low]
    norm = normalize_state(cleaned)
    if norm:
        if norm.lower() in amap:
            return amap[norm.lower()]
        return norm
    return cleaned.title()


def _school_expr(db: Session) -> str:
    is_pg = db.get_bind().dialect.name == "postgresql"
    return "(e.program_data->>'school_name')" if is_pg else "json_extract(e.program_data, '$.school_name')"


def _query_base_enrollments(
    db: Session,
    prog_code: str | None,
    cutoff: date | None,
    target_state: str | None = None,
) -> list[dict]:
    """Read enrollments with canonical beneficiary resolution (identity_links + merged_into_id + state_aliases)."""
    school_expr = _school_expr(db)
    clauses = [
        "cb.status = 'active'",
        "NULLIF(TRIM(COALESCE(sa.canonical_state, cb.state, '')), '') IS NOT NULL",
    ]
    params: dict = {}
    if prog_code:
        clauses.append("p.code = :prog_code")
        params["prog_code"] = prog_code
    if cutoff is not None:
        clauses.append("COALESCE(e.start_date, DATE(e.created_at)) >= :cutoff")
        params["cutoff"] = cutoff.isoformat()
    if target_state and target_state != "India":
        clauses.append("COALESCE(sa.canonical_state, NULLIF(TRIM(cb.state), '')) = :target_state")
        params["target_state"] = target_state

    sql = f"""
    SELECT
        cb.id AS ben_id,
        COALESCE(sa.canonical_state, NULLIF(TRIM(cb.state), '')) AS state,
        NULLIF(TRIM(cb.district), '') AS district,
        p.code AS program_code,
        p.name AS program_name,
        e.id AS enrollment_id,
        e.status AS enrollment_status,
        pr.id AS project_id,
        pr.name AS project_title,
        pr.centre AS project_centre,
        pr.cohort AS project_cohort,
        pr.status AS project_status,
        NULLIF(TRIM(e.project_name), '') AS enrollment_project_name,
        NULLIF(TRIM({school_expr}), '') AS school_name,
        CASE
            WHEN COALESCE(ms.cnt, 0) > COALESCE(ev.cnt, 0) THEN COALESCE(ms.cnt, 0)
            ELSE COALESCE(ev.cnt, 0)
        END AS completed_milestones,
        CASE
            WHEN e.status = 'completed' OR COALESCE(ms.cnt, 0) > 0 OR COALESCE(ev.cnt, 0) > 0 THEN 1
            ELSE 0
        END AS is_completed
    FROM enrollment e
    JOIN program p ON p.id = e.program_id
    LEFT JOIN identity_links il
        ON il.source_db = e.source_db AND il.source_id = e.source_id
    JOIN beneficiary b ON b.id = e.beneficiary_id
    JOIN beneficiary cb ON cb.id = COALESCE(il.canonical_beneficiary_id, b.merged_into_id, b.id)
    LEFT JOIN state_aliases sa ON sa.alias = LOWER(TRIM(COALESCE(cb.state, '')))
    LEFT JOIN projects pr ON pr.id = e.project_id
    LEFT JOIN (
        SELECT enrollment_id, COUNT(*) AS cnt
        FROM milestones
        WHERE event_type IN ('completed', 'certified', 'placed')
        GROUP BY enrollment_id
    ) ms ON ms.enrollment_id = e.id
    LEFT JOIN (
        SELECT enrollment_id, COUNT(*) AS cnt
        FROM event
        WHERE enrollment_id IS NOT NULL AND type IN ('completed', 'certified', 'placed')
        GROUP BY enrollment_id
    ) ev ON ev.enrollment_id = e.id
    WHERE {' AND '.join(clauses)}
    """
    rows = db.execute(text(sql), params).mappings().all()
    return [dict(r) for r in rows]


def _query_view_agg(db: Session, prog_code: str | None, target_state: str | None = None) -> list[dict]:
    """Query the `geo_state_program_agg` SQL view."""
    ensure_geo_view(db)
    clauses = ["1=1"]
    params: dict = {}
    if prog_code:
        clauses.append("program_code = :prog_code")
        params["prog_code"] = prog_code
    if target_state and target_state != "India":
        clauses.append("state = :target_state")
        params["target_state"] = target_state
    sql = f"""
    SELECT state, program_code, program_name, total_beneficiaries, active_projects,
           schools_adopted, milestones_completed, districts_covered
    FROM geo_state_program_agg
    WHERE {' AND '.join(clauses)}
    ORDER BY state, program_code
    """
    return [dict(r) for r in db.execute(text(sql), params).mappings().all()]


def _compute_gaps_and_suggestions(
    state_name: str,
    total_beneficiaries: int,
    districts_covered: int,
    district_rows: list[dict],
    low_milestone_pct: float,
    zero_project_districts: int,
    low_coverage_pct: float,
) -> tuple[list[dict], list[dict]]:
    gaps: list[dict] = []
    if total_beneficiaries == 0:
        gaps.append({
            "title": "No active beneficiaries recorded",
            "detail": f"{state_name} currently has no beneficiary enrollments matching the selected filters.",
            "severity": "high",
            "metric": "low_coverage",
            "value": 100.0,
        })
    if zero_project_districts > 0:
        gaps.append({
            "title": "Districts with zero active projects",
            "detail": f"{zero_project_districts} district(s) lack an active project presence.",
            "severity": "high" if zero_project_districts >= 3 else "medium",
            "metric": "zero_projects",
            "value": zero_project_districts,
        })
    if low_milestone_pct > 25:
        gaps.append({
            "title": "Low milestone completion rate",
            "detail": f"{low_milestone_pct:.1f}% of enrollments have not yet reached a completion milestone.",
            "severity": "high" if low_milestone_pct >= 50 else "medium",
            "metric": "low_milestones",
            "value": low_milestone_pct,
        })
    if low_coverage_pct > 20 and total_beneficiaries > 0:
        gaps.append({
            "title": "District coverage gap",
            "detail": f"{low_coverage_pct:.1f}% of reference districts in {state_name} are uncovered.",
            "severity": "high" if low_coverage_pct >= 60 else "medium",
            "metric": "low_coverage",
            "value": low_coverage_pct,
        })

    suggestions: list[dict] = []
    # 1. Existing covered districts that have 0 active projects
    zero_proj_covered = sorted(
        [d for d in district_rows if d["active_projects"] == 0],
        key=lambda x: -x["beneficiaries"],
    )
    for d in zero_proj_covered[:3]:
        suggestions.append({
            "district": d["district"],
            "reason": f"{d['beneficiaries']} beneficiaries present with 0 active projects",
            "beneficiaries": d["beneficiaries"],
            "active_projects": 0,
        })

    # 2. Known districts in the state with 0 beneficiaries so far
    if state_name != "India":
        covered_names = {d["district"].lower() for d in district_rows if d.get("district")}
        for kd in _known_districts_for(state_name):
            if kd.lower() not in covered_names:
                suggestions.append({
                    "district": kd,
                    "reason": "Uncovered district with 0 projects and 0 beneficiaries",
                    "beneficiaries": 0,
                    "active_projects": 0,
                })
                if len(suggestions) >= 5:
                    break

    # 3. Lowest-covered districts if we still have room
    if len(suggestions) < 5:
        seen = {s["district"] for s in suggestions}
        for d in sorted(district_rows, key=lambda x: (x["beneficiaries"], x["milestones_completed"])):
            if d["district"] not in seen:
                suggestions.append({
                    "district": d["district"],
                    "reason": f"Low reach ({d['beneficiaries']} beneficiaries, {d['milestones_completed']} milestones)",
                    "beneficiaries": d["beneficiaries"],
                    "active_projects": d["active_projects"],
                })
                seen.add(d["district"])
                if len(suggestions) >= 5:
                    break

    return gaps, suggestions[:5]


def _summarize_rows(
    state_name: str,
    rows: list[dict],
    view_rows: list[dict] | None = None,
    include_details: bool = False,
) -> dict:
    # Deduplicated state-level counts across programs
    bens: set[int] = set()
    ben_progs: dict[int, set[str]] = defaultdict(set)
    by_prog_bens: dict[str, set[int]] = {"SA": set(), "SD": set(), "IH": set()}
    districts_set: set[str] = set()
    active_project_keys: set[str] = set()
    schools_set: set[str] = set()
    milestones_completed = 0
    enr_total = 0
    enr_completed = 0

    dist_bens: dict[str, set[int]] = defaultdict(set)
    dist_projs: dict[str, set[str]] = defaultdict(set)
    dist_milestones: dict[str, int] = defaultdict(int)
    projects_meta: dict[str, dict] = {}
    project_bens: dict[str, set[int]] = defaultdict(set)

    for r in rows:
        bid = r["ben_id"]
        pc = r["program_code"]
        bens.add(bid)
        ben_progs[bid].add(pc)
        if pc in by_prog_bens:
            by_prog_bens[pc].add(bid)

        dist = r["district"]
        if dist:
            districts_set.add(dist)
            dist_bens[dist].add(bid)
            dist_milestones[dist] += int(r["completed_milestones"] or 0)

        if r["project_id"] is not None and r["project_status"] == "active":
            pk = f"proj:{r['project_id']}"
            active_project_keys.add(pk)
            if dist:
                dist_projs[dist].add(pk)
            projects_meta[pk] = {
                "name": r["project_title"] or f"Project #{r['project_id']}",
                "program": pc,
                "program_name": r["program_name"],
                "status": r["project_status"],
                "centre": r["project_centre"] or "",
                "cohort": r["project_cohort"] or "",
            }
            project_bens[pk].add(bid)
        elif r["project_id"] is None and r["enrollment_project_name"] and r["enrollment_status"] == "active":
            pk = f"pname:{r['enrollment_project_name']}"
            active_project_keys.add(pk)
            if dist:
                dist_projs[dist].add(pk)
            projects_meta[pk] = {
                "name": r["enrollment_project_name"],
                "program": pc,
                "program_name": r["program_name"],
                "status": "active",
                "centre": dist or "",
                "cohort": r["enrollment_project_name"],
            }
            project_bens[pk].add(bid)

        if pc == "SA" and r["school_name"]:
            schools_set.add(r["school_name"])

        ms_cnt = int(r["completed_milestones"] or 0)
        milestones_completed += ms_cnt
        enr_total += 1
        if r["is_completed"]:
            enr_completed += 1

    # When `view_rows` (from geo_state_program_agg) is supplied, use its per-program counts directly
    if view_rows is not None and state_name != "India":
        by_program = {"school_adoption": 0, "skill_development": 0, "impact_hiring": 0}
        view_schools = 0
        view_milestones = 0
        for vr in view_rows:
            k = PROGRAM_KEY_MAP.get(vr["program_code"])
            if k:
                by_program[k] = int(vr["total_beneficiaries"] or 0)
            view_schools += int(vr["schools_adopted"] or 0)
            view_milestones += int(vr["milestones_completed"] or 0)
        schools_adopted = view_schools
        milestones_completed = view_milestones
    else:
        by_program = {
            "school_adoption": len(by_prog_bens["SA"]),
            "skill_development": len(by_prog_bens["SD"]),
            "impact_hiring": len(by_prog_bens["IH"]),
        }
        schools_adopted = len(schools_set)

    total_beneficiaries = len(bens)
    multi_program = sum(1 for ps in ben_progs.values() if len(ps) >= 2)
    transition_rate = round(100.0 * multi_program / total_beneficiaries, 1) if total_beneficiaries else 0.0
    districts_covered = len(districts_set)
    active_projects = len(active_project_keys)

    district_rows = [
        {
            "district": d,
            "beneficiaries": len(bids),
            "active_projects": len(dist_projs.get(d, set())),
            "milestones_completed": dist_milestones.get(d, 0),
        }
        for d, bids in dist_bens.items()
    ]

    known_dists = _known_districts_for(state_name)
    zero_proj_covered = sum(1 for d in district_rows if d["active_projects"] == 0)
    if known_dists:
        covered_lower = {d.lower() for d in districts_set}
        uncovered_known = sum(1 for kd in known_dists if kd.lower() not in covered_lower)
        zero_project_districts = zero_proj_covered + uncovered_known
        low_coverage_pct = round(100.0 * (1.0 - min(len(covered_lower), len(known_dists)) / len(known_dists)), 1)
    else:
        zero_project_districts = zero_proj_covered
        low_coverage_pct = 100.0 if total_beneficiaries == 0 else 0.0

    low_milestone_pct = round(100.0 * (1.0 - enr_completed / enr_total), 1) if enr_total else 100.0

    out = {
        "state": state_name,
        "total_beneficiaries": total_beneficiaries,
        "by_program": by_program,
        "active_projects": active_projects,
        "schools_adopted": schools_adopted,
        "milestones_completed": milestones_completed,
        "districts_covered": districts_covered,
        "transition_rate": transition_rate,
        "gap_metrics": {
            "zero_project_districts": zero_project_districts,
            "low_milestone_pct": low_milestone_pct,
            "low_coverage_pct": low_coverage_pct,
        },
    }

    if include_details:
        sorted_desc = sorted(district_rows, key=lambda x: (-x["beneficiaries"], x["district"]))
        sorted_asc = sorted(district_rows, key=lambda x: (x["beneficiaries"], x["district"]))
        projects_list = sorted(
            ({**meta, "beneficiaries": len(project_bens[pk])} for pk, meta in projects_meta.items()),
            key=lambda p: (-p["beneficiaries"], p["name"]),
        )
        gaps, suggestions = _compute_gaps_and_suggestions(
            state_name,
            total_beneficiaries,
            districts_covered,
            district_rows,
            low_milestone_pct,
            zero_project_districts,
            low_coverage_pct,
        )
        out.update({
            "has_district_data": districts_covered > 0,
            "top_districts": sorted_desc[:5],
            "bottom_districts": sorted_asc[:5],
            "projects": projects_list,
            "gaps": gaps,
            "suggested_next_districts": suggestions,
        })
    return out


@router.get("/states")
def list_geo_states(
    program: str | None = None,
    time_range: str = "all",
    db: Session = Depends(get_db),
    _: AppUser = Depends(current_user),
):
    prog_code = _norm_program(program)
    cutoff = _cutoff_date(time_range)
    aliases = _alias_map(db)

    view_rows = _query_view_agg(db, prog_code) if cutoff is None else []
    view_by_state: dict[str, list[dict]] = defaultdict(list)
    for vr in view_rows:
        view_by_state[vr["state"]].append(vr)

    base_rows = _query_base_enrollments(db, prog_code, cutoff)
    rows_by_state: dict[str, list[dict]] = defaultdict(list)
    for r in base_rows:
        rows_by_state[r["state"]].append(r)

    all_states = sorted(set(view_by_state) | set(rows_by_state))
    states_out = [
        _summarize_rows(
            st,
            rows_by_state.get(st, []),
            view_rows=view_by_state.get(st) if cutoff is None else None,
            include_details=False,
        )
        for st in all_states
    ]
    states_out.sort(key=lambda s: (-s["total_beneficiaries"], s["state"]))

    india_totals = _summarize_rows("India", base_rows, view_rows=None, include_details=True)
    india_totals["states_covered"] = sum(1 for s in states_out if s["total_beneficiaries"] > 0)

    return {
        "states": states_out,
        "india_totals": india_totals,
        "aliases": aliases,
        "filters": {"program": prog_code, "time_range": time_range},
    }


@router.get("/states/{state}")
def get_geo_state(
    state: str,
    program: str | None = None,
    time_range: str = "all",
    db: Session = Depends(get_db),
    _: AppUser = Depends(current_user),
):
    prog_code = _norm_program(program)
    cutoff = _cutoff_date(time_range)
    aliases = _alias_map(db)
    canonical = _resolve_state(db, state, aliases)

    if canonical == "India":
        base_rows = _query_base_enrollments(db, prog_code, cutoff)
        out = _summarize_rows("India", base_rows, view_rows=None, include_details=True)
        out["states_covered"] = len({r["state"] for r in base_rows if r.get("state")})
        return out

    view_rows = _query_view_agg(db, prog_code, target_state=canonical) if cutoff is None else None
    base_rows = _query_base_enrollments(db, prog_code, cutoff, target_state=canonical)
    return _summarize_rows(canonical, base_rows, view_rows=view_rows, include_details=True)

