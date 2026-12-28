from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
from zoneinfo import ZoneInfo
import os
import pytest
from sqlalchemy import select
from app.ingestion.policy import review_is_current
from app.worker import celery_app
from app.models import Source,SourcePolicyReview
from app.ingestion.collector import collect
from tests.test_ingestion_database import collector_db


def test_explicit_permanent_approval_does_not_expire_next_day():
    now=datetime.now(timezone.utc)
    assert review_is_current(SimpleNamespace(expires_at=None),now+timedelta(days=100))
    assert not review_is_current(SimpleNamespace(expires_at=now),now+timedelta(days=1))
    assert not review_is_current(None,now)


def test_daily_schedule_waits_until_next_moscow_morning(monkeypatch):
    schedule=celery_app.conf.beat_schedule['collect-enabled-daily']['schedule']
    zone=ZoneInfo('Europe/Moscow')
    monkeypatch.setattr(schedule,'nowfun',lambda:datetime(2026,11,4,12,tzinfo=zone))
    due=schedule.is_due(datetime(2026,11,4,4,tzinfo=zone))
    assert not due.is_due and 57599<=due.next<=57601
    assert not any('six-hours' in name for name in celery_app.conf.beat_schedule)


@pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires isolated PostgreSQL')
def test_permanent_operator_approval_still_checks_live_robots(collector_db,monkeypatch):
    import httpx
    from app.ingestion import collector
    factory,client=collector_db
    with factory() as db,db.begin():
        source=db.scalar(select(Source))
        db.add(SourcePolicyReview(source_id=source.id,reviewer='TEST permanent operator',expires_at=None,
            created_at=datetime.now(timezone.utc),allowed_urls=[source.fetch_url],evidence={'TEST':True},terms_note='TEST ONLY'))
    calls=[]
    def transport(request):
        calls.append(request.url.path)
        return httpx.Response(200,text='User-Agent: *\nDisallow: /',headers={'content-type':'text/plain'})
    monkeypatch.setattr(collector.httpx,'Client',lambda **kwargs:client(transport=httpx.MockTransport(transport)))
    result=collect('levashovsky')
    assert result.code=='robots_denied' and calls==['/robots.txt']
