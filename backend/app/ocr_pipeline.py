"""OCR ingestion: uploaded scans -> pages -> preprocess -> OCR engine -> field extraction -> ocr_document
(pending human verification). Only verified records become source records (see api/ocr.py)."""
from __future__ import annotations

import hashlib
import io
import logging
from pathlib import Path

from PIL import Image
from sqlalchemy.orm import Session

from .config import get_settings
from .models import IngestionJob, OcrDocument, utcnow
from .ocr.engines import get_engine
from .ocr.extract import extract
from .ocr.preprocess import preprocess
from .worker import handler

log = logging.getLogger("ocr")


def ocr_dir() -> Path:
    d = Path(get_settings().upload_dir) / "ocr"
    d.mkdir(parents=True, exist_ok=True)
    return d


def pages_of(data: bytes, filename: str) -> list[Image.Image]:
    if filename.lower().endswith(".pdf"):
        from pdf2image import convert_from_bytes

        return convert_from_bytes(data, dpi=150)
    img = Image.open(io.BytesIO(data))
    img.load()
    return [img]


def process_file(db: Session, job: IngestionJob, token: str, original: str, layout: str = "auto") -> list[OcrDocument]:
    data = (ocr_dir() / token).read_bytes()
    sha = hashlib.sha256(data).hexdigest()
    engine = get_engine()
    docs = []
    for n, page in enumerate(pages_of(data, original), start=1):
        page_name = f"{Path(token).stem}_p{n}.png"
        page.convert("L").save(ocr_dir() / page_name)
        clean, info = preprocess(page)
        res = engine.extract(clean, source_sha256=sha if n == 1 else None)
        ex = extract(res["words"], layout, info.get("h_lines"))
        doc = OcrDocument(ingestion_job_id=job.id, file_path=page_name, original_name=original, layout=ex["layout"],
                          page_no=n, raw_text=res["text"], extracted_json=ex["records"],
                          field_confidences=ex["confidences"], status="pending_review")
        db.add(doc)
        docs.append(doc)
    db.flush()
    return docs


@handler("ocr_process")
def _job(db: Session, payload: dict) -> None:
    job = db.get(IngestionJob, payload["ingestion_job_id"])
    job.status = "running"
    job.stats = {"phase": "ocr", "files": len(job.payload.get("files", []))}
    db.commit()
    docs, errors = 0, []
    records = 0
    for f in job.payload.get("files", []):
        try:
            ds = process_file(db, job, f["token"], f["original"], f.get("layout", "auto"))
            docs += len(ds)
            records += sum(len(d.extracted_json) for d in ds)
            db.commit()
        except Exception as e:  # noqa: BLE001 - one bad file must not stop the batch
            db.rollback()
            log.exception("ocr failed for %s", f["original"])
            errors.append({"file": f["original"], "errors": [f"ocr_failed: {str(e)[:200]}"]})
    job = db.get(IngestionJob, payload["ingestion_job_id"])
    job.errors = errors
    job.stats = {"phase": "awaiting_verification", "documents": docs, "records_extracted": records,
                 "engine": get_engine().name, "errors": len(errors)}
    job.status = "done"
    job.finished_at = utcnow()
    db.commit()
