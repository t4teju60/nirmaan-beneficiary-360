"""Load spreadsheet files from disk through the real pipeline (CLI `load-demo`, evaluation, tests)."""
from __future__ import annotations

import logging
from pathlib import Path

from sqlalchemy import select
from sqlalchemy.orm import Session

from ..models import ColumnMapping, IngestionJob, Portal
from .pipeline import run_pipeline
from .spreadsheet import apply_mapping, parse_table, suggest_mapping

log = logging.getLogger("loader")

ALL_FILES = [
    ("school_portal_2022.xlsx", "SCHOOL"),
    ("skills_portal_batchA.xlsx", "SKILLS"),
    ("hiring_portal_2025.xlsx", "HIRING"),
    ("school_portal_2024.csv", "SCHOOL"),
    ("skills_portal_batchB.csv", "SKILLS"),
]
# Held back by `make seed` so the demo can upload them live (docs/DEMO.md step 2)
DEMO_HELD_BACK = {"school_portal_2024.csv", "skills_portal_batchB.csv"}


def choose_mapping(db: Session, portal: Portal, headers: list[str]) -> dict:
    """Saved mapping for the portal if it covers the headers, else an automatic suggestion."""
    hs = set(headers)
    for cm in db.scalars(select(ColumnMapping).where(ColumnMapping.portal_id == portal.id).order_by(ColumnMapping.id.desc())):
        keys = set(cm.mapping_json)
        if hs and len(hs & keys) >= 0.8 * len(hs):
            return {h: cm.mapping_json.get(h) for h in headers}
    return suggest_mapping(headers)


def load_file(db: Session, path: Path, portal_code: str, refresh: bool = False, rows_filter=None) -> IngestionJob:
    portal = db.scalars(select(Portal).where(Portal.code == portal_code)).one()
    table = parse_table(path.read_bytes(), path.name)
    mapping = choose_mapping(db, portal, table["headers"])
    rows = []
    for r in table["rows"]:
        m = apply_mapping(r, mapping)
        m["_row"] = r["_row"]
        rows.append(m)
    if rows_filter:
        rows = rows_filter(rows)
    job = IngestionJob(mode="spreadsheet", portal_id=portal.id, filename=path.name, status="queued",
                       stats={"skipped_rows": len(table["skipped"])}, payload={"mapping": mapping, "source": "cli"})
    db.add(job)
    db.commit()
    run_pipeline(db, job, portal, rows, "spreadsheet", refresh=refresh)
    log.info("%s: %s", path.name, {k: job.stats.get(k) for k in ("rows_read", "normalized", "errors",
                                                                   "duplicates_skipped", "auto_linked", "review",
                                                                   "new_master")})
    return job


def load_directory(db: Session, out_dir: Path, only: list[str] | None = None, demo: bool = False) -> list[IngestionJob]:
    jobs = []
    for name, portal in ALL_FILES:
        if only and name not in only:
            continue
        if demo and not only and name in DEMO_HELD_BACK:
            continue
        p = out_dir / "portals" / name
        if p.exists():
            jobs.append(load_file(db, p, portal))
    return jobs
