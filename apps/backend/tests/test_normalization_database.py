import os
import pytest
from sqlalchemy import select,func
from app.models import Candidate,Evidence,IngestedItem,NormalizationRun,Publication,ValidationRun
from app.ingestion.collector import collect
from app.normalization import service,ai
from tests.test_ingestion_database import collector_db

pytestmark=pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires isolated PostgreSQL')


def test_real_observation_normalization_is_blocked_and_idempotent(collector_db,monkeypatch):
    factory,_=collector_db
    monkeypatch.setattr(service,'Session',factory)
    collect('levashovsky')
    with factory() as db:identifier=db.scalar(select(IngestedItem.id))
    first=service.normalize_item(identifier)
    second=service.normalize_item(identifier)
    assert first.passed is False and second.reused is True
    assert first.candidate_id==second.candidate_id
    assert 'missing_year' not in {issue.code for issue in first.issues}
    assert 'missing_price' in {issue.code for issue in first.issues}
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(NormalizationRun))==1
        assert db.scalar(select(func.count()).select_from(Candidate))==1
        payload=db.get(Candidate,first.candidate_id).payload
        assert payload['sessions'][0]['starts_on'].startswith('2026-')
        assert 'schedule_year_policy' in payload['missing_reasons']
        assert db.scalar(select(func.count()).select_from(Evidence))>=2
        assert db.get(ValidationRun,first.validation_id).passed is False
        assert db.scalar(select(func.count()).select_from(Publication))==0


def test_disabled_ai_never_calls_network(monkeypatch):
    monkeypatch.setattr(ai.settings,'openai_enabled',False)
    monkeypatch.setattr(ai.httpx,'Client',lambda **kwargs:pytest.fail('Disabled AI accessed network'))
    with pytest.raises(ai.AiBlocked,match='ai_disabled'):ai.select_quotes(None,'test')
