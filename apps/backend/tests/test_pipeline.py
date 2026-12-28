import os
from datetime import datetime,timedelta,timezone
from types import SimpleNamespace
import pytest
from sqlalchemy import select,func
from app import pipeline
from app.ingestion.collector import collect
from app.models import IngestionRun,PipelineAttempt,PipelineJob
from tests.test_ingestion_database import collector_db

pytestmark=pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires isolated PostgreSQL')


@pytest.fixture
def outbox(collector_db,monkeypatch):
    factory,_=collector_db
    monkeypatch.setattr(pipeline,'Session',factory)
    collect('levashovsky')
    with factory() as db:identifier=db.scalar(select(PipelineJob.id))
    return factory,identifier


def test_collection_and_durable_job_are_linked(outbox):
    factory,identifier=outbox
    with factory() as db:
        job=db.get(PipelineJob,identifier)
        run=db.get(IngestionRun,job.ingestion_run_id)
        assert job.state=='pending' and run.status=='success' and run.snapshot_id==job.snapshot_id


def test_success_and_duplicate_delivery_are_idempotent(outbox,monkeypatch):
    factory,identifier=outbox;sent=[];calls=[]
    monkeypatch.setattr(pipeline,'normalize_snapshot',lambda snapshot:(calls.append(snapshot) or [SimpleNamespace(passed=False,reused=False)]))
    assert pipeline.dispatch(sent.append)['delivered']==1
    assert pipeline.dispatch(sent.append)['claimed']==0
    result=pipeline.process(identifier)
    assert result['state']=='done' and result['processed']==1 and result['passed']==0
    assert pipeline.process(identifier)=={'state':'done'}
    assert len(calls)==1
    with factory() as db:assert db.scalar(select(func.count()).select_from(PipelineAttempt))==2


def test_broker_failure_does_not_lose_saved_work(outbox):
    factory,identifier=outbox;now=datetime.now(timezone.utc)
    def unavailable(identifier):raise RuntimeError('SECRET broker detail')
    assert pipeline.dispatch(unavailable,now=now)['delivered']==0
    with factory() as db:
        job=db.get(PipelineJob,identifier)
        assert job.state=='pending' and job.last_error=='broker_unavailable'
    assert pipeline.dispatch(lambda _:None,now=now)['claimed']==0
    assert pipeline.dispatch(lambda _:None,now=now+timedelta(seconds=61))['delivered']==1


def test_expired_lease_recovers_lost_worker(outbox):
    factory,identifier=outbox;now=datetime.now(timezone.utc)
    assert pipeline.dispatch(lambda _:None,now=now)['claimed']==1
    assert pipeline.dispatch(lambda _:None,now=now+timedelta(minutes=6))['claimed']==1
    with factory() as db:
        assert db.get(PipelineJob,identifier).attempts==2
        assert db.scalar(select(PipelineAttempt).where(PipelineAttempt.status=='recovered')).code=='lease_expired'


def test_failed_normalization_is_bounded_and_sanitized(outbox,monkeypatch):
    factory,identifier=outbox
    def failure(snapshot):raise RuntimeError('SECRET failure')
    monkeypatch.setattr(pipeline,'normalize_snapshot',failure)
    pipeline.dispatch(lambda _:None)
    with factory() as db,db.begin():db.get(PipelineJob,identifier).attempts=5
    assert pipeline.process(identifier)=={'state':'failed','code':'normalization_error'}
    assert pipeline.dispatch(lambda _:pytest.fail('Failed job should not be resent'))['claimed']==0
    with factory() as db:
        assert db.get(PipelineJob,identifier).last_error=='normalization_error'
