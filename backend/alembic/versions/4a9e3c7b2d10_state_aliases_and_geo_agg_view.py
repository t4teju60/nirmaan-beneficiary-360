"""state_aliases table and geo_state_program_agg view

Revision ID: 4a9e3c7b2d10
Revises: 2f4a8c1d9e0b
Create Date: 2026-12-09 23:55:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "4a9e3c7b2d10"
down_revision: Union[str, Sequence[str], None] = "2f4a8c1d9e0b"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _view_sql(is_pg: bool) -> str:
    from app.geo_view import geo_view_sql

    return geo_view_sql(is_pg)


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())
    is_pg = bind.dialect.name == "postgresql"

    if "state_aliases" not in tables:
        op.create_table(
            "state_aliases",
            sa.Column("alias", sa.String(length=128), nullable=False),
            sa.Column("canonical_state", sa.String(length=64), nullable=False),
            sa.PrimaryKeyConstraint("alias"),
        )
        with op.batch_alter_table("state_aliases", schema=None) as batch_op:
            batch_op.create_index(batch_op.f("ix_state_aliases_canonical_state"), ["canonical_state"], unique=False)

    from app.normalize.places import _STATE_ALIASES

    existing = {r[0] for r in bind.execute(sa.text("SELECT alias FROM state_aliases")).fetchall()}
    to_insert = [
        {"alias": alias, "canonical_state": canon}
        for alias, canon in _STATE_ALIASES.items()
        if alias not in existing
    ]
    if to_insert:
        bind.execute(
            sa.text("INSERT INTO state_aliases (alias, canonical_state) VALUES (:alias, :canonical_state)"),
            to_insert,
        )

    if is_pg:
        op.execute(f"CREATE OR REPLACE VIEW geo_state_program_agg AS {_view_sql(True)}")
    else:
        op.execute("DROP VIEW IF EXISTS geo_state_program_agg")
        op.execute(f"CREATE VIEW geo_state_program_agg AS {_view_sql(False)}")


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS geo_state_program_agg")
    op.drop_table("state_aliases")
