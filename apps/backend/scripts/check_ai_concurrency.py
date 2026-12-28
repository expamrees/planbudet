"""Only in the disposable test database; HTTP is replaced by MockTransport."""
import hashlib,json,os
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime,timezone
from decimal import Decimal
from threading import Barrier,Lock
from uuid import uuid4
import httpx
from pydantic import SecretStr
from sqlalchemy import select,func
from sqlalchemy.orm import Session
from app.db import engine
from app.models import AiReservation,IngestedItem,RawSnapshot,Source
from app.normalization import ai


def main():
    if os.environ.get('RUN_DATABASE_TESTS')!='1' or not engine.url.database.startswith('culture_test_'):
        raise RuntimeError('Only disposable test databases are allowed')
    with Session(engine) as db,db.begin():
        source=db.scalar(select(Source).limit(1));body='TEST ONLY '+str(uuid4())
        snapshot=RawSnapshot(source_id=source.id,requested_url='https://example.org/test',final_url='https://example.org/test',
            fetched_at=datetime.now(timezone.utc),http_status=200,content_type='text/html',body=body,sha256=hashlib.sha256(body.encode()).hexdigest())
        db.add(snapshot);db.flush()
        item=IngestedItem(snapshot_id=snapshot.id,adapter_version='test',source_key='test',title_text='TEST ONLY',locators={})
        db.add(item);db.flush();identifier=item.id
    ai.settings.openai_enabled=True;ai.settings.openai_api_key=SecretStr('TEST ONLY')
    ai.settings.openai_model='test';ai.settings.openai_daily_budget_usd=Decimal('.01')
    ai.settings.openai_input_usd_per_million=Decimal(1);ai.settings.openai_output_usd_per_million=Decimal(1)
    original=httpx.Client;calls=[];lock=Lock();barrier=Barrier(2)
    def transport(request):
        with lock:calls.append(1)
        return httpx.Response(200,json={'status':'completed','output':[{'content':[{'type':'output_text',
            'text':json.dumps({'price':None,'city':None,'address':None})}]}]})
    ai.httpx.Client=lambda **kwargs:original(transport=httpx.MockTransport(transport))
    def attempt(index):
        barrier.wait(timeout=10)
        try:ai.select_quotes(identifier,'test '+str(index));return 'success'
        except ai.AiBlocked as error:return str(error)
    try:
        with ThreadPoolExecutor(max_workers=2) as executor:results=list(executor.map(attempt,[0,1]))
        assert sorted(results)==['ai_daily_budget_exhausted','success'],results
        assert len(calls)==1
        with Session(engine) as db:
            amount=db.scalar(select(func.sum(AiReservation.reserved_usd)))
            assert 0<amount<=Decimal('.01')
        print('Concurrent AI budget: PASS; 2 contenders, 1 mocked request; no external network')
    finally:ai.httpx.Client=original


if __name__=='__main__':main()
