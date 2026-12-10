"""Milestone 2: Alembic upgrade works on SQLite and PostgreSQL and matches the models."""
import os

import pytest
from alembic import command
from alembic.autogenerate import compare_metadata
from alembic.config import Config
from alembic.migration import MigrationContext
from sqlalchemy import create_engine, inspect, text

from app.config import BACKEND_DIR
from app.db import Base


def _upgrade(url: str) -> None:
    cfg = Config(str(BACKEND_DIR / "alembic.ini"))
    cfg.set_main_option("script_location", str(BACKEND_DIR / "alembic"))
    cfg.set_main_option("sqlalchemy.url", url)
    cfg.attributes["configure_logger"] = False
    command.upgrade(cfg, "head")


def _check(url: str) -> None:
    _upgrade(url)
    eng = create_engine(url)
    tables = set(inspect(eng).get_table_names())
    assert {"beneficiary", "source_record", "match_candidate", "notification", "audit_log"} <= tables
    ben_cols = {c["name"] for c in inspect(eng).get_columns("beneficiary")}
    assert {"district", "state", "village"} <= ben_cols
    with eng.connect() as conn:
        diff = compare_metadata(MigrationContext.configure(conn), Base.metadata)
    assert diff == [], diff
    # seed reference data runs on the migrated schema
    from sqlalchemy.orm import Session

    from app.seed import seed_reference

    with Session(eng) as s:
        seed_reference(s)
        seed_reference(s)  # idempotent
        assert s.execute(text("select count(*) from program")).scalar() == 3
        assert s.execute(text("select count(*) from portal")).scalar() == 4  # 3 program portals + DIRECT
        assert s.execute(text("select count(*) from eligibility_rule")).scalar() == 3
        assert s.execute(text("select count(*) from message_template")).scalar() == 36
    eng.dispose()


def test_sqlite_upgrade(tmp_path):
    _check(f"sqlite:///{tmp_path / 'mig.db'}")


@pytest.mark.skipif(not os.environ.get("PG_TEST_URL"), reason="set PG_TEST_URL to test PostgreSQL")
def test_postgres_upgrade():
    url = os.environ["PG_TEST_URL"]
    eng = create_engine(url, isolation_level="AUTOCOMMIT")
    with eng.connect() as c:
        c.execute(text("DROP SCHEMA public CASCADE"))
        c.execute(text("CREATE SCHEMA public"))
    eng.dispose()
    _check(url)
