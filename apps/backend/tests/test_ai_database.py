import json
import os
from decimal import Decimal
import httpx
import pytest
from pydantic import SecretStr
from sqlalchemy import select,func
from app.models import AiOutcome,AiReservation,IngestedItem
from app.ingestion.collector import collect
from app.normalization import ai
from tests.test_ingestion_database import collector_db

pytestmark=pytest.mark.skipif(os.environ.get('RUN_DATABASE_TESTS')!='1',reason='Requires isolated PostgreSQL')


@pytest.fixture
def ai_env(collector_db,monkeypatch):
    factory,client=collector_db
    collect('levashovsky')
    with factory() as db:item=db.scalar(select(IngestedItem.id))
    monkeypatch.setattr(ai,'Session',factory)
    for key,value in {'openai_enabled':True,'openai_api_key':SecretStr('TEST-ONLY-SECRET'),
        'openai_model':'test-model','openai_daily_budget_usd':Decimal('1'),
        'openai_input_usd_per_million':Decimal('1'),'openai_output_usd_per_million':Decimal('1'),
        'openai_max_attempts':1}.items():monkeypatch.setattr(ai.settings,key,value)
    calls=[]
    def respond(response):
        def transport(request):
            calls.append(request)
            if isinstance(response,Exception):raise response
            return response
        monkeypatch.setattr(ai.httpx,'Client',lambda **kw:client(transport=httpx.MockTransport(transport)))
    return item,factory,calls,respond


def success():
    return httpx.Response(200,json={'id':'resp_test','status':'completed','usage':{'input_tokens':20,'output_tokens':10},
        'output':[{'content':[{'type':'output_text','text':json.dumps({'price':None,'city':None,'address':None})}]}]})


def test_success_is_cached_and_reserved(ai_env):
    item,factory,calls,respond=ai_env;respond(success())
    assert ai.select_quotes(item,'fixture').price is None
    ai.select_quotes(item,'fixture')
    assert len(calls)==1
    payload=json.loads(calls[0].content)
    assert payload['store'] is False and payload['text']['format']['strict'] is True
    with factory() as db:
        assert db.scalar(select(func.count()).select_from(AiReservation))==1
        assert db.scalar(select(AiOutcome)).status=='success'


@pytest.mark.parametrize('response,code,status',[
    (httpx.Response(429,text='SECRET ERROR'),'http_429','error'),
    (httpx.Response(500,text='SECRET ERROR'),'http_server_error','error'),
    (httpx.Response(200,json={'status':'incomplete'}),'ai_incomplete','incomplete'),
    (httpx.Response(200,json={'status':'completed','output':[{'content':[{'type':'refusal'}]}]}),'ai_refused','refused'),
    (httpx.Response(200,text='not json'),'ai_invalid_response','invalid'),
    (httpx.ReadTimeout('SECRET ERROR'),'network_error','error'),
    (httpx.Response(200,json={'status':'completed','output':[{'content':[{'type':'output_text','text':'{"price":42}'}]}]}),'ai_invalid_response','invalid'),
])
def test_failures_are_sanitized_and_keep_reservation(ai_env,response,code,status):
    item,factory,calls,respond=ai_env;respond(response)
    with pytest.raises(ai.AiBlocked) as error:ai.select_quotes(item,'fixture')
    assert str(error.value)==code and 'SECRET' not in str(error.value)
    with factory() as db:
        assert db.scalar(select(func.sum(AiReservation.reserved_usd)))>0
        outcome=db.scalar(select(AiOutcome))
        assert outcome.status==status and outcome.selection is None


def test_budget_and_input_limit_block_before_request(ai_env,monkeypatch):
    item,factory,calls,respond=ai_env;respond(success())
    monkeypatch.setattr(ai.settings,'openai_daily_budget_usd',Decimal('.00000001'))
    with pytest.raises(ai.AiBlocked,match='ai_daily_budget_exhausted'):ai.select_quotes(item,'fixture')
    assert not calls
    monkeypatch.setattr(ai.settings,'openai_max_input_bytes',100)
    with pytest.raises(ai.AiBlocked,match='ai_input_too_large'):ai.select_quotes(item,'x'*101)
    with factory() as db:assert db.scalar(select(func.count()).select_from(AiReservation))==0


def test_uncertain_outcome_is_not_retried(ai_env):
    item,factory,calls,respond=ai_env;respond(success())
    ai.select_quotes(item,'fixture')
    with factory() as db,db.begin():
        original=db.scalar(select(AiReservation))
        db.add(AiReservation(item_id=item,request_hash=original.request_hash,attempt=2,budget_day=original.budget_day,
            model=original.model,reserved_usd=original.reserved_usd,input_byte_limit=original.input_byte_limit,max_output_tokens=original.max_output_tokens))
    with pytest.raises(ai.AiBlocked,match='ai_attempt_pending_or_uncertain'):ai.select_quotes(item,'fixture')
    assert len(calls)==1


def test_manual_retry_is_bounded(ai_env,monkeypatch):
    item,factory,calls,respond=ai_env;respond(httpx.Response(500))
    monkeypatch.setattr(ai.settings,'openai_max_attempts',2)
    for _ in range(2):
        with pytest.raises(ai.AiBlocked,match='http_server_error'):ai.select_quotes(item,'fixture')
    with pytest.raises(ai.AiBlocked,match='ai_attempt_limit'):ai.select_quotes(item,'fixture')
    assert len(calls)==2
