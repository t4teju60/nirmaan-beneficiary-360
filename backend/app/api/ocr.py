"""Scanned paper records: upload, list, view image, verify (approve / reject)."""
from __future__ import annotations

import secrets
from pathlib import Path

from fastapi import APIRouter, Depends, File, Form, HTTPException, UploadFile
from fastapi.responses import FileResponse
from pydantic import BaseModel
from sqlalchemy import func, select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..db import get_db
from ..ingest.pipeline import run_pipeline
from ..models import AppUser, IngestionJob, OcrDocument, Portal, SourceRecord, utcnow
from ..ocr.extract import to_canonical
from ..ocr_pipeline import ocr_dir
from ..security import pm_or_admin_required
from ..worker import enqueue
from .common import Page, iso, paginate

router = APIRouter(tags=["ocr"])
MAGIC = {".png": [b"\x89PNG"], ".jpg": [b"\xff\xd8"], ".jpeg": [b"\xff\xd8"], ".pdf": [b"%PDF"]}
PROGRAM_PORTAL = {"SA": "SCHOOL", "SD": "SKILLS", "IH": "HIRING"}


@router.post("/api/ingest/ocr/upload")
async def upload(files: list[UploadFile] = File(...), layout: str = Form("auto"), db: Session = Depends(get_db),
                 user: AppUser = Depends(pm_or_admin_required)):
    if layout not in ("auto", "form", "register"):
        raise HTTPException(422, "layout must be auto, form or register")
    if not files or len(files) > 50:
        raise HTTPException(422, "upload 1-50 files")
    limit = get_settings().max_upload_mb * 1024 * 1024
    saved = []
    for f in files:
        ext = Path(f.filename or "").suffix.lower()
        if ext not in MAGIC:
            raise HTTPException(415, f"{f.filename}: only PNG, JPG or PDF")
        data = await f.read(limit + 1)
        if len(data) > limit:
            raise HTTPException(413, f"{f.filename}: larger than {get_settings().max_upload_mb} MB")
        if not any(data.startswith(m) for m in MAGIC[ext]):
            raise HTTPException(415, f"{f.filename}: content is not a valid {ext[1:].upper()}")
        token = secrets.token_hex(16) + ext
        (ocr_dir() / token).write_bytes(data)
        saved.append({"token": token, "original": Path(f.filename).name, "layout": layout})
    job = IngestionJob(mode="ocr", portal_id=None, filename=", ".join(s["original"] for s in saved)[:250],
                       status="queued", stats={"phase": "queued"}, created_by=user.id, payload={"files": saved})
    db.add(job)
    db.flush()
    enqueue(db, "ocr_process", {"ingestion_job_id": job.id})
    audit(db, user.id, "import", "ingestion_job", job.id, {"mode": "ocr", "files": len(saved)})
    db.commit()
    return {"job_id": job.id, "files": len(saved)}


def _low(doc: OcrDocument) -> int:
    th = get_settings().ocr_confidence_threshold
    return sum(1 for c in doc.field_confidences or [] for k, v in c.items() if v < th and k not in ("gender", "education"))


def _doc_out(d: OcrDocument) -> dict:
    return {"id": d.id, "job_id": d.ingestion_job_id, "original_name": d.original_name, "page_no": d.page_no,
            "layout": d.layout, "status": d.status, "records": len(d.extracted_json or []), "low_confidence_fields": _low(d),
            "created_at": iso(d.created_at), "reviewed_at": iso(d.reviewed_at)}


@router.get("/api/ocr/documents")
def list_docs(page: Page = Depends(), status: str | None = None, db: Session = Depends(get_db),
              _: AppUser = Depends(pm_or_admin_required)):
    stmt = select(OcrDocument).order_by(OcrDocument.id.desc())
    if status:
        stmt = stmt.where(OcrDocument.status == status)
    out = paginate(db, stmt, page, _doc_out)
    out["counts"] = dict(db.execute(select(OcrDocument.status, func.count()).group_by(OcrDocument.status)).all())
    return out


@router.get("/api/ocr/documents/{doc_id}")
def get_doc(doc_id: int, db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    d = db.get(OcrDocument, doc_id)
    if d is None:
        raise HTTPException(404)
    programs = {r.get("program") for r in d.extracted_json or [] if r.get("program")}
    portal = PROGRAM_PORTAL.get(next(iter(programs))) if len(programs) == 1 else None
    linked = []
    if d.status == "verified":
        prefix = f"SCAN-{d.id:05d}-"
        for r in db.scalars(select(SourceRecord).where(SourceRecord.portal_record_id.like(prefix + "%"))):
            linked.append({"portal_record_id": r.portal_record_id, "beneficiary_id": r.master_id, "match_status": r.match_status})
    audit(db, user.id, "view_scan", "ocr_document", d.id, None)
    db.commit()
    return {**_doc_out(d), "extracted": d.extracted_json, "confidences": d.field_confidences, "raw_text": d.raw_text,
            "threshold": get_settings().ocr_confidence_threshold, "suggested_portal": portal, "linked": linked}


@router.get("/api/ocr/documents/{doc_id}/image")
def doc_image(doc_id: int, db: Session = Depends(get_db), _: AppUser = Depends(pm_or_admin_required)):
    d = db.get(OcrDocument, doc_id)
    if d is None:
        raise HTTPException(404)
    p = ocr_dir() / Path(d.file_path).name
    if not p.exists():
        raise HTTPException(404, "image missing")
    return FileResponse(p, media_type="image/png", headers={"Cache-Control": "private, no-store"})


class VerifyIn(BaseModel):
    action: str  # approve | reject
    records: list[dict] = []
    portal_code: str | None = None


@router.post("/api/ocr/{doc_id}/verify")
def verify(doc_id: int, body: VerifyIn, db: Session = Depends(get_db), user: AppUser = Depends(pm_or_admin_required)):
    d = db.get(OcrDocument, doc_id)
    if d is None:
        raise HTTPException(404)
    if d.status != "pending_review":
        raise HTTPException(409, f"document already {d.status}")
    if body.action == "reject":
        d.status, d.reviewed_by, d.reviewed_at = "rejected", user.id, utcnow()
        audit(db, user.id, "ocr_reject", "ocr_document", d.id, None)
        db.commit()
        return {"status": d.status}
    if body.action != "approve":
        raise HTTPException(422, "action must be approve or reject")
    keep = [r for r in body.records if r.get("include", True)]
    if not keep:
        raise HTTPException(422, "no records to approve")
    code = body.portal_code or PROGRAM_PORTAL.get(keep[0].get("program") or "")
    portal = db.scalars(select(Portal).where(Portal.code == (code or "").upper())).one_or_none()
    if portal is None:
        raise HTTPException(422, "choose the portal / program these records belong to")
    rows = []
    for i, r in enumerate(body.records, start=1):
        if not r.get("include", True):
            continue
        f = to_canonical(r)
        if not f.get("full_name"):
            raise HTTPException(422, f"record {i}: name is required")
        f["portal_record_id"] = f"SCAN-{d.id:05d}-{i:02d}"
        f["_row"] = i
        rows.append(f)
    job = IngestionJob(mode="ocr", portal_id=portal.id, filename=f"{d.original_name} (verified)", status="queued",
                       created_by=user.id, stats={})
    db.add(job)
    db.flush()
    d.extracted_json = [{k: v for k, v in r.items() if k != "include"} for r in body.records]
    d.status, d.reviewed_by, d.reviewed_at = "verified", user.id, utcnow()
    audit(db, user.id, "ocr_verify", "ocr_document", d.id, {"records": len(rows), "portal": portal.code})
    stats = run_pipeline(db, job, portal, rows, "ocr", source_mode="ocr")
    recs = db.scalars(select(SourceRecord).where(SourceRecord.ingestion_job_id == job.id)).all()
    return {"status": d.status, "stats": stats,
            "linked": [{"portal_record_id": r.portal_record_id, "beneficiary_id": r.master_id, "match_status": r.match_status}
                       for r in recs]}
