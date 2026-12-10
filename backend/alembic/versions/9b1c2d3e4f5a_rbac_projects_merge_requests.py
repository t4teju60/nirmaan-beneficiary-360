"""rbac projects merge_requests identity_links milestones app_logs

Revision ID: 9b1c2d3e4f5a
Revises: 6c9261ef0323
Create Date: 2026-12-09 13:00:00.000000

"""
from typing import Sequence, Union

from alembic import op
import sqlalchemy as sa
from sqlalchemy.dialects import postgresql


# revision identifiers, used by Alembic.
revision: str = "9b1c2d3e4f5a"
down_revision: Union[str, Sequence[str], None] = "6c9261ef0323"
branch_labels: Union[str, Sequence[str], None] = None
depends_on: Union[str, Sequence[str], None] = None


def _has_col(insp, table: str, col: str) -> bool:
    return any(c["name"] == col for c in insp.get_columns(table))


def _has_idx(insp, table: str, idx: str) -> bool:
    return any(i["name"] == idx for i in insp.get_indexes(table))


def upgrade() -> None:
    bind = op.get_bind()
    insp = sa.inspect(bind)
    tables = set(insp.get_table_names())
    is_pg = bind.dialect.name == "postgresql"
    jsonb_type = sa.JSON().with_variant(postgresql.JSONB(astext_type=sa.Text()), "postgresql")

    # 1. app_user: add name, widen role
    with op.batch_alter_table("app_user", schema=None) as batch_op:
        if not _has_col(insp, "app_user", "name"):
            batch_op.add_column(sa.Column("name", sa.String(length=128), nullable=False, server_default=""))
        batch_op.alter_column(
            "role",
            existing_type=sa.String(length=16),
            type_=sa.String(length=32),
            existing_nullable=False,
        )

    # 2. projects
    if "projects" not in tables:
        op.create_table(
            "projects",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("program_id", sa.Integer(), nullable=False),
            sa.Column("name", sa.String(length=128), nullable=False),
            sa.Column("centre", sa.String(length=128), nullable=False, server_default=""),
            sa.Column("cohort", sa.String(length=64), nullable=False, server_default=""),
            sa.Column("status", sa.String(length=32), nullable=False, server_default="active"),
            sa.Column("created_by", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["created_by"], ["app_user.id"]),
            sa.ForeignKeyConstraint(["program_id"], ["program.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        with op.batch_alter_table("projects", schema=None) as batch_op:
            batch_op.create_index(batch_op.f("ix_projects_created_by"), ["created_by"], unique=False)
            batch_op.create_index(batch_op.f("ix_projects_program_id"), ["program_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_projects_status"), ["status"], unique=False)

    # 3. project_assignments
    if "project_assignments" not in tables:
        op.create_table(
            "project_assignments",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("project_id", sa.Integer(), nullable=False),
            sa.Column("user_id", sa.Integer(), nullable=False),
            sa.Column("role", sa.String(length=32), nullable=False, server_default="field_operator"),
            sa.Column("assigned_by", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["assigned_by"], ["app_user.id"]),
            sa.ForeignKeyConstraint(["project_id"], ["projects.id"], ondelete="CASCADE"),
            sa.ForeignKeyConstraint(["user_id"], ["app_user.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
            sa.UniqueConstraint("project_id", "user_id", name="uq_project_user"),
        )
        with op.batch_alter_table("project_assignments", schema=None) as batch_op:
            batch_op.create_index(batch_op.f("ix_project_assignments_project_id"), ["project_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_project_assignments_user_id"), ["user_id"], unique=False)

    # 4. beneficiary: add created_by
    with op.batch_alter_table("beneficiary", schema=None) as batch_op:
        if not _has_col(insp, "beneficiary", "created_by"):
            batch_op.add_column(sa.Column("created_by", sa.Integer(), nullable=True))
            batch_op.create_foreign_key("fk_beneficiary_created_by", "app_user", ["created_by"], ["id"])
        if not _has_idx(insp, "beneficiary", "ix_beneficiary_created_by"):
            batch_op.create_index(batch_op.f("ix_beneficiary_created_by"), ["created_by"], unique=False)

    # 5. enrollment: add project_id, end_date, source_db, source_id, created_at
    with op.batch_alter_table("enrollment", schema=None) as batch_op:
        if not _has_col(insp, "enrollment", "project_id"):
            batch_op.add_column(sa.Column("project_id", sa.Integer(), nullable=True))
            batch_op.create_foreign_key("fk_enrollment_project_id", "projects", ["project_id"], ["id"])
        if not _has_idx(insp, "enrollment", "ix_enrollment_project_id"):
            batch_op.create_index(batch_op.f("ix_enrollment_project_id"), ["project_id"], unique=False)
        if not _has_col(insp, "enrollment", "end_date"):
            batch_op.add_column(sa.Column("end_date", sa.Date(), nullable=True))
        if not _has_col(insp, "enrollment", "source_db"):
            batch_op.add_column(sa.Column("source_db", sa.String(length=64), nullable=True))
        if not _has_col(insp, "enrollment", "source_id"):
            batch_op.add_column(sa.Column("source_id", sa.String(length=128), nullable=True))
        if not _has_col(insp, "enrollment", "created_at"):
            batch_op.add_column(sa.Column("created_at", sa.DateTime(), nullable=True))

    # 6. milestones
    if "milestones" not in tables:
        op.create_table(
            "milestones",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("enrollment_id", sa.Integer(), nullable=False),
            sa.Column("event_type", sa.String(length=64), nullable=False),
            sa.Column("event_date", sa.Date(), nullable=True),
            sa.Column("notes", sa.Text(), nullable=False, server_default=""),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["enrollment_id"], ["enrollment.id"], ondelete="CASCADE"),
            sa.PrimaryKeyConstraint("id"),
        )
        with op.batch_alter_table("milestones", schema=None) as batch_op:
            batch_op.create_index(batch_op.f("ix_milestones_enrollment_id"), ["enrollment_id"], unique=False)
            batch_op.create_index(batch_op.f("ix_milestones_event_type"), ["event_type"], unique=False)

    # 7. identity_links (PK: source_db + source_id)
    if "identity_links" not in tables:
        op.create_table(
            "identity_links",
            sa.Column("canonical_beneficiary_id", sa.Integer(), nullable=False),
            sa.Column("source_db", sa.String(length=64), nullable=False),
            sa.Column("source_table", sa.String(length=64), nullable=False, server_default="beneficiaries"),
            sa.Column("source_id", sa.String(length=128), nullable=False),
            sa.Column("match_score", sa.Float(), nullable=False, server_default="1.0"),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.ForeignKeyConstraint(["canonical_beneficiary_id"], ["beneficiary.id"]),
            sa.PrimaryKeyConstraint("source_db", "source_id"),
        )
        with op.batch_alter_table("identity_links", schema=None) as batch_op:
            batch_op.create_index(
                batch_op.f("ix_identity_links_canonical_beneficiary_id"),
                ["canonical_beneficiary_id"],
                unique=False,
            )

    # 8. merge_requests
    if "merge_requests" not in tables:
        op.create_table(
            "merge_requests",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("primary_beneficiary_id", sa.Integer(), nullable=False),
            sa.Column("duplicate_beneficiary_id", sa.Integer(), nullable=False),
            sa.Column("match_score", sa.Float(), nullable=False),
            sa.Column("reason", sa.Text(), nullable=False, server_default=""),
            sa.Column("status", sa.String(length=16), nullable=False, server_default="pending"),
            sa.Column("data_fingerprint", sa.String(length=64), nullable=True),
            sa.Column("merge_log_id", sa.Integer(), nullable=True),
            sa.Column("requested_by", sa.Integer(), nullable=True),
            sa.Column("reviewed_by", sa.Integer(), nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.Column("reviewed_at", sa.DateTime(), nullable=True),
            sa.ForeignKeyConstraint(["duplicate_beneficiary_id"], ["beneficiary.id"]),
            sa.ForeignKeyConstraint(["merge_log_id"], ["merge_log.id"]),
            sa.ForeignKeyConstraint(["primary_beneficiary_id"], ["beneficiary.id"]),
            sa.ForeignKeyConstraint(["requested_by"], ["app_user.id"]),
            sa.ForeignKeyConstraint(["reviewed_by"], ["app_user.id"]),
            sa.PrimaryKeyConstraint("id"),
        )
        with op.batch_alter_table("merge_requests", schema=None) as batch_op:
            batch_op.create_index(
                batch_op.f("ix_merge_requests_duplicate_beneficiary_id"),
                ["duplicate_beneficiary_id"],
                unique=False,
            )
            batch_op.create_index(
                batch_op.f("ix_merge_requests_primary_beneficiary_id"),
                ["primary_beneficiary_id"],
                unique=False,
            )
            batch_op.create_index(batch_op.f("ix_merge_requests_status"), ["status"], unique=False)

    # 9. app_logs
    if "app_logs" not in tables:
        op.create_table(
            "app_logs",
            sa.Column("id", sa.Integer(), nullable=False),
            sa.Column("actor", sa.String(length=128), nullable=True),
            sa.Column("action", sa.String(length=64), nullable=False),
            sa.Column("table_name", sa.String(length=64), nullable=False),
            sa.Column("record_id", sa.String(length=64), nullable=True),
            sa.Column("old_value", jsonb_type, nullable=True),
            sa.Column("new_value", jsonb_type, nullable=True),
            sa.Column("created_at", sa.DateTime(), nullable=False),
            sa.PrimaryKeyConstraint("id"),
        )
        with op.batch_alter_table("app_logs", schema=None) as batch_op:
            batch_op.create_index(batch_op.f("ix_app_logs_action"), ["action"], unique=False)
            batch_op.create_index(batch_op.f("ix_app_logs_actor"), ["actor"], unique=False)
            batch_op.create_index(batch_op.f("ix_app_logs_created_at"), ["created_at"], unique=False)
            batch_op.create_index(batch_op.f("ix_app_logs_table_name"), ["table_name"], unique=False)

    # Compatibility SQL views for plural table names required by spec
    if is_pg:
        op.execute("CREATE OR REPLACE VIEW users AS SELECT id, name, email, password_hash, role, created_at FROM app_user")
        op.execute(
            "CREATE OR REPLACE VIEW beneficiaries AS "
            "SELECT id, nirmaan_id, full_name, gender, dob, primary_phone AS phone, status, merged_into_id, created_at, created_by "
            "FROM beneficiary"
        )
        op.execute("CREATE OR REPLACE VIEW programs AS SELECT id, code, name, stage_order, portal_id, description FROM program")
        op.execute(
            "CREATE OR REPLACE VIEW enrollments AS "
            "SELECT id, beneficiary_id, project_id, program_id, status, start_date, COALESCE(end_date, exit_date) AS end_date, "
            "source_db, source_id, created_at FROM enrollment"
        )
    else:
        for v in ("users", "beneficiaries", "programs", "enrollments"):
            op.execute(f"DROP VIEW IF EXISTS {v}")
        op.execute("CREATE VIEW users AS SELECT id, name, email, password_hash, role, created_at FROM app_user")
        op.execute(
            "CREATE VIEW beneficiaries AS "
            "SELECT id, nirmaan_id, full_name, gender, dob, primary_phone AS phone, status, merged_into_id, created_at, created_by "
            "FROM beneficiary"
        )
        op.execute("CREATE VIEW programs AS SELECT id, code, name, stage_order, portal_id, description FROM program")
        op.execute(
            "CREATE VIEW enrollments AS "
            "SELECT id, beneficiary_id, project_id, program_id, status, start_date, COALESCE(end_date, exit_date) AS end_date, "
            "source_db, source_id, created_at FROM enrollment"
        )


def downgrade() -> None:
    for v in ("enrollments", "programs", "beneficiaries", "users"):
        op.execute(f"DROP VIEW IF EXISTS {v}")

    op.drop_table("app_logs")
    op.drop_table("merge_requests")
    op.drop_table("identity_links")
    op.drop_table("milestones")

    with op.batch_alter_table("enrollment", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_enrollment_project_id"))
        batch_op.drop_constraint("fk_enrollment_project_id", type_="foreignkey")
        batch_op.drop_column("created_at")
        batch_op.drop_column("source_id")
        batch_op.drop_column("source_db")
        batch_op.drop_column("end_date")
        batch_op.drop_column("project_id")

    with op.batch_alter_table("beneficiary", schema=None) as batch_op:
        batch_op.drop_index(batch_op.f("ix_beneficiary_created_by"))
        batch_op.drop_constraint("fk_beneficiary_created_by", type_="foreignkey")
        batch_op.drop_column("created_by")

    op.drop_table("project_assignments")
    op.drop_table("projects")

    with op.batch_alter_table("app_user", schema=None) as batch_op:
        batch_op.alter_column(
            "role",
            existing_type=sa.String(length=32),
            type_=sa.String(length=16),
            existing_nullable=False,
        )
        batch_op.drop_column("name")

