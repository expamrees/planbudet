"""Reconcile the newest discovery snapshots with published organizer records."""
import re
from collections import defaultdict
from datetime import datetime
from urllib.parse import urlsplit
from zoneinfo import ZoneInfo

from sqlalchemy import select, text
from sqlalchemy.orm import Session

from app.db import engine
from app.models import (AuditEntry, Candidate, IngestedItem, IngestionRun, NormalizationRun,
                        OfferPublication, RawSnapshot, ReviewDecision, Source)
from app.normalization.parsing import ParseBlocked, parse_schedule

CITY_FEEDS = ('spbcult', 'visit-petersburg', 'city-new-year')
# Cross-source matches verified on the organizer pages. Preserve exact source identities.
VERIFIED_ALIASES = {
    ('visit-petersburg.ru','/event/vystavka-ivan-ayvazovskiy'): ('rusmuseum','Айвазовский'),
    ('visit-petersburg.ru','/event/vystavka-ivan-shishkin-russkiy-les'): ('rusmuseum','Иван Шишкин. Русский лес'),
    ('visit-petersburg.ru','/event/vystavochnyy-proekt-kino-metafora-realnosti'):
        ('rosphoto','Валентин Серов Кино — метафора реальности'),
    ('spbcult.ru','/events/kalendar-sobytiy/sitar-v-peterburge-xix-mezhdunarodnyy-festival-24-oktyabrya-30-noyabrya-2026-goda-'):
        ('roerich-sitar','XIX Международный Фестиваль «Ситар в Петербурге»'),
}


def url_key(url):
    parts=urlsplit(url or '')
    return ((parts.hostname or '').removeprefix('www.'),parts.path.rstrip('/'),parts.query,parts.fragment)


def day_range(session):
    start=session.get('starts_on')
    return start,session.get('ends_on') or start


def session_matches(session,schedule,expected):
    if day_range(session)!=expected:
        return False
    for field in ('starts_at','ends_at'):
        stored=session.get(field)
        if (datetime.fromisoformat(stored) if stored else None)!=schedule[field]:
            return False
    return True


def reconcile_item(item, by_url, by_identity, today):
    key=url_key(item.detail_url)
    alias=VERIFIED_ALIASES.get(key[:2])
    try:
        schedule=parse_schedule(item.schedule_text)
    except ParseBlocked:
        schedule=None
    expected=tuple(str(day) for day in day_range(schedule)) if schedule else None
    matches=[]
    if key[0] and (expected or alias):
        candidates=by_url.get(key,[]) + (by_identity.get(alias,[]) if alias else [])
        for publication_id, sessions in candidates:
            if expected and not any(session_matches(session,schedule,expected) for session in sessions):
                continue
            matches.append(str(publication_id))
    if matches:
        return {'status':'already_published','publication_ids':sorted(set(matches))}
    if schedule and (schedule['ends_on'] or schedule['starts_on'])<today:
        return {'status':'expired'}
    return {'status':'needs_primary_verification'}


def reconcile_latest():
    """Record state changes without publishing or fetching unreviewed links."""
    with Session(engine) as db,db.begin():
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext('city-reconciliation'))"))
        snapshots=db.scalars(select(IngestionRun.snapshot_id).join(Source,Source.id==IngestionRun.source_id)
            .where(Source.slug.in_(CITY_FEEDS),IngestionRun.snapshot_id.is_not(None),
                   IngestionRun.status.in_(('success','unchanged')))
            .distinct(IngestionRun.source_id).order_by(IngestionRun.source_id,IngestionRun.finished_at.desc())).all()
        items=list(db.scalars(select(IngestedItem).where(IngestedItem.snapshot_id.in_(snapshots))))
        by_url=defaultdict(list)
        by_identity=defaultdict(list)
        published=db.execute(select(OfferPublication.id,Candidate.payload,IngestedItem.detail_url,Source.slug)
            .join(Candidate,OfferPublication.candidate_id==Candidate.id)
            .join(NormalizationRun,NormalizationRun.candidate_id==Candidate.id)
            .join(IngestedItem,NormalizationRun.item_id==IngestedItem.id)
            .join(RawSnapshot,Candidate.snapshot_id==RawSnapshot.id)
            .join(Source,RawSnapshot.source_id==Source.id)
            .where(~select(ReviewDecision.id).where(ReviewDecision.candidate_id==Candidate.id,
                ReviewDecision.decision=='rejected').exists()))
        for identifier,payload,url,slug in published:
            entry=identifier,payload.get('sessions',[])
            by_url[url_key(url)].append(entry)
            by_identity[slug,payload.get('title')].append(entry)
        latest=dict(db.execute(select(AuditEntry.entity_id,AuditEntry.details)
            .where(AuditEntry.entity_id.in_([item.id for item in items]),AuditEntry.action=='city_reconciled')
            .distinct(AuditEntry.entity_id).order_by(AuditEntry.entity_id,AuditEntry.created_at.desc(),AuditEntry.id.desc())).all())
        today=datetime.now(ZoneInfo('Europe/Moscow')).date()
        counts=defaultdict(int)
        for item in items:
            decision=reconcile_item(item,by_url,by_identity,today)
            counts[decision['status']]+=1
            if latest.get(item.id)!=decision:
                db.add(AuditEntry(entity_type='ingested_item',entity_id=item.id,action='city_reconciled',
                    actor='city-reconciliation',details=decision))
        return dict(counts)
