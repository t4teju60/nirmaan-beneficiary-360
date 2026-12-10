"""Ingestion pipeline shared by every input mode: map -> normalize -> stage (idempotent) -> match."""
from __future__ import annotations

import hashlib
import json
import logging
from datetime import date
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..audit import audit
from ..config import get_settings
from ..matching.engine import process_batch
from ..models import IngestionJob, Portal, Program, SourceRecord, utcnow
from ..normalize.record import json_safe, mask_aadhaar_raw, normalize_record
from ..worker import enqueue, handler
from .spreadsheet import apply_mapping, parse_table

log = logging.getLogger("ingest")
COMMIT_EVERY = 250


def scrub(mapped: dict) -> dict:
    """Raw values as stored in source_record.raw_json: JSON-safe, Aadhaar masked."""
    out = {k: json_safe(v) for k, v in mapped.items() if not k.startswith("_")}
    if "aadhaar" in out:
        out["aadhaar"] = mask_aadhaar_raw(out["aadhaar"])
    return out


def content_hash(raw: dict) -> str:
    return hashlib.sha256(json.dumps(raw, sort_keys=True, default=str).encode()).hexdigest()


def program_code_for(db: Session, portal: Portal) -> str | None:
    p = db.scalars(select(Program).where(Program.portal_id == portal.id)).first()
    return p.code if p else None


def stage_rows(db: Session, job: IngestionJob, portal: Portal, rows: list[dict], mode: str,
               source_mode: str | None = None) -> list[int]:
    """Normalize and insert rows (canonical field dicts, optional `_row`). Returns new source_record ids."""
    stats = job.stats or {}
    stats.setdefault("rows_read", 0)
    for k in ("normalized", "errors", "duplicates_skipped", "warnings"):
        stats.setdefault(k, 0)
    errors = list(job.errors or [])
    prog = program_code_for(db, portal)
    received = date.today()
    new_ids: list[int] = []
    seen_in_batch: set[tuple] = set()
    for i, row in enumerate(rows):
        stats["rows_read"] += 1
        rownum = row.get("_row", i + 1)
        res = normalize_record(row, prog, received)
        raw = scrub(row)
        if res["errors"]:
            stats["errors"] += 1
            errors.append({"row": rownum, "portal_record_id": raw.get("portal_record_id"),
                           "errors": res["errors"], "warnings": res["warnings"], "raw": raw})
            continue
        n = res["normalized"]
        if res["warnings"]:
            stats["warnings"] += 1
        h = content_hash(raw)
        key = (portal.id, n["portal_record_id"], h)
        if key in seen_in_batch or db.scalars(select(SourceRecord.id).where(
                SourceRecord.portal_id == portal.id, SourceRecord.portal_record_id == n["portal_record_id"],
                SourceRecord.content_hash == h)).first():
            stats["duplicates_skipped"] += 1
            continue
        seen_in_batch.add(key)
        r = SourceRecord(ingestion_job_id=job.id, portal_id=portal.id, portal_record_id=n["portal_record_id"],
                         content_hash=h, name_key=n["name"]["sorted_key"][:256], source_mode=source_mode or mode, raw_json=raw, normalized_json=n,
                         match_status="unmatched", confidence_note=";".join(res["warnings"])[:2000] or None)
        db.add(r)
        db.flush()
        new_ids.append(r.id)
        stats["normalized"] += 1
        if stats["rows_read"] % COMMIT_EVERY == 0:
            job.stats = dict(stats)
            db.commit()
    job.stats = dict(stats)
    job.errors = errors
    return new_ids


def run_pipeline(db: Session, job: IngestionJob, portal: Portal, rows: list[dict], mode: str,
                 source_mode: str | None = None, refresh: bool = True) -> dict:
    job.status = "running"
    job.stats = {**(job.stats or {}), "phase": "normalizing", "rows_total": len(rows)}
    db.commit()
    new_ids = stage_rows(db, job, portal, rows, mode, source_mode)
    job.stats = {**job.stats, "phase": "matching"}
    db.commit()

    def progress(p):
        job.stats = {**job.stats, **{f"match_{k}": v for k, v in p.items()}}
        db.commit()

    mstats = process_batch(db, new_ids, progress=progress)
    job.stats = {**job.stats, **mstats, "phase": "done", "new_records": len(new_ids)}
    job.status = "done"
    job.finished_at = utcnow()
    audit(db, job.created_by, "import", "ingestion_job", job.id,
          {"mode": mode, "portal": portal.code, "filename": job.filename, "stats": job.stats})
    if refresh and new_ids:
        enqueue(db, "refresh_suggestions", {"reason": f"ingestion_job:{job.id}"})
    db.commit()
    return job.stats


def upload_path(token: str) -> Path:
    d = Path(get_settings().upload_dir) / "spreadsheets"
    d.mkdir(parents=True, exist_ok=True)
    return d / token


@handler("ingest_spreadsheet")
def _run_spreadsheet_job(db: Session, payload: dict) -> None:
    job = db.get(IngestionJob, payload["ingestion_job_id"])
    portal = db.get(Portal, job.portal_id)
    try:
        data = upload_path(job.payload["upload_token"]).read_bytes()
        table = parse_table(data, job.filename)
        mapping = job.payload["mapping"]
        rows = []
        for r in table["rows"]:
            m = apply_mapping(r, mapping)
            m["_row"] = r["_row"]
            rows.append(m)
        job.stats = {"skipped_rows": len(table["skipped"])}
        run_pipeline(db, job, portal, rows, "spreadsheet")
    except Exception as e:
        db.rollback()
        job = db.get(IngestionJob, payload["ingestion_job_id"])
        job.status = "failed"
        job.stats = {**(job.stats or {}), "phase": "failed", "error": str(e)[:500]}
        job.finished_at = utcnow()
        db.commit()
        raise
