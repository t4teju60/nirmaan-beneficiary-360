"""Ingestion endpoints: spreadsheet preview/commit, manual entry (+ live duplicate hints), portal API push, jobs."""
from __future__ import annotations

import csv
import io
import json
import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import StreamingResponse
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..ingest.pipeline import program_code_for, run_pipeline, scrub, upload_path
from ..ingest.spreadsheet import apply_mapping, parse_table, suggest_mapping
from ..matching.engine import preview_matches
from ..matching.merge_requests import create_beneficiary_for_project
from ..models import AppUser, ColumnMapping, IngestionJob, Portal
from ..normalize.contact import mask_phone
from ..normalize.record import CANONICAL_FIELDS, mask_aadhaar_raw, normalize_record
from ..security import (
    current_user,
    normalize_role,
    pm_or_admin_required,
    portal_from_api_key,
    require_project_access,
)
from ..worker import enqueue
from .common import Page, iso, paginate

router = APIRouter(tags=["ingest"])
ALLOWED_SHEETS = {".csv", ".xlsx", ".xlsm", ".txt"}


def _portal(db: Session, code: str) -> Portal:
    p = db.scalars(select(Portal).where(Portal.code == code.upper())).one_or_none()
    if p is None:
        raise HTTPException(404, f"unknown portal {code}")
    return p


async def _read_upload(f: UploadFile, allowed: set[str]) -> bytes:
    ext = Path(f.filename or "").suffix.lower()
    if ext not in allowed:
        raise HTTPException(415, f"file type {ext or '?'} not allowed; expected one of {sorted(allowed)}")
    limit = get_settings().max_upload_mb * 1024 * 1024
    data = await f.read(limit + 1)
    if len(data) > limit:
        raise HTTPException(413, f"file larger than {get_settings().max_upload_mb} MB")
    return data


@router.get("/api/portals")
def list_portals(db: Session = Depends(get_db), _: AppUser = Depends(current_user)):
    return [{"id": p.id, "code": p.code, "name": p.name, "id_prefix": p.id_prefix, "field_schema": p.field_schema}
            for p in db.scalars(select(Portal).order_by(Portal.id))]


@router.get("/api/canonical-fields")
def canonical_fields(_: AppUser = Depends(current_user)):
    return CANONICAL_FIELDS


def _preview_rows(rows: list[dict], mapping: dict, prog: str | None, limit: int = 20) -> tuple[list, dict]:
    preview, totals = [], {"rows": len(rows), "with_errors": 0, "with_warnings": 0, "warning_counts": {}}
    for i, r in enumerate(rows):
        res = normalize_record(apply_mapping(r, mapping), prog)
        if res["errors"]:
            totals["with_errors"] += 1
        if res["warnings"]:
            totals["with_warnings"] += 1
        for w in res["warnings"] + res["errors"]:
            totals["warning_counts"][w] = totals["warning_counts"].get(w, 0) + 1
        if i < limit:
            n = res["normalized"]
            preview.append({
                "row": r.get("_row"),
                "raw": {k: (mask_aadhaar_raw(v) if mapping.get(k) == "aadhaar" else iso(v))
                        for k, v in r.items() if not k.startswith("_")},
                "normalized": {
                    "portal_record_id": n["portal_record_id"], "full_name": n["name"]["display"], "dob": n["dob"],
                    "dob_precision": n["dob_precision"], "gender": n["gender"],
                    "guardian": (n["guardian"] or {}).get("display"),
                    "phones": [mask_phone(p["value"]) for p in n["phones"]], "email": n["email"],
                    "village": (n["village"] or {}).get("display"), "district": n["district"], "state": n.get("state"),
                    "education": n["education"]["label"], "status": n["enrollment"]["status"],
                    "aadhaar_last4": (n["aadhaar"] or {}).get("last4"),
                },
                "warnings": res["warnings"], "errors": res["errors"],
            })
    return preview, totals


@router.post("/api/ingest/spreadsheet/preview")
async def spreadsheet_preview(
    file: UploadFile | None = File(None),
    portal_code: str = Form(...),
    upload_token: str | None = Form(None),
    mapping: str | None = Form(None),
    db: Session = Depends(get_db),
    user: AppUser = Depends(pm_or_admin_required),
):
    portal = _portal(db, portal_code)
    if file is not None:
        data = await _read_upload(file, ALLOWED_SHEETS)
        upload_token = secrets.token_hex(16) + Path(file.filename).suffix.lower()
        upload_path(upload_token).write_bytes(data)
        filename = file.filename
    elif upload_token:
        if "/" in upload_token or ".." in upload_token:
            raise HTTPException(400, "bad token")
        p = upload_path(upload_token)
        if not p.exists():
            raise HTTPException(404, "upload expired")
        data, filename = p.read_bytes(), upload_token
    else:
        raise HTTPException(400, "file or upload_token required")
    try:
        table = parse_table(data, filename)
    except Exception as e:  # noqa: BLE001
        raise HTTPException(422, f"could not read spreadsheet: {e}") from e
    suggested = suggest_mapping(table["headers"])
    saved = [{"id": m.id, "name": m.name, "mapping": m.mapping_json}
             for m in db.scalars(select(ColumnMapping).where(ColumnMapping.portal_id == portal.id).order_by(ColumnMapping.id.desc()))]
    # a saved mapping that covers this file wins ("repeat uploads are one click")
    chosen, chosen_from = suggested, "suggested"
    hs = set(table["headers"])
    for m in saved:
        if hs and len(hs & set(m["mapping"])) >= 0.8 * len(hs):
            chosen, chosen_from = {h: m["mapping"].get(h) for h in table["headers"]}, f"saved:{m['name']}"
            break
    if mapping:
        chosen, chosen_from = json.loads(mapping), "custom"
    preview, totals = _preview_rows(table["rows"], chosen, program_code_for(db, portal))
    return {
        "upload_token": upload_token, "filename": filename if file is None else file.filename,
        "headers": table["headers"], "header_row": table["header_row"], "skipped_rows": table["skipped"],
        "suggested_mapping": suggested, "mapping": chosen, "mapping_source": chosen_from, "saved_mappings": saved,
        "preview": preview, "totals": totals, "canonical_fields": CANONICAL_FIELDS,
    }


class CommitIn(BaseModel):
    upload_token: str
    portal_code: str
    mapping: dict[str, str | None]
    filename: str | None = None
    save_mapping_name: str | None = None


@router.post("/api/ingest/spreadsheet/commit")
def spreadsheet_commit(body: CommitIn, db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    portal = _portal(db, body.portal_code)
    if "/" in body.upload_token or ".." in body.upload_token or not upload_path(body.upload_token).exists():
        raise HTTPException(404, "upload not found; preview again")
    if "portal_record_id" not in body.mapping.values() or "full_name" not in body.mapping.values():
        raise HTTPException(422, "mapping must include portal_record_id and full_name")
    if body.save_mapping_name:
        db.add(ColumnMapping(portal_id=portal.id, name=body.save_mapping_name, mapping_json=body.mapping))
    job = IngestionJob(mode="spreadsheet", portal_id=portal.id, filename=body.filename or body.upload_token,
                       status="queued", stats={"phase": "queued"}, created_by=user.id,
                       payload={"upload_token": body.upload_token, "mapping": body.mapping})
    db.add(job)
    db.flush()
    enqueue(db, "ingest_spreadsheet", {"ingestion_job_id": job.id})
    db.commit()
    return {"job_id": job.id}


class ManualIn(BaseModel):
    portal_code: str = "SCHOOL"
    project_id: int | None = None
    fields: dict = Field(default_factory=dict)


@router.post("/api/ingest/manual/check")
def manual_check(body: ManualIn, db: Session = Depends(get_db), user: AppUser = Depends(current_user)):
    """Live 'possible existing person' panel: the matcher in read-only mode."""
    if body.project_id is not None:
        require_project_access(db, user, body.project_id, manage=False)
    portal = _portal(db, body.portal_code)
    f = dict(body.fields)
    f.setdefault("portal_record_id", "PREVIEW")
    res = normalize_record(f, program_code_for(db, portal))
    n = res["normalized"]
    if not n["name"]["clean"] and not n["phones"] and not n["email"]:
        return {"matches": [], "warnings": res["warnings"]}
    n["portal_record_id"] = None  # never match on a placeholder ID
    return {"matches": preview_matches(db, n, portal.code), "warnings": res["warnings"], "errors": res["errors"]}


@router.post("/api/ingest/manual")
def manual_entry(body: ManualIn, db: Session = Depends(get_db), user: AppUser = Depends(current_user)):
    if body.project_id is not None or normalize_role(user.role) == "field_operator":
        if body.project_id is None:
            raise HTTPException(403, "Field Operators must enter beneficiaries into an assigned project")
        proj = require_project_access(db, user, body.project_id, manage=False)
        fields = dict(body.fields)
        fields.setdefault("source_db", body.portal_code.lower() if body.portal_code else f"project_{proj.id}")
        if fields.get("portal_record_id") and not fields.get("source_id"):
            fields["source_id"] = fields["portal_record_id"]
        try:
            out = create_beneficiary_for_project(db, user, proj, fields)
        except ValueError as e:
            raise HTTPException(422, str(e)) from e
        db.commit()
        b = out["beneficiary"]
        return {
            "job_id": None,
            "stats": {"new_master": 0 if out["existing_via_identity_link"] else 1, "merge_requests": len(out["merge_requests"])},
            "beneficiary_id": b.id,
            "match_status": "linked_existing" if out["existing_via_identity_link"] else ("pending_review" if out["merge_requests"] else "new_master"),
            "merge_requests_created": [m.id for m in out["merge_requests"]],
            "warnings": [],
        }

    portal = _portal(db, body.portal_code)
    f = dict(body.fields)
    if not f.get("portal_record_id"):
        f["portal_record_id"] = f"MAN-{secrets.token_hex(4).upper()}"
    res = normalize_record(f, program_code_for(db, portal))
    if res["errors"]:
        raise HTTPException(422, {"errors": res["errors"], "warnings": res["warnings"]})
    job = IngestionJob(mode="manual", portal_id=portal.id, filename=None, status="queued", created_by=user.id, stats={})
    db.add(job)
    db.flush()
    stats = run_pipeline(db, job, portal, [f], "manual")
    from ..models import SourceRecord

    rec = db.scalars(select(SourceRecord).where(SourceRecord.ingestion_job_id == job.id)).first()
    return {"job_id": job.id, "stats": stats, "beneficiary_id": rec.master_id if rec else None,
            "match_status": rec.match_status if rec else None, "warnings": res["warnings"]}


@router.post("/api/ingest/{portal_code}/records")
def api_push(portal_code: str, records: list[dict], db: Session = Depends(get_db),
             portal: Portal = Depends(portal_from_api_key)):
    """Portal API push (X-API-Key). Accepts canonical field names or the portal's own column labels."""
    if len(records) > 5000:
        raise HTTPException(413, "at most 5000 records per call")
    labels = {f["label"]: f["name"] for f in (portal.field_schema or {}).get("fields", [])}
    rows = []
    for r in records:
        rows.append({labels.get(k, k): v for k, v in r.items() if labels.get(k, k) in CANONICAL_FIELDS})
    job = IngestionJob(mode="api", portal_id=portal.id, filename=None, status="queued", stats={})
    db.add(job)
    db.flush()
    stats = run_pipeline(db, job, portal, rows, "api")
    return {"job_id": job.id, "stats": stats, "errors": job.errors[:50]}


def _job_out(j: IngestionJob) -> dict:
    return {"id": j.id, "mode": j.mode, "portal": j.portal.code if j.portal else None, "filename": j.filename,
            "status": j.status, "stats": j.stats, "error_count": len(j.errors or []), "created_at": iso(j.created_at),
            "finished_at": iso(j.finished_at)}


@router.get("/api/ingestion-jobs")
def list_jobs(page: Page = Depends(), mode: str | None = None, db: Session = Depends(get_db),
              _: AppUser = Depends(pm_or_admin_required)):
    stmt = select(IngestionJob).order_by(IngestionJob.id.desc())
    if mode:
        stmt = stmt.where(IngestionJob.mode == mode)
    return paginate(db, stmt, page, _job_out)


@router.get("/api/ingestion-jobs/{job_id}")
def get_job(job_id: int, db: Session = Depends(get_db), _: AppUser = Depends(pm_or_admin_required)):
    j = db.get(IngestionJob, job_id)
    if j is None:
        raise HTTPException(404)
    out = _job_out(j)
    out["errors_sample"] = (j.errors or [])[:20]
    return out


@router.get("/api/ingestion-jobs/{job_id}/errors.csv")
def job_errors(job_id: int, db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    j = db.get(IngestionJob, job_id)
    if j is None:
        raise HTTPException(404)
    buf = io.StringIO()
    raw_keys = sorted({k for e in (j.errors or []) for k in (e.get("raw") or {})})
    w = csv.writer(buf)
    w.writerow(["row", "portal_record_id", "errors", "warnings"] + raw_keys)
    for e in j.errors or []:
        w.writerow([e.get("row"), e.get("portal_record_id"), ";".join(e.get("errors", [])), ";".join(e.get("warnings", []))]
                   + [(e.get("raw") or {}).get(k, "") for k in raw_keys])
    audit(db, user.id, "export", "ingestion_job_errors", job_id, {"rows": len(j.errors or [])})
    db.commit()
    return StreamingResponse(iter([buf.getvalue()]), media_type="text/csv",
                             headers={"Content-Disposition": f"attachment; filename=job_{job_id}_errors.csv"})
