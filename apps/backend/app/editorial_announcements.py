"""Import an explicitly reviewed batch of announcements without network collection."""
import argparse
import hashlib
from datetime import datetime, timezone
from pathlib import Path
from typing import Literal
from urllib.parse import urlsplit

from pydantic import Field, HttpUrl, TypeAdapter
from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db import engine
from app.models import AuditEntry, Candidate, Evidence, IngestedItem, NormalizationRun, RawSnapshot, Source, ValidationRun
from app.normalization.contracts import PartialSession, Proposal
from app.normalization.parsing import parse_schedule
from app.offers import EDITORIAL_VERSION, ensure_current, publish_offer
from app.schemas import StrictModel


class Announcement(StrictModel):
    slug: str = Field(pattern=r'^[a-z0-9-]+$', max_length=80)
    organizer: str = Field(min_length=1)
    url: HttpUrl
    title: str = Field(min_length=1)
    schedule: str = Field(min_length=1)
    schedule_evidence: str = Field(min_length=1)
    city: Literal['Санкт-Петербург']
    admission: Literal['paid', 'free', 'unknown'] = 'unknown'
    admission_evidence: str | None = None
    adult_only: bool = False
    age_evidence: str | None = None


def prepare(row: Announcement, now: datetime) -> tuple[str, Proposal]:
    url = str(row.url)
    if row.url.scheme != 'https' or row.url.username or row.url.password:
        raise ValueError('An official HTTPS announcement URL is required')
    if (row.admission != 'unknown' and not row.admission_evidence) or (row.adult_only and not row.age_evidence):
        raise ValueError('Admission and age labels require source evidence')
    dates = parse_schedule(row.schedule)
    key = f'{url}|{dates["starts_on"]}|{dates["starts_at"] or ""}'
    proposal = Proposal(title=row.title, source_url=url, sessions=[
        PartialSession(source_session_key=key, original_schedule=row.schedule_evidence, city=row.city, **dates),
    ])
    ensure_current(proposal, now, now, editorial=True)
    return key, proposal


def import_batch(rows: list[Announcement], actor: str) -> list[tuple[str, str]]:
    now = datetime.now(timezone.utc)
    results = []
    with Session(engine) as db, db.begin():
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext('editorial-announcements'))"))
        for row in rows:
            try:
                key, proposal = prepare(row, now)
            except ValueError as error:
                if str(error) not in {'event_in_past', 'session_started_or_ended'}:
                    raise
                results.append((row.title, 'expired'))
                continue
            url = str(row.url)
            if db.scalar(select(IngestedItem.id).where(IngestedItem.adapter_version == EDITORIAL_VERSION,
                                                     IngestedItem.source_key == key).limit(1)):
                results.append((row.title, 'already_recorded'))
                continue
            source = db.scalar(select(Source).where(Source.slug == row.slug))
            if source is None:
                source = Source(slug=row.slug, name=row.organizer, submitted_url=url, fetch_url=url,
                    kind='primary_candidate', scope='spb_candidate', access_status='readable', enabled=False,
                    notes='Official announcement verified by editor. No network collection is configured.')
                db.add(source)
                db.flush()
            if source.name != row.organizer or urlsplit(source.submitted_url).netloc != row.url.host:
                raise ValueError(f'Unexpected organizer or host for {row.slug}')
            body = row.model_dump_json()
            digest = hashlib.sha256(body.encode()).hexdigest()
            snapshot = RawSnapshot(source_id=source.id, requested_url=url, final_url=url, fetched_at=now, http_status=200,
                content_type='application/json', body=body, sha256=digest,
                response_metadata={'purpose': 'editorial_transcription', 'reviewer': actor})
            db.add(snapshot)
            db.flush()
            item = IngestedItem(snapshot_id=snapshot.id, adapter_version=EDITORIAL_VERSION, source_key=key,
                title_text=row.title, schedule_text=row.schedule_evidence, detail_url=url,
                locators={'category_hint': 'business', 'editorial_admission': row.admission,
                          'editorial_age': '18+' if row.adult_only else ''})
            candidate = Candidate(snapshot_id=snapshot.id, extractor=EDITORIAL_VERSION, schema_version=2,
                                  payload=proposal.model_dump(mode='json'))
            db.add_all([item, candidate])
            db.flush()
            fields = {'title': row.title, 'sessions.0.original_schedule': row.schedule_evidence, 'sessions.0.city': row.city,
                      'admission': row.admission_evidence, 'age': row.age_evidence}
            db.add_all(Evidence(candidate_id=candidate.id, snapshot_id=snapshot.id, field_path=field,
                                locator='editorial-transcription', excerpt=value) for field, value in fields.items() if value)
            validation = ValidationRun(candidate_id=candidate.id, validator_version=EDITORIAL_VERSION, passed=True, issues=[])
            db.add(validation)
            db.flush()
            db.add(NormalizationRun(item_id=item.id, candidate_id=candidate.id, validation_id=validation.id,
                fingerprint=digest, normalizer_version=EDITORIAL_VERSION, context={'source_url': url, 'reviewer': actor}))
            db.add(AuditEntry(entity_type='candidate', entity_id=candidate.id, action='editorial_transcription',
                              actor=actor, details={'source_url': url}))
            db.flush()
            publish_offer(db, candidate.id, actor=actor, manual=True,
                          reason='Official event announcement and schedule verified by editor', now=now)
            results.append((row.title, 'published'))
    return results


if __name__ == '__main__':
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument('file', type=Path)
    parser.add_argument('--reviewer', required=True)
    args = parser.parse_args()
    if not args.reviewer.strip():
        parser.error('reviewer must not be blank')
    announcements = TypeAdapter(list[Announcement]).validate_json(args.file.read_bytes())
    for title, status in import_batch(announcements, args.reviewer.strip()):
        print(status, title)
