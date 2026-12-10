"""add state column to beneficiary

Revision ID: 2f4a8c1d9e0b
Revises: 9b1c2d3e4f5a
Create Date: 2026-12-09 18:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa


# revision identifiers, used by Alembic.
revision: str = "2f4a8c1d9e0b"
down_revision: Union[str, Sequence[str], None] = "9b1c2d3e4f5a"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_col(insp, table: str, col: str) -> bool:
    return any(c["name"] == col for c in insp.get_columns(table))


def _has_idx(insp, table: str, idx: str) -> bool:
    return any(i["name"] == idx for i in insp.get_indexes(table))


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)

    with op.batch_alter_table("beneficiary", schema=None) as batch_op:
        if not _has_col(insp, "beneficiary", "state"):
            batch_op.add_column(sa.Column("state", sa.String(length=64), nullable=True))
        if not _has_idx(insp, "beneficiary", "ix_beneficiary_state"):
            batch_op.create_index(batch_op.f("ix_beneficiary_state"), ["state"], unique=False)

    # Backfill state on existing beneficiary rows from their district
    from app.normalize.places import infer_state_for_district

    rows = bind.execute(sa.text("SELECT id, district FROM beneficiary WHERE state IS NULL")).fetchall()
    for bid, dist in rows:
        inferred = infer_state_for_district(dist)
        if inferred:
            bind.execute(sa.text("UPDATE beneficiary SET state = :st WHERE id = :id"), {"st": inferred, "id": bid})

    op.execute("DROP VIEW IF EXISTS beneficiaries")
    op.execute(
        "CREATE VIEW beneficiaries AS "
        "SELECT id, nirmaan_id, full_name, gender, dob, primary_phone AS phone, "
        "district, state, village, status, merged_into_id, created_at, created_by "
        "FROM beneficiary"
    )


def downgrade() -> None:
    op.execute("DROP VIEW IF EXISTS beneficiaries")
    op.execute(
        "CREATE VIEW beneficiaries AS "
        "SELECT id, nirmaan_id, full_name, gender, dob, primary_phone AS phone, "
        "status, merged_into_id, created_at, created_by "
        "FROM beneficiary"
    )

    with op.batch_alter_table("beneficiary", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_beneficiary_state"))
        batch_op.drop_column("state")
