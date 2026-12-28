from datetime import datetime,date,timezone
from pathlib import Path
from types import SimpleNamespace
import httpx
import pytest
from bs4 import BeautifulSoup
from app.ingestion.adapters import ADAPTERS,LayoutChanged
from app.ingestion.collector import SafeFetcher,StopCollection
from app.normalization.engine import normalize,scope_for
from app.normalization.parsing import parse_schedule,clean
from tests.test_ingestion import FakeRedis

FIXTURES=Path(__file__).with_name('fixtures')
def html(name):return (FIXTURES/(name+'.html')).read_text(encoding='utf-8')

@pytest.mark.parametrize('slug,fixture,count',[
    ('dom-radio','dom-radio',4),('spbmuseum-external','spbmuseum-exhibitions',12),
    ('spbmuseum-external','spbmuseum-events',7),('botsad','botsad-detail0',1)])
def test_saved_official_markup_has_exact_scoped_evidence(slug,fixture,count):
    body=html(fixture);adapter=ADAPTERS[slug]
    items=adapter.extract_page(body,adapter.detail_prefix+'fixture') if slug=='botsad' else adapter.extract(body)
    assert len(items)==count and len({i.source_key for i in items})==count
    soup=BeautifulSoup(body,'html.parser')
    for item in items:
        scope=scope_for(soup,item,slug);assert scope is not None
        for field,value in [('title',item.title_text),('schedule',item.schedule_text)]:
            nodes=soup.select(item.locators[field]);assert len(nodes)==1
            assert clean(nodes[0].get_text(' ',strip=True))==clean(value)
            assert any(p is scope for p in nodes[0].parents)
        now=datetime(2026,11,5,8,tzinfo=timezone.utc)
        _,issues,_=normalize(item,SimpleNamespace(body=body,final_url=adapter.url),slug,now,now)
        assert not any(i.code.startswith(('core_evidence','event_scope')) for i in issues)
        assert item.locators.get('image_url','').startswith('https://')


def test_radio_only_event_section_and_independent_keys():
    body=html('dom-radio');items=ADAPTERS['dom-radio'].extract(body)
    assert items[0].detail_url.endswith('#bx_651765591_831') or items[0].detail_url.startswith('https://dom.radio/#bx_')
    assert parse_schedule(items[0].schedule_text,default_year=2026)['starts_at'].hour==20
    # Two separately advertised time slots are not merged into one guessed range.
    with pytest.raises(ValueError):parse_schedule(items[1].schedule_text,default_year=2026)
    assert len(ADAPTERS['dom-radio'].extract(body+'<div class="event-item" id="podcast">podcast</div>'))==4


def test_botsad_fetch_plan_is_bounded_and_excludes_annual_programs():
    adapter=ADAPTERS['botsad'];body=html('botsad');urls=adapter.extra_urls(body)
    assert len(urls)==10 and all(u.startswith(adapter.detail_prefix) for u in urls)
    assert adapter.extract(body)==[]
    with pytest.raises(LayoutChanged):adapter.extra_urls(body.replace('ru/meropriyatiya/tekushhie/','https://evil.invalid/'))
    item=adapter.extract_page(html('botsad-detail0'),urls[0])[0]
    result=parse_schedule(item.schedule_text,default_year=2026)
    assert result['starts_on']==date(2026,11,7) and result['ends_on']==date(2026,11,22)
    assert 'Опубликовано' not in item.schedule_text
    assert adapter.extract_page(html('botsad-detail0').replace('С 7 по 22 ноября 2026 года','Точная дата пока неизвестна'),urls[0])==[]


def test_museum_excludes_oreshek_external_and_unknown_venues():
    body=html('spbmuseum-exhibitions');adapter=ADAPTERS['spbmuseum-external']
    assert len(adapter.extract(body.replace('Петропавловская крепость','Крепость Орешек')))<12
    assert adapter.extract(body.replace('Петропавловская крепость','Неизвестная площадка'))==adapter.extract(body.replace('Петропавловская крепость','Крепость Орешек'))
    result=parse_schedule('7 ноября 2026 в 16-00',default_year=2026)
    assert result['starts_at'].hour==16
    result=parse_schedule('Программа фестиваля «Тест» (24.10–04.11.2027)',default_year=2026)
    assert result['starts_on']==date(2027,10,24) and result['ends_on']==date(2027,11,4)
    with pytest.raises(ValueError):parse_schedule('Программа фестиваля «Тест» (24.12–04.01.2027)',default_year=2026)


def test_kunstkamera_verified_empty_calendar_and_layout_change():
    adapter=ADAPTERS['kunstkamera'];assert adapter.extract(html('kunstkamera'))==[]
    with pytest.raises(LayoutChanged):adapter.extract('<html></html>')
    with pytest.raises(LayoutChanged):adapter.extract(html('kunstkamera').replace('class="empty decor-n"','class="event decor-n"',1))


@pytest.mark.parametrize('status',[404,410])
def test_only_reviewed_missing_robots_is_accepted(status):
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(status,text='<title>Not found</title>',headers={'content-type':'text/html'}))) as client:
        fetcher=SafeFetcher(client,FakeRedis(),'https://dom.radio')
        _,_,meta=fetcher.get('https://dom.radio/robots.txt',limit=1024,html=False,allow_missing_robots=True)
        assert meta['http_status']==status and meta['robots_absent'] is True
        for url,as_html in [('https://dom.radio/events/',True),('https://dom.radio/not-robots',False)]:
            with pytest.raises(StopCollection):SafeFetcher(client,FakeRedis(),'https://dom.radio').get(url,limit=1024,html=as_html,allow_missing_robots=True)
        with pytest.raises(StopCollection):SafeFetcher(client,FakeRedis(),'https://dom.radio').get('https://dom.radio/robots.txt',limit=1024,html=False)


@pytest.mark.parametrize('status',[403,415,500])
def test_missing_robots_option_never_allows_denial_or_server_failure(status):
    with httpx.Client(transport=httpx.MockTransport(lambda r:httpx.Response(status,text='blocked'))) as client:
        with pytest.raises(StopCollection):SafeFetcher(client,FakeRedis(),'https://dom.radio').get('https://dom.radio/robots.txt',limit=1024,html=False,allow_missing_robots=True)
