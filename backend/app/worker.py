"""In-process background worker: polls the `job` table (no Celery/Redis).

Job kinds are registered with @handler("kind"). A nightly suggestion refresh is enqueued
once per day at settings.nightly_hour.
"""
from __future__ import annotations

import importlib
import logging
import threading
import traceback
from collections.abc import Callable
from datetime import datetime

from sqlalchemy import update
from sqlalchemy.orm import Session

from .config import get_settings
from .db import SessionLocal
from .models import Job, utcnow

log = logging.getLogger("worker")

HANDLERS: dict[str, Callable[[Session, dict], None]] = {}
_HANDLER_MODULES = ["app.ingest.pipeline", "app.eligibility.engine", "app.notify.service", "app.ocr_pipeline"]


def handler(kind: str):
    def deco(fn):
        HANDLERS[kind] = fn
        return fn

    return deco


def load_handlers() -> None:
    for m in _HANDLER_MODULES:
        try:
            importlib.import_module(m)
        except ModuleNotFoundError as e:
            if e.name != m:
                raise


def enqueue(db: Session, kind: str, payload: dict | None = None) -> Job:
    job = Job(kind=kind, payload=payload or {})
    db.add(job)
    db.flush()
    return job


def run_job(job_id: int) -> None:
    """Run one job synchronously in its own session (used by worker and tests)."""
    load_handlers()
    db = SessionLocal()
    try:
        job = db.get(Job, job_id)
        if job is None:
            return
        fn = HANDLERS.get(job.kind)
        if fn is None:
            job.status, job.error = "failed", f"no handler for {job.kind}"
            db.commit()
            return
        job.status, job.started_at = "running", utcnow()
        db.commit()
        try:
            fn(db, job.payload)
            job.status = "done"
        except Exception as e:  # noqa: BLE001
            db.rollback()
            log.exception("job %s failed", job_id)
            job = db.get(Job, job_id)
            job.status, job.error = "failed", f"{e}\n{traceback.format_exc()[-2000:]}"
        job.finished_at = utcnow()
        db.commit()
    finally:
        db.close()


def run_pending() -> int:
    """Drain the queue synchronously. Returns the number of jobs run."""
    n = 0
    while True:
        db = SessionLocal()
        try:
            job = db.query(Job).filter(Job.status == "queued").order_by(Job.id).first()
            if job is None:
                return n
            # claim
            claimed = db.execute(
                update(Job).where(Job.id == job.id, Job.status == "queued").values(status="claimed")
            ).rowcount
            db.commit()
            jid = job.id
        finally:
            db.close()
        if claimed:
            run_job(jid)
            n += 1


class Worker:
    def __init__(self, interval: float = 1.0):
        self.interval = interval
        self._stop = threading.Event()
        self._thread = threading.Thread(target=self._loop, name="nirmaan-worker", daemon=True)
        self._last_nightly: str | None = None

    def start(self) -> None:
        load_handlers()
        self._thread.start()

    def stop(self) -> None:
        self._stop.set()
        self._thread.join(timeout=5)

    def _maybe_nightly(self) -> None:
        now = datetime.now()
        key = now.strftime("%Y-%m-%d")
        if now.hour == get_settings().nightly_hour and self._last_nightly != key:
            self._last_nightly = key
            db = SessionLocal()
            try:
                enqueue(db, "refresh_suggestions", {"reason": "nightly"})
                db.commit()
            finally:
                db.close()

    def _loop(self) -> None:
        while not self._stop.is_set():
            try:
                self._maybe_nightly()
                run_pending()
            except Exception:  # noqa: BLE001
                log.exception("worker loop error")
            self._stop.wait(self.interval)
