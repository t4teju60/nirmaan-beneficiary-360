"""Command line entry points: `python -m app.cli <command>`."""
from __future__ import annotations

import argparse
import logging
import sys
from pathlib import Path

from .config import BACKEND_DIR, REPO_DIR


def migrate() -> None:
    from alembic import command
    from alembic.config import Config

    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    command.upgrade(cfg, "head")


def seed_reference() -> None:
    from .db import SessionLocal
    from .seed import seed_reference as _seed

    db = SessionLocal()
    try:
        _seed(db)
    finally:
        db.close()


def load_demo(out_dir: str, limit_files: list[str] | None = None, everything: bool = False) -> None:
    """Load synthetic portal files through the real pipeline (spreadsheet mode).

    By default two files are held back so the demo can upload them live (docs/DEMO.md), and a
    deterministic handful of beneficiaries is marked as not consenting, so consent handling is visible.
    """
    from sqlalchemy import select

    from .db import SessionLocal
    from .ingest.loader import load_directory
    from .models import Beneficiary

    db = SessionLocal()
    try:
        load_directory(db, Path(out_dir), only=limit_files, demo=not everything)
        for b in db.scalars(select(Beneficiary)):
            if b.id % 29 == 0:
                b.consent_contact = False
            if b.id % 37 == 0:
                b.consent_cross_program = False
        db.commit()
    finally:
        db.close()


def main(argv: list[str] | None = None) -> int:
    p = argparse.ArgumentParser(prog="app.cli")
    sub = p.add_subparsers(dest="cmd", required=True)
    sub.add_parser("migrate")
    sub.add_parser("seed-reference")
    sub.add_parser("seed-local")
    d = sub.add_parser("load-demo")
    d.add_argument("--dir", default=str(REPO_DIR / "datagen" / "out"))
    d.add_argument("--only", nargs="*", default=None, help="file names to load")
    d.add_argument("--all", action="store_true", help="load every portal file (default holds two back for the demo)")
    sub.add_parser("refresh-suggestions")
    args = p.parse_args(argv)
    logging.basicConfig(level=logging.INFO, format="%(levelname)s %(name)s: %(message)s")

    if args.cmd == "migrate":
        migrate()
    elif args.cmd == "seed-reference":
        seed_reference()
    elif args.cmd == "seed-local":
        migrate()
        from .db import SessionLocal
        from .eligibility.engine import refresh_suggestions
        from .seed import seed_local_data

        db = SessionLocal()
        try:
            res = seed_local_data(db)
            refresh_suggestions(db)
            print(res)
        finally:
            db.close()
    elif args.cmd == "load-demo":
        load_demo(args.dir, args.only, args.all)
    elif args.cmd == "refresh-suggestions":
        from .db import SessionLocal
        from .eligibility.engine import refresh_suggestions

        db = SessionLocal()
        try:
            print(refresh_suggestions(db))
        finally:
            db.close()
    return 0


if __name__ == "__main__":
    sys.exit(main())
