import os
from datetime import datetime,timedelta,timezone
from pathlib import Path
from uuid import uuid4
import httpx
import pytest
from sqlalchemy import func,select
from sqlalchemy.orm import Session as DBSession

from app.db import engine
from app.models import IngestedItem,IngestionRun,RawSnapshot,Source,SourcePolicyReview
from app.ingestion import collector
from tests.test_ingestion import FakeRedis

pytestmark=pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires isolated PostgreSQL')


@pytest.fixture
def collector_db(monkeypatch):
    connection=engine.connect();transaction=connection.begin()
    def session(*args,**kwargs):return DBSession(bind=connection,join_transaction_mode='create_savepoint')
    monkeypatch.setattr(collector,'Session',session)
    redis=FakeRedis()
    monkeypatch.setattr(collector.Redis,'from_url',lambda *a,**kw:redis)
    monkeypatch.setattr(collector.time,'sleep',lambda seconds:None)
    with session() as db,db.begin():
        row=Source(slug='levashovsky',name='TEST FIXTURE',submitted_url='https://levashovsky.ru/afisha',
                   fetch_url='https://levashovsky.ru/afisha',kind='primary_candidate',scope='spb_candidate',
                   enabled=True,robots_status='allowed',terms_status='allowed',access_status='reviewed')
        db.add(row);db.flush()
        db.add(SourcePolicyReview(source_id=row.id,reviewer='test-only',expires_at=datetime.now(timezone.utc)+timedelta(hours=1),
                                  allowed_urls=[row.fetch_url],evidence={'test_only':True},terms_note='fixture'))
    original_client=httpx.Client
    def transport(request):
        if request.url.path=='/robots.txt':return httpx.Response(200,text='User-agent: *\nAllow: /',headers={'content-type':'text/plain'})
        html=Path(__file__).with_name('fixtures').joinpath('levashovsky.html').read_text(encoding='utf-8')
        return httpx.Response(200,text=html,headers={'content-type':'text/html','set-cookie':'SECRET'})
    monkeypatch.setattr(collector.httpx,'Client',lambda **kwargs:original_client(transport=httpx.MockTransport(transport)))
    try:yield session,original_client
    finally:
        if transaction.is_active:transaction.rollback()
        connection.close()


def test_collection_deduplicates_content_and_logs_every_attempt(collector_db):
    session,_=collector_db
    first=collector.collect('levashovsky');second=collector.collect('levashovsky')
    assert first.status=='success' and first.item_count==2
    assert second.status=='unchanged' and second.item_count==0
    with session() as db:
        assert db.scalar(select(func.count()).select_from(RawSnapshot))==1
        assert db.scalar(select(func.count()).select_from(IngestedItem))==2
        assert db.scalar(select(func.count()).select_from(IngestionRun))==2
        snapshot=db.scalar(select(RawSnapshot))
        assert 'set-cookie' not in snapshot.response_metadata


def test_disabled_source_never_accesses_network(collector_db,monkeypatch):
    session,_=collector_db
    with session() as db,db.begin():
        source=db.scalar(select(Source));source.enabled=False
    monkeypatch.setattr(collector.httpx,'Client',lambda **kw:pytest.fail('Disabled source accessed network'))
    assert collector.collect('levashovsky').code=='source_disabled'


def test_403_disables_source_and_preserves_run(collector_db,monkeypatch):
    session,original_client=collector_db
    monkeypatch.setattr(collector.httpx,'Client',lambda **kw:original_client(transport=httpx.MockTransport(lambda r:httpx.Response(403))))
    result=collector.collect('levashovsky')
    assert result.status=='blocked' and result.code=='http_access_denied'
    with session() as db:
        assert db.scalar(select(Source)).enabled is False
        assert db.scalar(select(func.count()).select_from(IngestionRun))==1


def test_expired_policy_blocks_network(collector_db,monkeypatch):
    session,_=collector_db
    class Later(datetime):
        @classmethod
        def now(cls,tz=None):return datetime.now(tz)+timedelta(hours=2)
    monkeypatch.setattr(collector,'datetime',Later)
    monkeypatch.setattr(collector.httpx,'Client',lambda **kw:pytest.fail('Expired policy accessed network'))
    assert collector.collect('levashovsky').code=='policy_expired_or_missing'
    with session() as db:
        source=db.scalar(select(Source))
        assert source.enabled is False and source.access_status=='pending'


def test_robots_denial_stops_before_listing(collector_db,monkeypatch):
    session,original_client=collector_db
    calls=[]
    def transport(request):
        calls.append(request.url.path)
        return httpx.Response(200,text='User-agent: *\nDisallow: /',headers={'content-type':'text/plain'})
    monkeypatch.setattr(collector.httpx,'Client',lambda **kw:original_client(transport=httpx.MockTransport(transport)))
    assert collector.collect('levashovsky').code=='robots_denied'
    assert calls==['/robots.txt']
    with session() as db:assert db.scalar(select(Source)).enabled is False


def test_429_is_logged_as_deferred(collector_db,monkeypatch):
    session,original_client=collector_db
    def transport(request):
        if request.url.path=='/robots.txt':return httpx.Response(200,text='User-agent: *\nAllow: /',headers={'content-type':'text/plain'})
        return httpx.Response(429,headers={'retry-after':'7200'})
    monkeypatch.setattr(collector.httpx,'Client',lambda **kw:original_client(transport=httpx.MockTransport(transport)))
    result=collector.collect('levashovsky')
    assert result.status=='deferred' and result.retry_after==7200
    with session() as db:
        assert db.scalar(select(func.count()).select_from(RawSnapshot))==0
        assert db.scalar(select(Source)).enabled is True


def test_reviewed_multi_page_collection_preserves_each_response_and_job(collector_db,monkeypatch):
    from app.models import PipelineJob
    from app.ingestion.adapters import ADAPTERS
    session,_=collector_db;original=ADAPTERS['levashovsky']
    class Pages:
        url=original.url
        version='test-reviewed-pages-v1'
        def extra_urls(self,body):return ['https://levashovsky.ru/detail/one','https://levashovsky.ru/detail/two']
        def extract_page(self,body,url):
            items=original.extract(body)
            for item in items:item.source_key=url+'#'+item.source_key
            return items
    monkeypatch.setitem(ADAPTERS,'levashovsky',Pages())
    with session() as db,db.begin():
        # Policy reviews are immutable: issue a new one instead of rewriting it.
        source=db.scalar(select(Source));db.add(SourcePolicyReview(source_id=source.id,reviewer='test-only',
            expires_at=None,allowed_urls=[source.fetch_url,'https://levashovsky.ru/detail/'],
            evidence={'test_only':True},terms_note='Explicit reviewed detail prefix',
            created_at=datetime.now(timezone.utc)+timedelta(milliseconds=1)))
    result=collector.collect('levashovsky')
    assert result.status=='success' and result.item_count==6
    with session() as db:
        assert db.scalar(select(func.count()).select_from(RawSnapshot))==3
        assert db.scalar(select(func.count()).select_from(IngestedItem))==6
        assert db.scalar(select(func.count()).select_from(PipelineJob))==3
        assert db.scalar(select(func.count()).select_from(IngestionRun))==4
    result=collector.collect('levashovsky');assert result.status=='unchanged' and result.item_count==0
    with session() as db:
        assert db.scalar(select(func.count()).select_from(RawSnapshot))==3
        assert db.scalar(select(func.count()).select_from(IngestedItem))==6


def test_unreviewed_detail_plan_is_blocked_before_following_links(collector_db,monkeypatch):
    from app.ingestion.adapters import ADAPTERS
    original=ADAPTERS['levashovsky']
    class Pages:
        url=original.url
        def extra_urls(self,body):return ['https://levashovsky.ru/not-reviewed/']
    monkeypatch.setitem(ADAPTERS,'levashovsky',Pages())
    assert collector.collect('levashovsky').code=='page_not_reviewed'
