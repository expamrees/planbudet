import os
import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr
from sqlalchemy import select
from app.main import app
from app import editor
from app.models import IngestedItem,ReviewDecision
from app.normalization import service
from app.ingestion.collector import collect
from tests.test_ingestion_database import collector_db
from tests.test_pipeline import outbox


@pytest.fixture
def access(monkeypatch):
    monkeypatch.setattr(editor.settings,'editor_access_token',SecretStr('e'*40))
    monkeypatch.setattr(editor.settings,'publisher_access_token',SecretStr('p'*40))
    return TestClient(app)


def test_editor_api_requires_authentication(access):
    assert access.get('/editor/candidates').status_code==401
    assert access.get('/editor/pipeline').status_code==401
    assert access.post('/editor/candidates/00000000-0000-0000-0000-000000000000/reject',json={'reason':'test'}).status_code==401


@pytest.mark.parametrize('token,role',[('e'*40,'editor'),('p'*40,'publisher')])
def test_identity_is_assigned_by_server(access,token,role):
    result=access.get('/editor/me',headers={'Authorization':'Bearer '+token})
    assert result.status_code==200 and result.json()['role']==role
    assert token not in result.text


def test_missing_configuration_fails_closed(access,monkeypatch):
    monkeypatch.setattr(editor.settings,'editor_access_token',None)
    monkeypatch.setattr(editor.settings,'publisher_access_token',None)
    assert access.get('/editor/me').status_code==503


@pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires isolated PostgreSQL')
def test_failed_pipeline_job_requires_authenticated_retry(access,outbox,monkeypatch):
    from app.models import PipelineJob,PipelineAttempt
    factory,identifier=outbox;monkeypatch.setattr(editor,'Session',factory)
    with factory() as db,db.begin():
        job=db.get(PipelineJob,identifier);job.state='failed';job.attempts=5;job.last_error='normalization_error'
    endpoint=f'/editor/pipeline/{identifier}/retry'
    assert access.post(endpoint,json={'reason':'Retry test'}).status_code==401
    headers={'Authorization':'Bearer '+'e'*40}
    response=access.post(endpoint,headers=headers,json={'reason':'Retry test'})
    assert response.status_code==200 and response.json()['state']=='pending'
    assert access.post(endpoint,headers=headers,json={'reason':'Retry test'}).status_code==409
    with factory() as db:
        assert db.get(PipelineJob,identifier).attempts==0
        assert db.scalar(select(PipelineAttempt).where(PipelineAttempt.status=='retried')).details['actor']=='local-editor'


@pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires isolated PostgreSQL')
def test_editor_rejection_is_persisted_with_actor(access,collector_db,monkeypatch):
    factory,_=collector_db
    monkeypatch.setattr(editor,'Session',factory);monkeypatch.setattr(service,'Session',factory)
    collect('levashovsky')
    with factory() as db:identifier=db.scalar(select(IngestedItem.id))
    result=service.normalize_item(identifier)
    headers={'Authorization':'Bearer '+'e'*40}
    listing=access.get('/editor/candidates?moderation_only=false',headers=headers)
    assert listing.status_code==200 and listing.json()[0]['evidence']
    response=access.post(f'/editor/candidates/{result.candidate_id}/reject',headers=headers,json={'reason':'Missing explicit year'})
    assert response.status_code==200 and response.json()['reviewer']=='local-editor'
    with factory() as db:assert db.scalar(select(ReviewDecision)).decision=='rejected'
    assert access.post(f'/editor/candidates/{result.candidate_id}/reject',headers=headers,json={'reason':'   '}).status_code==422
    assert access.post(f'/editor/candidates/{result.candidate_id}/recheck',headers=headers,json={}).status_code==200
    updated=service.normalize_item(identifier,revision='test-revision')
    assert updated.candidate_id!=result.candidate_id
    latest=access.get('/editor/candidates?moderation_only=false',headers=headers).json()
    assert len(latest)==1 and latest[0]['candidate_id']==str(updated.candidate_id)
    assert latest[0]['queue_state']=='blocked'
    assert len(access.get('/editor/candidates?history=true',headers=headers).json())==2
