"""SQLAlchemy models. Table names follow section 5 of plan.md."""
from __future__ import annotations

from datetime import date, datetime, timezone

from sqlalchemy import (
    JSON,
    Boolean,
    Date,
    DateTime,
    Float,
    ForeignKey,
    Index,
    Integer,
    String,
    Text,
    UniqueConstraint,
)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column, relationship

from .db import Base


def utcnow() -> datetime:
    return datetime.now(timezone.utc).replace(tzinfo=None)


# ---------------------------------------------------------------- reference / config


class Portal(Base):
    __tablename__ = "portal"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(32), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    id_prefix: Mapped[str] = mapped_column(String(16))
    field_schema: Mapped[dict] = mapped_column(JSON, default=dict)
    api_key_hash: Mapped[str | None] = mapped_column(String(128), nullable=True)


class Program(Base):
    __tablename__ = "program"
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(16), unique=True)
    name: Mapped[str] = mapped_column(String(128))
    stage_order: Mapped[int] = mapped_column(Integer)
    portal_id: Mapped[int | None] = mapped_column(ForeignKey("portal.id"), index=True, nullable=True)
    description: Mapped[str] = mapped_column(Text, default="")
    portal: Mapped[Portal | None] = relationship()


class EligibilityRule(Base):
    __tablename__ = "eligibility_rule"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), default="")
    from_program_id: Mapped[int | None] = mapped_column(ForeignKey("program.id"), index=True, nullable=True)
    to_program_id: Mapped[int] = mapped_column(ForeignKey("program.id"), index=True)
    rule_json: Mapped[dict] = mapped_column(JSON)
    active: Mapped[bool] = mapped_column(Boolean, default=True)
    version: Mapped[int] = mapped_column(Integer, default=1)
    from_program: Mapped[Program | None] = relationship(foreign_keys=[from_program_id])
    to_program: Mapped[Program] = relationship(foreign_keys=[to_program_id])


class MessageTemplate(Base):
    __tablename__ = "message_template"
    __table_args__ = (UniqueConstraint("code", "channel", "language"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    code: Mapped[str] = mapped_column(String(64), index=True)
    channel: Mapped[str] = mapped_column(String(16))  # sms | whatsapp | email
    language: Mapped[str] = mapped_column(String(8))  # en | hi | kn
    subject: Mapped[str] = mapped_column(String(256), default="")
    body: Mapped[str] = mapped_column(Text)
    variables: Mapped[list] = mapped_column(JSON, default=list)


class ColumnMapping(Base):
    __tablename__ = "column_mapping"
    id: Mapped[int] = mapped_column(primary_key=True)
    portal_id: Mapped[int] = mapped_column(ForeignKey("portal.id"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    mapping_json: Mapped[dict] = mapped_column(JSON)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AppSetting(Base):
    """Key/value store for runtime-tunable settings (matching thresholds)."""

    __tablename__ = "app_setting"
    key: Mapped[str] = mapped_column(String(64), primary_key=True)
    value: Mapped[dict] = mapped_column(JSON)


class StateAlias(Base):
    """Maps raw/variant state spellings to canonical state names for geography analytics."""

    __tablename__ = "state_aliases"
    alias: Mapped[str] = mapped_column(String(128), primary_key=True)
    canonical_state: Mapped[str] = mapped_column(String(64), index=True)


# ---------------------------------------------------------------- ingestion


class IngestionJob(Base):
    __tablename__ = "ingestion_job"
    id: Mapped[int] = mapped_column(primary_key=True)
    mode: Mapped[str] = mapped_column(String(16))  # spreadsheet | manual | ocr | api
    portal_id: Mapped[int | None] = mapped_column(ForeignKey("portal.id"), index=True, nullable=True)
    filename: Mapped[str | None] = mapped_column(String(256), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="queued")  # queued|running|done|failed
    stats: Mapped[dict] = mapped_column(JSON, default=dict)
    errors: Mapped[list] = mapped_column(JSON, default=list)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    portal: Mapped[Portal | None] = relationship()


class OcrDocument(Base):
    __tablename__ = "ocr_document"
    id: Mapped[int] = mapped_column(primary_key=True)
    ingestion_job_id: Mapped[int] = mapped_column(ForeignKey("ingestion_job.id"), index=True)
    file_path: Mapped[str] = mapped_column(String(512))
    original_name: Mapped[str] = mapped_column(String(256), default="")
    layout: Mapped[str] = mapped_column(String(16), default="form")  # form | register
    page_no: Mapped[int] = mapped_column(Integer, default=1)
    raw_text: Mapped[str] = mapped_column(Text, default="")
    extracted_json: Mapped[list] = mapped_column(JSON, default=list)  # list of records (1 for forms)
    field_confidences: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="pending_review", index=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class SourceRecord(Base):
    __tablename__ = "source_record"
    __table_args__ = (
        UniqueConstraint("portal_id", "portal_record_id", "content_hash", name="uq_source_idem"),
    )
    id: Mapped[int] = mapped_column(primary_key=True)
    ingestion_job_id: Mapped[int | None] = mapped_column(ForeignKey("ingestion_job.id"), index=True, nullable=True)
    portal_id: Mapped[int] = mapped_column(ForeignKey("portal.id"), index=True)
    portal_record_id: Mapped[str] = mapped_column(String(64), index=True)
    content_hash: Mapped[str] = mapped_column(String(64))
    name_key: Mapped[str] = mapped_column(String(256), default="", index=True)
    source_mode: Mapped[str] = mapped_column(String(16), default="spreadsheet")
    raw_json: Mapped[dict] = mapped_column(JSON)
    normalized_json: Mapped[dict] = mapped_column(JSON)
    received_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    match_status: Mapped[str] = mapped_column(String(16), default="unmatched", index=True)
    master_id: Mapped[int | None] = mapped_column(ForeignKey("beneficiary.id"), index=True, nullable=True)
    confidence_note: Mapped[str | None] = mapped_column(Text, nullable=True)
    portal: Mapped[Portal] = relationship()


class RecordBlockKey(Base):
    """Blocking keys per source record (section 8.1). Indexed for candidate lookup."""

    __tablename__ = "record_block_key"
    id: Mapped[int] = mapped_column(primary_key=True)
    source_record_id: Mapped[int] = mapped_column(ForeignKey("source_record.id", ondelete="CASCADE"), index=True)
    key: Mapped[str] = mapped_column(String(128), index=True)


# ---------------------------------------------------------------- master


class Beneficiary(Base):
    __tablename__ = "beneficiary"
    id: Mapped[int] = mapped_column(primary_key=True)
    nirmaan_id: Mapped[str] = mapped_column(String(16), unique=True, index=True)
    full_name: Mapped[str] = mapped_column(String(256), default="", index=True)
    name_key: Mapped[str] = mapped_column(String(256), default="", index=True)
    dob: Mapped[date | None] = mapped_column(Date, nullable=True)
    dob_precision: Mapped[str | None] = mapped_column(String(16), nullable=True)
    gender: Mapped[str | None] = mapped_column(String(8), nullable=True)
    guardian_name: Mapped[str | None] = mapped_column(String(256), nullable=True)
    guardian_phone: Mapped[str | None] = mapped_column(String(16), nullable=True)
    guardian_email: Mapped[str | None] = mapped_column(String(256), nullable=True)
    primary_phone: Mapped[str | None] = mapped_column(String(16), nullable=True, index=True)
    primary_email: Mapped[str | None] = mapped_column(String(256), nullable=True)
    district: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    state: Mapped[str | None] = mapped_column(String(64), nullable=True, index=True)
    village: Mapped[str | None] = mapped_column(String(128), nullable=True)
    education_level: Mapped[str | None] = mapped_column(String(32), nullable=True)
    education_ordinal: Mapped[int | None] = mapped_column(Integer, nullable=True)
    consent_cross_program: Mapped[bool] = mapped_column(Boolean, default=True)
    consent_contact: Mapped[bool] = mapped_column(Boolean, default=True)
    preferred_language: Mapped[str] = mapped_column(String(8), default="en")
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)  # active | merged
    merged_into_id: Mapped[int | None] = mapped_column(ForeignKey("beneficiary.id"), nullable=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)

    @property
    def phone(self) -> str | None:
        return self.primary_phone

    identifiers: Mapped[list["Identifier"]] = relationship(back_populates="beneficiary", cascade="all, delete-orphan")
    enrollments: Mapped[list["Enrollment"]] = relationship(back_populates="beneficiary")
    source_records: Mapped[list[SourceRecord]] = relationship(foreign_keys=[SourceRecord.master_id], viewonly=True)


class Identifier(Base):
    __tablename__ = "identifier"
    id: Mapped[int] = mapped_column(primary_key=True)
    beneficiary_id: Mapped[int] = mapped_column(ForeignKey("beneficiary.id"), index=True)
    type: Mapped[str] = mapped_column(String(16))  # portal_id|phone|email|aadhaar_hash|aadhaar_last4|other
    value_normalized: Mapped[str] = mapped_column(String(256), index=True)
    source_record_id: Mapped[int | None] = mapped_column(ForeignKey("source_record.id"), index=True, nullable=True)
    portal_code: Mapped[str | None] = mapped_column(String(32), nullable=True)
    is_primary: Mapped[bool] = mapped_column(Boolean, default=False)
    first_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    last_seen: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    beneficiary: Mapped[Beneficiary] = relationship(back_populates="identifiers")


class Project(Base):
    __tablename__ = "projects"
    id: Mapped[int] = mapped_column(primary_key=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("program.id"), index=True)
    name: Mapped[str] = mapped_column(String(128))
    centre: Mapped[str] = mapped_column(String(128), default="")
    cohort: Mapped[str] = mapped_column(String(64), default="")
    status: Mapped[str] = mapped_column(String(32), default="active", index=True)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"), nullable=True, index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    program: Mapped[Program] = relationship()


class ProjectAssignment(Base):
    __tablename__ = "project_assignments"
    __table_args__ = (UniqueConstraint("project_id", "user_id", name="uq_project_user"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    project_id: Mapped[int] = mapped_column(ForeignKey("projects.id", ondelete="CASCADE"), index=True)
    user_id: Mapped[int] = mapped_column(ForeignKey("app_user.id", ondelete="CASCADE"), index=True)
    role: Mapped[str] = mapped_column(String(32), default="field_operator")
    assigned_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Enrollment(Base):
    __tablename__ = "enrollment"
    id: Mapped[int] = mapped_column(primary_key=True)
    beneficiary_id: Mapped[int] = mapped_column(ForeignKey("beneficiary.id"), index=True)
    program_id: Mapped[int] = mapped_column(ForeignKey("program.id"), index=True)
    project_id: Mapped[int | None] = mapped_column(ForeignKey("projects.id"), index=True, nullable=True)
    project_name: Mapped[str | None] = mapped_column(String(128), nullable=True)
    status: Mapped[str] = mapped_column(String(16), default="active", index=True)
    start_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    exit_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    end_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    outcome: Mapped[str | None] = mapped_column(String(128), nullable=True)
    program_data: Mapped[dict] = mapped_column(JSON, default=dict)
    source_db: Mapped[str | None] = mapped_column(String(64), nullable=True)
    source_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    source_record_id: Mapped[int | None] = mapped_column(
        ForeignKey("source_record.id"), index=True, nullable=True, unique=True
    )
    created_at: Mapped[datetime | None] = mapped_column(DateTime, default=utcnow, nullable=True)
    beneficiary: Mapped[Beneficiary] = relationship(back_populates="enrollments")
    program: Mapped[Program] = relationship()
    project: Mapped[Project | None] = relationship()


class Milestone(Base):
    __tablename__ = "milestones"
    id: Mapped[int] = mapped_column(primary_key=True)
    enrollment_id: Mapped[int] = mapped_column(ForeignKey("enrollment.id", ondelete="CASCADE"), index=True)
    event_type: Mapped[str] = mapped_column(String(64), index=True)
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    notes: Mapped[str] = mapped_column(Text, default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class Event(Base):
    __tablename__ = "event"
    id: Mapped[int] = mapped_column(primary_key=True)
    beneficiary_id: Mapped[int] = mapped_column(ForeignKey("beneficiary.id"), index=True)
    enrollment_id: Mapped[int | None] = mapped_column(ForeignKey("enrollment.id"), index=True, nullable=True)
    type: Mapped[str] = mapped_column(String(16), index=True)
    description: Mapped[str] = mapped_column(Text, default="")
    event_date: Mapped[date | None] = mapped_column(Date, nullable=True)
    derived: Mapped[bool] = mapped_column(Boolean, default=False)  # rebuilt from source records
    meta: Mapped[dict] = mapped_column(JSON, default=dict)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# ---------------------------------------------------------------- matching


class MatchCandidate(Base):
    __tablename__ = "match_candidate"
    id: Mapped[int] = mapped_column(primary_key=True)
    record_a_id: Mapped[int] = mapped_column(ForeignKey("source_record.id"), index=True)
    record_b_id: Mapped[int | None] = mapped_column(ForeignKey("source_record.id"), index=True, nullable=True)
    beneficiary_id: Mapped[int | None] = mapped_column(ForeignKey("beneficiary.id"), index=True, nullable=True)
    score: Mapped[float] = mapped_column(Float, index=True)
    decision: Mapped[str] = mapped_column(String(8))  # auto | review | reject
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    reason: Mapped[str | None] = mapped_column(String(64), nullable=True)
    evidence: Mapped[list] = mapped_column(JSON, default=list)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"), nullable=True)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MergeLog(Base):
    __tablename__ = "merge_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    from_beneficiary_id: Mapped[int] = mapped_column(ForeignKey("beneficiary.id"), index=True)
    into_beneficiary_id: Mapped[int] = mapped_column(ForeignKey("beneficiary.id"), index=True)
    reason: Mapped[str] = mapped_column(String(256), default="")
    snapshot: Mapped[dict] = mapped_column(JSON)
    created_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    undone_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


class IdentityLink(Base):
    __tablename__ = "identity_links"
    canonical_beneficiary_id: Mapped[int] = mapped_column(ForeignKey("beneficiary.id"), index=True)
    source_db: Mapped[str] = mapped_column(String(64), primary_key=True)
    source_table: Mapped[str] = mapped_column(String(64), default="beneficiaries")
    source_id: Mapped[str] = mapped_column(String(128), primary_key=True)
    match_score: Mapped[float] = mapped_column(Float, default=1.0)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class MergeRequest(Base):
    __tablename__ = "merge_requests"
    id: Mapped[int] = mapped_column(primary_key=True)
    primary_beneficiary_id: Mapped[int] = mapped_column(ForeignKey("beneficiary.id"), index=True)
    duplicate_beneficiary_id: Mapped[int] = mapped_column(ForeignKey("beneficiary.id"), index=True)
    match_score: Mapped[float] = mapped_column(Float)
    reason: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(16), default="pending", index=True)  # pending|approved|rejected
    data_fingerprint: Mapped[str | None] = mapped_column(String(64), nullable=True)
    merge_log_id: Mapped[int | None] = mapped_column(ForeignKey("merge_log.id"), nullable=True)
    requested_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"), nullable=True)
    reviewed_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    reviewed_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


# ---------------------------------------------------------------- suggestions / messaging


class NextStageSuggestion(Base):
    __tablename__ = "next_stage_suggestion"
    __table_args__ = (UniqueConstraint("beneficiary_id", "to_program_id", "rule_id", "rule_version"),)
    id: Mapped[int] = mapped_column(primary_key=True)
    beneficiary_id: Mapped[int] = mapped_column(ForeignKey("beneficiary.id"), index=True)
    from_enrollment_id: Mapped[int | None] = mapped_column(ForeignKey("enrollment.id"), nullable=True)
    to_program_id: Mapped[int] = mapped_column(ForeignKey("program.id"), index=True)
    rule_id: Mapped[int] = mapped_column(ForeignKey("eligibility_rule.id"), index=True)
    rule_version: Mapped[int] = mapped_column(Integer, default=1)
    reasons: Mapped[list] = mapped_column(JSON, default=list)
    status: Mapped[str] = mapped_column(String(16), default="open", index=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    updated_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, onupdate=utcnow)
    to_program: Mapped[Program] = relationship()


class Campaign(Base):
    __tablename__ = "campaign"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128))
    template_code: Mapped[str] = mapped_column(String(64))
    channel: Mapped[str] = mapped_column(String(16))
    language: Mapped[str | None] = mapped_column(String(8), nullable=True)  # None = beneficiary preference
    filter_json: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="queued")
    created_by: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    stats: Mapped[dict] = mapped_column(JSON, default=dict)


class Notification(Base):
    __tablename__ = "notification"
    id: Mapped[int] = mapped_column(primary_key=True)
    beneficiary_id: Mapped[int] = mapped_column(ForeignKey("beneficiary.id"), index=True)
    suggestion_id: Mapped[int | None] = mapped_column(ForeignKey("next_stage_suggestion.id"), nullable=True)
    campaign_id: Mapped[int | None] = mapped_column(ForeignKey("campaign.id"), index=True, nullable=True)
    recipient_type: Mapped[str] = mapped_column(String(16))  # self | guardian
    recipient: Mapped[str | None] = mapped_column(String(256), nullable=True)
    channel: Mapped[str] = mapped_column(String(16))
    language: Mapped[str] = mapped_column(String(8))
    template_id: Mapped[int | None] = mapped_column(ForeignKey("message_template.id"), nullable=True)
    template_code: Mapped[str | None] = mapped_column(String(64), index=True, nullable=True)
    subject: Mapped[str | None] = mapped_column(String(256), nullable=True)
    rendered_body: Mapped[str] = mapped_column(Text, default="")
    status: Mapped[str] = mapped_column(String(24), index=True)
    provider_message_id: Mapped[str | None] = mapped_column(String(128), nullable=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    scheduled_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    sent_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True, index=True)
    beneficiary: Mapped["Beneficiary"] = relationship(viewonly=True)


class OptOut(Base):
    __tablename__ = "opt_out"
    id: Mapped[int] = mapped_column(primary_key=True)
    contact: Mapped[str] = mapped_column(String(256), unique=True)  # normalized phone or email
    reason: Mapped[str] = mapped_column(String(256), default="")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


# ---------------------------------------------------------------- system


class AppUser(Base):
    __tablename__ = "app_user"
    id: Mapped[int] = mapped_column(primary_key=True)
    name: Mapped[str] = mapped_column(String(128), default="")
    email: Mapped[str] = mapped_column(String(256), unique=True)
    password_hash: Mapped[str] = mapped_column(String(256))
    role: Mapped[str] = mapped_column(String(32), default="admin")
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)


class AppLog(Base):
    __tablename__ = "app_logs"
    id: Mapped[int] = mapped_column(primary_key=True)
    actor: Mapped[str | None] = mapped_column(String(128), nullable=True, index=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    table_name: Mapped[str] = mapped_column(String(64), index=True)
    record_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    old_value: Mapped[dict | None] = mapped_column(JSON().with_variant(JSONB(), "postgresql"), nullable=True)
    new_value: Mapped[dict | None] = mapped_column(JSON().with_variant(JSONB(), "postgresql"), nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class AuditLog(Base):
    __tablename__ = "audit_log"
    id: Mapped[int] = mapped_column(primary_key=True)
    user_id: Mapped[int | None] = mapped_column(ForeignKey("app_user.id"), index=True, nullable=True)
    action: Mapped[str] = mapped_column(String(64), index=True)
    entity_type: Mapped[str] = mapped_column(String(32), index=True)
    entity_id: Mapped[str | None] = mapped_column(String(64), nullable=True)
    detail: Mapped[dict] = mapped_column(JSON, default=dict)
    ts: Mapped[datetime] = mapped_column(DateTime, default=utcnow, index=True)


class Job(Base):
    """Generic background job queue polled by the in-process worker thread."""

    __tablename__ = "job"
    id: Mapped[int] = mapped_column(primary_key=True)
    kind: Mapped[str] = mapped_column(String(32), index=True)
    payload: Mapped[dict] = mapped_column(JSON, default=dict)
    status: Mapped[str] = mapped_column(String(16), default="queued", index=True)
    error: Mapped[str | None] = mapped_column(Text, nullable=True)
    created_at: Mapped[datetime] = mapped_column(DateTime, default=utcnow)
    started_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)
    finished_at: Mapped[datetime | None] = mapped_column(DateTime, nullable=True)


Index("ix_identifier_type_value", Identifier.type, Identifier.value_normalized)
Index("ix_source_portal_rec", SourceRecord.portal_id, SourceRecord.portal_record_id)
Index("ix_notification_dedupe", Notification.beneficiary_id, Notification.template_code, Notification.sent_at)
