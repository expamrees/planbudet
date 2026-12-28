"""Stage 2 persistence. Immutable records are protected by migration triggers."""
from datetime import date, datetime
from decimal import Decimal
from uuid import UUID, uuid4

from sqlalchemy import (Boolean, CheckConstraint, Date, DateTime, ForeignKey,
                        ForeignKeyConstraint, Integer, Numeric, String, Text,
                        UniqueConstraint, func)
from sqlalchemy.dialects.postgresql import JSONB
from sqlalchemy.orm import Mapped, mapped_column

from app.db import Base


class Record:
    id: Mapped[UUID] = mapped_column(primary_key=True, default=uuid4)
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())


class AnalyticsEvent(Record, Base):
    __tablename__ = "analytics_events"
    visit_id: Mapped[UUID]
    kind: Mapped[str] = mapped_column(String(24))
    area: Mapped[str] = mapped_column(String(24))
    device: Mapped[str] = mapped_column(String(12))
    detail: Mapped[str | None] = mapped_column(String(40))
    offer_id: Mapped[UUID | None]
    venue: Mapped[str | None] = mapped_column(Text)
    event_title: Mapped[str | None] = mapped_column(Text)
    source: Mapped[str | None] = mapped_column(String(100))
    medium: Mapped[str | None] = mapped_column(String(60))
    campaign: Mapped[str | None] = mapped_column(String(80))
    page: Mapped[str | None] = mapped_column(String(120))
    created_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now(), index=True)

class VisitorFeedback(Record, Base):
    __tablename__ = "visitor_feedback"
    kind: Mapped[str] = mapped_column(String(24))
    venue: Mapped[str | None] = mapped_column(String(160))
    message: Mapped[str] = mapped_column(String(800))


class Source(Record, Base):
    __tablename__ = "sources"
    slug: Mapped[str] = mapped_column(String(80), unique=True)
    name: Mapped[str] = mapped_column(Text)
    submitted_url: Mapped[str] = mapped_column(Text, unique=True)
    fetch_url: Mapped[str] = mapped_column(Text)
    kind: Mapped[str] = mapped_column(String(32))
    scope: Mapped[str] = mapped_column(String(32))
    access_status: Mapped[str] = mapped_column(String(32), default="pending")
    enabled: Mapped[bool] = mapped_column(Boolean, default=False, server_default="false")
    robots_status: Mapped[str] = mapped_column(String(16), default="pending")
    terms_status: Mapped[str] = mapped_column(String(16), default="pending")
    notes: Mapped[str] = mapped_column(Text, default="")
    __table_args__ = (
        CheckConstraint("kind IN ('primary_candidate','secondary','social')", name="source_kind"),
        CheckConstraint("scope IN ('spb_candidate','mixed','excluded')", name="source_scope"),
        CheckConstraint("robots_status IN ('pending','allowed','denied') AND terms_status IN ('pending','allowed','denied')", name="source_policy"),
        CheckConstraint("NOT enabled OR (robots_status = 'allowed' AND terms_status = 'allowed' AND access_status = 'reviewed' AND scope != 'excluded' AND (kind = 'primary_candidate' OR (kind = 'secondary' AND slug IN ('spbcult','visit-petersburg'))))", name="source_enable_gate"),
    )


class RawSnapshot(Record, Base):
    __tablename__ = "raw_snapshots"
    source_id: Mapped[UUID] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"), index=True)
    requested_url: Mapped[str] = mapped_column(Text)
    final_url: Mapped[str] = mapped_column(Text)
    fetched_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    http_status: Mapped[int] = mapped_column(Integer)
    content_type: Mapped[str] = mapped_column(String(120))
    body: Mapped[str] = mapped_column(Text)
    sha256: Mapped[str] = mapped_column(String(64))
    response_metadata: Mapped[dict] = mapped_column(JSONB, default=dict)
    __table_args__ = (
        UniqueConstraint("source_id", "final_url", "sha256", name="uq_snapshot_content"),
        CheckConstraint("http_status BETWEEN 100 AND 599", name="snapshot_http_status"),
        CheckConstraint("sha256 ~ '^[0-9a-f]{64}$'", name="snapshot_hash"),
        CheckConstraint("sha256 = encode(sha256(convert_to(body, 'UTF8')), 'hex')", name="snapshot_body_hash"),
        CheckConstraint("octet_length(body) <= CASE WHEN final_url = 'https://letsdancestudios.ru/' THEN 5242880 ELSE 2097152 END", name="snapshot_size"),
    )


class Candidate(Record, Base):
    __tablename__ = "candidates"
    snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("raw_snapshots.id", ondelete="RESTRICT"), index=True)
    previous_id: Mapped[UUID | None] = mapped_column(ForeignKey("candidates.id", ondelete="RESTRICT"))
    extractor: Mapped[str] = mapped_column(String(120))
    schema_version: Mapped[int] = mapped_column(Integer, default=1)
    payload: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (CheckConstraint("schema_version > 0", name="candidate_schema_version"),)


class Evidence(Record, Base):
    __tablename__ = "evidence"
    candidate_id: Mapped[UUID] = mapped_column(ForeignKey("candidates.id", ondelete="RESTRICT"), index=True)
    snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("raw_snapshots.id", ondelete="RESTRICT"))
    field_path: Mapped[str] = mapped_column(String(200))
    locator: Mapped[str] = mapped_column(Text)
    excerpt: Mapped[str] = mapped_column(Text)
    __table_args__ = (CheckConstraint("length(field_path) > 0 AND length(locator) > 0 AND length(excerpt) > 0", name="evidence_nonempty"),)


class ValidationRun(Record, Base):
    __tablename__ = "validation_runs"
    candidate_id: Mapped[UUID] = mapped_column(ForeignKey("candidates.id", ondelete="RESTRICT"), index=True)
    validator_version: Mapped[str] = mapped_column(String(80))
    passed: Mapped[bool] = mapped_column(Boolean)
    issues: Mapped[list] = mapped_column(JSONB)
    __table_args__ = (
        UniqueConstraint("id", "candidate_id", "passed", name="uq_validation_gate"),
        CheckConstraint("jsonb_typeof(issues) = 'array' AND (NOT passed OR jsonb_array_length(issues) = 0)", name="validation_issues"),
    )


class ReviewDecision(Record, Base):
    __tablename__ = "review_decisions"
    candidate_id: Mapped[UUID] = mapped_column(ForeignKey("candidates.id", ondelete="RESTRICT"), index=True)
    decision: Mapped[str] = mapped_column(String(16))
    reviewer: Mapped[str] = mapped_column(String(120))
    reason: Mapped[str] = mapped_column(Text)
    __table_args__ = (
        UniqueConstraint("id", "candidate_id", "decision", name="uq_review_gate"),
        CheckConstraint("decision IN ('approved','rejected') AND length(trim(reviewer)) > 0 AND length(trim(reason)) > 0", name="review_decision"),
    )


class Event(Record, Base):
    """Identity only. No public data until a Publication exists."""
    __tablename__ = "events"


class OfferPublication(Record, Base):
    """Source-backed listing; nullable facts remain explicitly unknown.

    This does not create fully confirmed booking sessions.
    """
    __tablename__ = 'offer_publications'
    candidate_id: Mapped[UUID] = mapped_column(ForeignKey('candidates.id',ondelete='RESTRICT'),unique=True)
    validation_id: Mapped[UUID] = mapped_column()
    validation_passed: Mapped[bool] = mapped_column(Boolean)
    published_by: Mapped[str] = mapped_column(String(120))
    mode: Mapped[str] = mapped_column(String(16))
    reason: Mapped[str] = mapped_column(Text)
    __table_args__ = (CheckConstraint("mode IN ('automatic','editor') AND length(trim(published_by)) > 0 AND length(trim(reason)) > 0",name='offer_publication_actor'),
        ForeignKeyConstraint(['validation_id','candidate_id','validation_passed'],['validation_runs.id','validation_runs.candidate_id','validation_runs.passed'],ondelete='RESTRICT'))


class Publication(Record, Base):
    __tablename__ = "publications"
    event_id: Mapped[UUID] = mapped_column(ForeignKey("events.id", ondelete="RESTRICT"), index=True)
    version: Mapped[int] = mapped_column(Integer)
    candidate_id: Mapped[UUID] = mapped_column(ForeignKey("candidates.id", ondelete="RESTRICT"), unique=True)
    validation_id: Mapped[UUID] = mapped_column()
    validation_passed: Mapped[bool] = mapped_column(Boolean)
    review_id: Mapped[UUID] = mapped_column()
    review_decision: Mapped[str] = mapped_column(String(16))
    published_by: Mapped[str] = mapped_column(String(120))
    __table_args__ = (
        UniqueConstraint("event_id", "version", name="uq_event_version"),
        CheckConstraint("version > 0 AND validation_passed AND review_decision = 'approved' AND length(trim(published_by)) > 0", name="publication_gate"),
        ForeignKeyConstraint(["validation_id", "candidate_id", "validation_passed"], ["validation_runs.id", "validation_runs.candidate_id", "validation_runs.passed"], ondelete="RESTRICT"),
        ForeignKeyConstraint(["review_id", "candidate_id", "review_decision"], ["review_decisions.id", "review_decisions.candidate_id", "review_decisions.decision"], ondelete="RESTRICT"),
    )


class Session(Record, Base):
    __tablename__ = "sessions"
    publication_id: Mapped[UUID] = mapped_column(ForeignKey("publications.id", ondelete="RESTRICT"), index=True)
    source_session_key: Mapped[str] = mapped_column(Text)
    starts_on: Mapped[date] = mapped_column(Date)
    ends_on: Mapped[date | None] = mapped_column(Date)
    starts_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    ends_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    timezone: Mapped[str] = mapped_column(String(64), default="Europe/Moscow")
    original_schedule: Mapped[str] = mapped_column(Text)
    city: Mapped[str] = mapped_column(Text)
    address: Mapped[str] = mapped_column(Text)
    price_kind: Mapped[str] = mapped_column(String(16))
    price_min: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    price_max: Mapped[Decimal | None] = mapped_column(Numeric(12, 2))
    currency: Mapped[str | None] = mapped_column(String(3))
    __table_args__ = (
        UniqueConstraint("publication_id", "source_session_key", name="uq_publication_session_key"),
        CheckConstraint("timezone = 'Europe/Moscow' AND city = 'Санкт-Петербург' AND length(trim(address)) > 0", name="session_location"),
        CheckConstraint("ends_on IS NULL OR ends_on >= starts_on", name="session_dates"),
        CheckConstraint("(ends_at IS NULL OR (starts_at IS NOT NULL AND ends_at >= starts_at)) AND (starts_at IS NULL OR (starts_at AT TIME ZONE 'Europe/Moscow')::date = starts_on) AND (ends_at IS NULL OR (ends_at AT TIME ZONE 'Europe/Moscow')::date = COALESCE(ends_on, starts_on))", name="session_times"),
        CheckConstraint("(price_kind = 'unknown' AND price_min IS NULL AND price_max IS NULL AND currency IS NULL) OR (price_kind = 'free' AND price_min IS NOT NULL AND price_max IS NOT NULL AND currency IS NOT NULL AND price_min = 0 AND price_max = 0 AND currency = 'RUB') OR (price_kind = 'paid' AND price_min IS NOT NULL AND currency IS NOT NULL AND price_min > 0 AND (price_max IS NULL OR price_max >= price_min) AND currency = 'RUB')", name="session_price"),
    )


class AuditEntry(Record, Base):
    __tablename__ = "audit_entries"
    entity_type: Mapped[str] = mapped_column(String(80))
    entity_id: Mapped[UUID] = mapped_column(index=True)
    action: Mapped[str] = mapped_column(String(80))
    actor: Mapped[str] = mapped_column(String(120))
    details: Mapped[dict] = mapped_column(JSONB)


class SourcePolicyReview(Record, Base):
    __tablename__ = "source_policy_reviews"
    source_id: Mapped[UUID] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"), index=True)
    reviewer: Mapped[str] = mapped_column(String(120))
    expires_at: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    allowed_urls: Mapped[list] = mapped_column(JSONB)
    evidence: Mapped[dict] = mapped_column(JSONB)
    terms_note: Mapped[str] = mapped_column(Text)
    __table_args__ = (
        CheckConstraint("(expires_at IS NULL OR expires_at > created_at) AND length(trim(reviewer)) > 0 AND length(trim(terms_note)) > 0", name="policy_review_valid"),
        CheckConstraint("jsonb_typeof(allowed_urls) = 'array' AND jsonb_array_length(allowed_urls) > 0", name="policy_urls"),
    )


class IngestedItem(Record, Base):
    """Verbatim observations, not normalized or publishable events."""
    __tablename__ = "ingested_items"
    snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("raw_snapshots.id", ondelete="RESTRICT"), index=True)
    adapter_version: Mapped[str] = mapped_column(String(80))
    source_key: Mapped[str] = mapped_column(Text)
    title_text: Mapped[str] = mapped_column(Text)
    schedule_text: Mapped[str | None] = mapped_column(Text)
    detail_url: Mapped[str | None] = mapped_column(Text)
    locators: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (
        UniqueConstraint("snapshot_id", "adapter_version", "source_key", name="uq_ingested_item"),
        CheckConstraint("length(trim(title_text)) > 0 AND length(trim(source_key)) > 0", name="ingested_item_text"),
    )


class IngestionRun(Record, Base):
    __tablename__ = "ingestion_runs"
    source_id: Mapped[UUID] = mapped_column(ForeignKey("sources.id", ondelete="RESTRICT"), index=True)
    snapshot_id: Mapped[UUID | None] = mapped_column(ForeignKey("raw_snapshots.id", ondelete="RESTRICT"))
    policy_review_id: Mapped[UUID | None] = mapped_column(ForeignKey("source_policy_reviews.id", ondelete="RESTRICT"))
    started_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    finished_at: Mapped[datetime] = mapped_column(DateTime(timezone=True))
    status: Mapped[str] = mapped_column(String(24))
    code: Mapped[str] = mapped_column(String(80))
    task_id: Mapped[str | None] = mapped_column(String(120))
    item_count: Mapped[int] = mapped_column(Integer, default=0)
    __table_args__ = (
        CheckConstraint("status IN ('success','unchanged','blocked','deferred','error') AND finished_at >= started_at AND item_count >= 0", name="ingestion_run_state"),
    )


class NormalizationRun(Record, Base):
    __tablename__ = "normalization_runs"
    item_id: Mapped[UUID] = mapped_column(ForeignKey("ingested_items.id", ondelete="RESTRICT"), index=True)
    candidate_id: Mapped[UUID] = mapped_column(ForeignKey("candidates.id", ondelete="RESTRICT"), unique=True)
    validation_id: Mapped[UUID] = mapped_column(ForeignKey("validation_runs.id", ondelete="RESTRICT"), unique=True)
    fingerprint: Mapped[str] = mapped_column(String(64))
    normalizer_version: Mapped[str] = mapped_column(String(120))
    context: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (UniqueConstraint("item_id", "fingerprint", name="uq_normalization_input"),)


class AiReservation(Record, Base):
    """Charged conservatively even after crash/timeout; never silently refunded."""
    __tablename__ = "ai_reservations"
    item_id: Mapped[UUID] = mapped_column(ForeignKey("ingested_items.id", ondelete="RESTRICT"), index=True)
    request_hash: Mapped[str] = mapped_column(String(64))
    attempt: Mapped[int] = mapped_column(Integer)
    budget_day: Mapped[date] = mapped_column(Date, index=True)
    model: Mapped[str] = mapped_column(String(120))
    reserved_usd: Mapped[Decimal] = mapped_column(Numeric(16, 8))
    input_byte_limit: Mapped[int] = mapped_column(Integer)
    max_output_tokens: Mapped[int] = mapped_column(Integer)
    __table_args__ = (
        UniqueConstraint("item_id", "request_hash", "attempt", name="uq_ai_attempt"),
        CheckConstraint("attempt BETWEEN 1 AND 2 AND reserved_usd > 0 AND input_byte_limit > 0 AND max_output_tokens > 0", name="ai_reservation_limits"),
    )


class AiOutcome(Record, Base):
    __tablename__ = "ai_outcomes"
    reservation_id: Mapped[UUID] = mapped_column(ForeignKey("ai_reservations.id", ondelete="RESTRICT"), unique=True)
    status: Mapped[str] = mapped_column(String(24))
    code: Mapped[str] = mapped_column(String(80))
    response_id: Mapped[str | None] = mapped_column(String(200))
    usage: Mapped[dict] = mapped_column(JSONB)
    selection: Mapped[dict | None] = mapped_column(JSONB)
    __table_args__ = (CheckConstraint("status IN ('success','refused','incomplete','error','invalid')", name="ai_outcome_status"),)


class PipelineJob(Record, Base):
    """Mutable delivery state; immutable attempts preserve delivery history."""
    __tablename__ = "pipeline_jobs"
    ingestion_run_id: Mapped[UUID] = mapped_column(ForeignKey("ingestion_runs.id", ondelete="RESTRICT"), unique=True)
    snapshot_id: Mapped[UUID] = mapped_column(ForeignKey("raw_snapshots.id", ondelete="RESTRICT"), index=True)
    state: Mapped[str] = mapped_column(String(16), default="pending", index=True)
    attempts: Mapped[int] = mapped_column(Integer, default=0)
    available_at: Mapped[datetime] = mapped_column(DateTime(timezone=True), server_default=func.now())
    lease_until: Mapped[datetime | None] = mapped_column(DateTime(timezone=True))
    last_error: Mapped[str | None] = mapped_column(String(80))
    __table_args__ = (CheckConstraint("state IN ('pending','queued','done','failed') AND attempts >= 0", name="pipeline_job_state"),)


class PipelineAttempt(Record, Base):
    __tablename__ = "pipeline_attempts"
    job_id: Mapped[UUID] = mapped_column(ForeignKey("pipeline_jobs.id", ondelete="RESTRICT"), index=True)
    status: Mapped[str] = mapped_column(String(16))
    code: Mapped[str] = mapped_column(String(80))
    details: Mapped[dict] = mapped_column(JSONB)
    __table_args__ = (CheckConstraint("status IN ('queued','success','error','recovered','retried')", name="pipeline_attempt_status"),)
