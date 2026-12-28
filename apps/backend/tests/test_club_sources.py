from datetime import date,datetime,timezone
from pathlib import Path
from types import SimpleNamespace
from collections import Counter
import pytest
from bs4 import BeautifulSoup
from app.ingestion.adapters import ADAPTERS,LayoutChanged
from app.normalization.engine import normalize,scope_for
from app.normalization.parsing import parse_schedule,clean
from app.sources import load_registry

ROOT=Path(__file__).with_name('fixtures')
def html(slug):return (ROOT/(slug+'.html')).read_text(encoding='utf-8')

@pytest.mark.parametrize('slug,count',[('k30',5),('lastochka',32)])
def test_actual_club_rows_keep_independent_events_and_verifiable_quotes(slug,count):
    body=html(slug);items=ADAPTERS[slug].extract(body);soup=BeautifulSoup(body,'html.parser')
    assert len(items)==count and len({i.source_key for i in items})==count
    dates=[]
    for item in items:
        scope=scope_for(soup,item,slug);assert scope is not None
        for field,value in [('title',item.title_text),('schedule',item.schedule_text)]:
            nodes=soup.select(item.locators[field]);assert len(nodes)==1
            assert clean(nodes[0].get_text(' ',strip=True))==clean(value)
            assert any(p is scope for p in nodes[0].parents)
        now=datetime(2026,11,5,9,40,tzinfo=timezone.utc)
        p,issues,facts=normalize(item,SimpleNamespace(body=body,final_url=ADAPTERS[slug].url),slug,now,now)
        assert {i.code for i in issues}<={'missing_price','missing_city','missing_address','event_in_past','session_started_or_ended'}
        assert p.sessions[0].starts_at is not None
        assert item.locators['image_url'].startswith(('https://static.tildacdn.com/','https://lastochka.live/'))
        assert item.locators['category_hint']=='music'
        dates.append(p.sessions[0].starts_on)
        if slug=='k30':assert 'schedule_year_policy' in p.missing_reasons
    if slug=='lastochka':
        assert sum(d<date(2026,11,5) for d in dates)==3
        assert date(2027,1,22) in dates and date(2027,2,6) in dates


def test_k30_only_linked_popups_not_hidden_unpublished_templates():
    body=html('k30');assert '#zeropopup_kk' in body
    assert len(ADAPTERS['k30'].extract(body))==5
    assert not any(i.source_key=='#zeropopup_kk' for i in ADAPTERS['k30'].extract(body))
    with pytest.raises(LayoutChanged):ADAPTERS['k30'].extract(body.replace('data-popup-rec-ids="rec5095381001"','data-popup-rec-ids="rec5095381001,rec5412273001"'))
    with pytest.raises(LayoutChanged):ADAPTERS['k30'].extract(body.replace('7 ноября / 23:00','8 ноября / 23:00',1))


def test_lastochka_distinct_halls_and_same_day_are_not_merged():
    items=ADAPTERS['lastochka'].extract(html('lastochka'))
    rows=[i for i in items if i.schedule_text.startswith('06 ноября')]
    assert len(rows)==2 and len({i.source_key for i in rows})==2
    assert all(i.detail_url.startswith('https://lastochka.live/#:~:text=') for i in rows)
    assert any(i.schedule_text=='20 ноября 2026 — 19 :00, большой зал' for i in items)


@pytest.mark.parametrize('text,day,hour',[
    ('6 ноября / 22:00',date(2026,11,6),22),
    ('6 ноября 2027 / 22:00',date(2027,11,6),22),
    ('7 ноября • 19:00',date(2026,11,7),19),
    ('7 ноября 2027 • 19:00',date(2027,11,7),19),
    ('20 ноября 2026 — 19 :00, большой зал',date(2026,11,20),19),
    ('06 февраля 2027 — 19:00, малый зал',date(2027,2,6),19),
])
def test_club_schedules_preserve_printed_year_and_start(text,day,hour):
    parsed=parse_schedule(text,default_year=2026)
    assert parsed['starts_on']==day and parsed['starts_at'].hour==hour
    assert parsed['ends_at'] is None


@pytest.mark.parametrize('text',[
    '6 ноября / 25:00','31 февраля / 20:00',
    '20 ноября 2026 — 19:00 и 21:00, большой зал',
    '20 ноября 2026 — время уточняется, малый зал',
])
def test_club_schedules_do_not_guess_or_merge(text):
    with pytest.raises(ValueError):parse_schedule(text,default_year=2026)


@pytest.mark.parametrize('slug',['k30','lastochka'])
def test_changed_club_layout_is_not_successful_empty_calendar(slug):
    with pytest.raises(LayoutChanged):ADAPTERS[slug].extract('<html></html>')


def test_unavailable_clubs_remain_registered_without_adapters():
    registry={r.slug:r for r in load_registry()}
    assert registry['kontrkult'].access_status=='pending'
    assert registry['griboedov'].access_status=='unavailable'
    assert {'kontrkult','griboedov'}.isdisjoint(ADAPTERS)


def test_standup_concerts_keep_performance_links_and_distinct_times():
    slug='standup-belinskogo'
    adapter=ADAPTERS[slug]
    cards=[]
    for identity,hour in [(19256082,19),(19258742,21)]:
        cards.append(f'''<div class="cont">
        <p class="textable">Концерт топовых комиков</p>
        <div class="cont"><p class="textable">7 ноября • {hour}:30</p>
        <p class="textable">Стендап клуб на Белинского</p></div>
        <p class="textable">890 ₽</p>
        <img src="https://img1.creatium.ru/poster.jpg">
        <div class="cont"><a class="btn-meta" href="/concert-{identity}">Купить билет</a></div>
        </div>''')
    body='<html><body>'+''.join(cards)+'</body></html>'
    items=adapter.extract(body)
    assert len(items)==2 and len({item.detail_url for item in items})==2
    now=datetime(2026,11,6,14,tzinfo=timezone.utc)
    for item,hour in zip(items,[19,21]):
        p,issues,_=normalize(item,SimpleNamespace(body=body,final_url=adapter.url),slug,now,now)
        assert p.sessions[0].starts_at.hour==hour
        assert item.locators['category_hint']=='humor'
        assert item.locators['image_url']=='https://img1.creatium.ru/poster.jpg'
        assert {issue.code for issue in issues}<={'missing_price','missing_city','missing_address'}
