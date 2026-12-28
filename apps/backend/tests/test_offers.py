import os
from datetime import datetime,timedelta,timezone
import pytest
from sqlalchemy import select,func
from app.models import (IngestedItem,OfferPublication,ReviewDecision,AuditEntry,ValidationRun,Candidate,NormalizationRun)
from app.normalization import service
from app.ingestion.collector import collect
from app import editor,offers
from tests.test_ingestion_database import collector_db
from tests.test_editor import access

pytestmark=pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires isolated PostgreSQL')


def prepare(factory,monkeypatch):
    monkeypatch.setattr(service,'Session',factory)
    monkeypatch.setattr(editor,'Session',factory)
    monkeypatch.setattr(offers,'Session',factory)
    collect('levashovsky')
    with factory() as db:identifier=db.scalar(select(IngestedItem.id))
    return service.normalize_item(identifier)


def advertising_revision(factory,result,code='advertising_review_required'):
    with factory() as db,db.begin():
        old=db.get(Candidate,result.candidate_id)
        run=db.scalar(select(NormalizationRun).where(NormalizationRun.candidate_id==old.id))
        original=db.get(ValidationRun,run.validation_id)
        candidate=Candidate(snapshot_id=old.snapshot_id,previous_id=old.id,schema_version=2,
            extractor='TEST ONLY',payload=old.payload,created_at=datetime.now(timezone.utc)+timedelta(seconds=1))
        db.add(candidate);db.flush()
        validation=ValidationRun(candidate_id=candidate.id,validator_version='TEST ONLY',passed=False,
            issues=original.issues+[{'code':code,'field_path':'offer_policy'}])
        db.add(validation);db.flush()
        db.add(NormalizationRun(item_id=run.item_id,candidate_id=candidate.id,validation_id=validation.id,
            fingerprint='TEST ONLY '+str(candidate.id),normalizer_version='TEST ONLY',context={}))
        return candidate.id


def test_non_advertising_is_published_with_unknown_facts_not_in_moderation(collector_db,monkeypatch,access):
    factory,_=collector_db
    result=prepare(factory,monkeypatch)
    assert not result.passed  # Full booking-session validation remains strict.
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(OfferPublication))==1
    rows=access.get('/events').json()
    assert len(rows)==1 and rows[0]['proposal']['sessions'][0]['starts_on']=='2026-11-14'
    assert 'schedule_year_policy' in rows[0]['proposal']['missing_reasons']
    assert rows[0]['proposal']['sessions'][0]['address'] is None
    headers={'Authorization':'Bearer '+'e'*40}
    assert access.get('/editor/candidates',headers=headers).json()==[]
    service.normalize_item(next_item(factory))
    with factory() as db:assert db.scalar(select(func.count()).select_from(OfferPublication))==1


def next_item(factory):
    with factory() as db:return db.scalar(select(IngestedItem.id))


def test_advertising_stays_hidden_until_authenticated_editor_publishes(collector_db,monkeypatch,access):
    factory,_=collector_db
    result=prepare(factory,monkeypatch)
    identifier=advertising_revision(factory,result)
    with factory() as db,db.begin():assert offers.publish_automatic(db,identifier) is None
    assert access.get('/events').json()==[]  # Old published version cannot bypass new ad review.
    headers={'Authorization':'Bearer '+'e'*40}
    queue=access.get('/editor/candidates',headers=headers).json()
    assert len(queue)==1 and queue[0]['candidate_id']==str(identifier)
    url=f'/editor/candidates/{identifier}/publish'
    assert access.post(url,json={'reason':'Checked advertising'}).status_code==401
    assert access.post(url,headers=headers,json={'reason':'   '}).status_code==409
    first=access.post(url,headers=headers,json={'reason':'Checked: this is a cultural partnership'})
    assert first.status_code==200
    assert access.post(url,headers=headers,json={'reason':'Already checked'}).json()==first.json()
    assert access.get('/editor/candidates',headers=headers).json()==[]
    assert len(access.get('/events').json())==1
    with factory() as db:
        assert db.scalar(select(ReviewDecision)).decision=='approved'
        assert db.scalar(select(func.count()).select_from(AuditEntry).where(AuditEntry.action=='published'))==2


def test_rejection_and_hard_fact_errors_cannot_be_overridden_by_publish(collector_db,monkeypatch,access):
    factory,_=collector_db
    result=prepare(factory,monkeypatch)
    identifier=advertising_revision(factory,result,'invalid_date_or_time')
    headers={'Authorization':'Bearer '+'e'*40}
    assert access.post(f'/editor/candidates/{identifier}/publish',headers=headers,json={'reason':'Try override invalid facts'}).status_code==409
    identifier=advertising_revision(factory,result)
    assert access.post(f'/editor/candidates/{identifier}/reject',headers=headers,json={'reason':'Actual service advertisement'}).status_code==200
    assert access.post(f'/editor/candidates/{identifier}/publish',headers=headers,json={'reason':'Try publish rejected candidate'}).status_code==409


def test_rejection_of_a_published_version_hides_it_and_prevents_republication(collector_db,monkeypatch,access):
    factory,_=collector_db
    result=prepare(factory,monkeypatch)
    rows=access.get('/events').json()
    assert len(rows)==1
    favorites={'id':rows[0]['id']}
    with monkeypatch.context() as patch:
        def expired(*args):
            raise ValueError('event_in_past')
        patch.setattr(offers,'ensure_current',expired)
        assert access.get('/events').json()==[]
        assert [row['id'] for row in access.get('/events/favorites',params=favorites).json()]==[favorites['id']]
    headers={'Authorization':'Bearer '+'e'*40}
    assert access.post(f'/editor/candidates/{result.candidate_id}/reject',headers=headers,json={'reason':'Additional review found a problem'}).status_code==200
    assert access.get('/events').json()==[]
    assert access.get('/events/favorites',params=favorites).json()==[]
    assert access.post(f'/editor/candidates/{result.candidate_id}/publish',headers=headers,json={'reason':'Try to override rejection'}).status_code==409


def test_public_catalog_skips_cached_html_query_and_does_not_hide_rejection(collector_db,monkeypatch,access):
    from sqlalchemy import event
    from app.db import engine
    factory,_=collector_db
    result=prepare(factory,monkeypatch)
    queries=[]
    def count(*args):
        if args[2].lstrip().upper().startswith("SELECT"):queries.append(1)
    event.listen(engine,'before_cursor_execute',count)
    try:
        first=offers.public_offers();assert len(first)==1 and len(queries)==3
        queries.clear();assert offers.public_offers()==first and len(queries)==2
        with factory() as db,db.begin():
            db.add(ReviewDecision(candidate_id=result.candidate_id,decision='rejected',reviewer='test-only',reason='Test cached presentation cannot bypass rejection'))
        assert offers.public_offers()==[]
    finally:event.remove(engine,'before_cursor_execute',count)
