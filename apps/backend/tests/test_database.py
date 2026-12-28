"""Run only against a disposable database prepared by scripts/check_stage2.py."""
import hashlib
import os
from datetime import date, datetime, timezone
from decimal import Decimal
from uuid import uuid4

import pytest
from sqlalchemy import select, text, update
from sqlalchemy.exc import DBAPIError
from sqlalchemy.orm import Session as DBSession

from app.db import engine
from app.models import (AuditEntry, Candidate, Event, Publication, RawSnapshot,
                        ReviewDecision, Session, Source, ValidationRun)

pytestmark = pytest.mark.skipif(os.environ.get("RUN_DATABASE_TESTS") != "1", reason="Requires disposable PostgreSQL database")


@pytest.fixture
def db():
    connection = engine.connect()
    transaction = connection.begin()
    session = DBSession(bind=connection)
    try:
        yield session
    finally:
        session.close()
        if transaction.is_active:
            transaction.rollback()
        connection.close()


def candidate(db):
    source = Source(slug=str(uuid4()), name="TEST FIXTURE", submitted_url=f"https://example.org/{uuid4()}",
                    fetch_url="https://example.org/", kind="primary_candidate", scope="spb_candidate")
    db.add(source); db.flush()
    snapshot = RawSnapshot(source_id=source.id, requested_url=source.fetch_url,
                           final_url=source.fetch_url, fetched_at=datetime.now(timezone.utc),
                           http_status=200, content_type="text/html", body="TEST ONLY",
                           sha256=hashlib.sha256(b"TEST ONLY").hexdigest())
    db.add(snapshot); db.flush()
    row = Candidate(snapshot_id=snapshot.id, extractor="test", payload={"test_only": True})
    db.add(row); db.flush()
    return row


def publication(db, *, passed=True, decision="approved", other_candidate=False):
    row = candidate(db)
    other = candidate(db) if other_candidate else row
    validation = ValidationRun(candidate_id=other.id, validator_version="test", passed=passed, issues=[])
    review = ReviewDecision(candidate_id=row.id, decision=decision, reviewer="test-editor", reason="test fixture")
    event = Event()
    db.add_all([validation, review, event]); db.flush()
    result = Publication(event_id=event.id, version=1, candidate_id=row.id,
                         validation_id=validation.id, validation_passed=passed,
                         review_id=review.id, review_decision=decision, published_by="test-editor")
    db.add(result); db.flush()
    return result


@pytest.mark.parametrize("args", [{"passed":False}, {"decision":"rejected"}, {"other_candidate":True}])
def test_publication_requires_matching_successful_validation_and_review(db, args):
    with pytest.raises(DBAPIError): publication(db, **args)


def test_publication_cannot_forge_validation_success(db):
    row = candidate(db)
    validation = ValidationRun(candidate_id=row.id, validator_version="test", passed=False, issues=[])
    review = ReviewDecision(candidate_id=row.id, decision="approved", reviewer="test", reason="test")
    event = Event(); db.add_all([validation, review, event]); db.flush()
    db.add(Publication(event_id=event.id, version=1, candidate_id=row.id,
                       validation_id=validation.id, validation_passed=True,
                       review_id=review.id, review_decision="approved", published_by="test"))
    with pytest.raises(DBAPIError): db.flush()


@pytest.mark.parametrize("model,field,value", [
    (Candidate, "extractor", "changed"),
    (RawSnapshot, "body", "changed"),
    (AuditEntry, "actor", "changed"),
])
def test_history_cannot_be_overwritten(db, model, field, value):
    candidate(db)
    row = db.scalars(select(model)).first()
    with pytest.raises(DBAPIError): db.execute(update(model).where(model.id==row.id).values({field:value}))


def test_source_enable_gate_and_audit(db):
    row = candidate(db)
    snapshot = db.get(RawSnapshot, row.snapshot_id)
    source = db.get(Source, snapshot.source_id)
    assert db.scalars(select(AuditEntry).where(AuditEntry.entity_id==source.id)).first()
    source.enabled = True
    with pytest.raises(DBAPIError): db.flush()


def test_date_only_session_and_timezone_roundtrip(db):
    pub = publication(db)
    row = Session(publication_id=pub.id, source_session_key="date-only", starts_on=date(2026,11,4),
                  original_schedule="TEST", city="Санкт-Петербург", address="TEST ONLY",
                  price_kind="unknown")
    db.add(row); db.flush(); db.refresh(row)
    assert row.starts_at is None and row.price_min is None
    assert row.created_at.tzinfo is not None
    aware = Session(publication_id=pub.id, source_session_key="aware", starts_on=date(2026,11,4),
                    starts_at=datetime(2026,11,3,22,tzinfo=timezone.utc), original_schedule="TEST",
                    city="Санкт-Петербург", address="TEST ONLY", price_kind="free",
                    price_min=Decimal(0), price_max=Decimal(0), currency="RUB")
    db.add(aware); db.flush(); db.refresh(aware)
    assert aware.starts_at.astimezone(timezone.utc).hour == 22


@pytest.mark.parametrize("changes", [
    {"price_kind":"paid", "price_min":Decimal('-1'), "currency":"RUB"},
    {"price_kind":"paid", "price_min":Decimal('5'), "price_max":Decimal('1'), "currency":"RUB"},
    {"price_kind":"free", "price_min":None, "price_max":None},
    {"city":"Москва"},
    {"ends_on":date(2026,11,3)},
    {"starts_at":datetime(2026,11,4,23,tzinfo=timezone.utc)},
])
def test_database_rejects_invalid_published_sessions(db, changes):
    pub = publication(db)
    values=dict(publication_id=pub.id, source_session_key="invalid-fixture", starts_on=date(2026,11,4),
                original_schedule="TEST", city="Санкт-Петербург", address="TEST ONLY", price_kind="unknown")
    db.add(Session(**(values | changes)))
    with pytest.raises(DBAPIError): db.flush()


def test_snapshot_hash_matches_body(db):
    row = candidate(db)
    snap = db.get(RawSnapshot, row.snapshot_id)
    db.add(RawSnapshot(source_id=snap.source_id, requested_url=snap.requested_url, final_url=snap.final_url,
                       fetched_at=datetime.now(timezone.utc), http_status=200, content_type="text/html",
                       body="DIFFERENT", sha256=snap.sha256))
    with pytest.raises(DBAPIError): db.flush()
