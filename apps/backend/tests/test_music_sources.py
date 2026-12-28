from datetime import datetime,date,timezone
from pathlib import Path
from types import SimpleNamespace
import pytest
from bs4 import BeautifulSoup
from app.ingestion.adapters import ADAPTERS,LayoutChanged
from app.ingestion.robots import evaluate_robots
from app.normalization.engine import normalize,scope_for
from app.normalization.parsing import parse_schedule,clean

FIXTURES=Path(__file__).with_name('fixtures')
def html(slug):return (FIXTURES/(slug+'.html')).read_text(encoding='utf-8')

@pytest.mark.parametrize('slug',['raverscon','lomr'])
def test_official_music_announcements_keep_quotes_images_and_identity(slug):
    body=html(slug);items=ADAPTERS[slug].extract(body);assert len(items)==1
    item=items[0];soup=BeautifulSoup(body,'html.parser');scope=scope_for(soup,item,slug);assert scope is not None
    for field,value in [('title',item.title_text),('schedule',item.schedule_text)]:
        nodes=soup.select(item.locators[field]);assert len(nodes)==1
        assert clean(nodes[0].get_text(' ',strip=True))==clean(value)
        assert any(p is scope for p in nodes[0].parents)
    assert item.detail_url.startswith(ADAPTERS[slug].url)
    assert item.locators['image_url'].startswith('https://static.tildacdn.com/')
    assert item.locators['category_hint']=='music'
    now=datetime(2026,11,5,9,tzinfo=timezone.utc)
    p,issues,facts=normalize(item,SimpleNamespace(body=body,final_url=ADAPTERS[slug].url),slug,now,now)
    assert {i.code for i in issues}=={'missing_price','missing_city','missing_address'}
    assert any(f.field_path=='sessions.0.starts_at' for f in facts)
    assert p.sessions[0].starts_at is not None
    assert 'schedule_year_policy' not in p.missing_reasons


def test_raverscon_one_festival_not_twenty_artist_events_and_overnight_times():
    items=ADAPTERS['raverscon'].extract(html('raverscon'));assert len(items)==1
    parsed=parse_schedule(items[0].schedule_text,default_year=2026)
    assert parsed['starts_on']==date(2026,12,4) and parsed['ends_on']==date(2026,12,5)
    assert parsed['starts_at'].hour==21 and parsed['ends_at'].hour==6
    assert parsed['ends_at']>parsed['starts_at']
    parsed=parse_schedule(items[0].schedule_text.replace('2026 года','2027 года'),default_year=2026)
    assert parsed['starts_on'].year==parsed['ends_on'].year==2027


@pytest.mark.parametrize('old,new',[
    ('4 на 5','5 на 4'),('21:00','25:00'),('декабря 2026 года','декабря года'),
])
def test_night_dates_never_invented_or_repaired(old,new):
    text=ADAPTERS['raverscon'].extract(html('raverscon'))[0].schedule_text
    with pytest.raises(ValueError):parse_schedule(text.replace(old,new),default_year=2026)


def test_lomr_excludes_moscow_and_retains_explicit_start_time():
    body=html('lomr');assert 'МОСКВА' in body
    items=ADAPTERS['lomr'].extract(body);assert len(items)==1
    assert items[0].title_text=='X WAVE vs Ломаные Ритмы'
    parsed=parse_schedule(items[0].schedule_text,default_year=2026)
    assert parsed['starts_on']==date(2026,12,11) and parsed['starts_at'].hour==23
    assert parsed['ends_at'] is None  # No guessed finish time.
    assert ADAPTERS['lomr'].extract(body.replace('СПБ • FACTORY','МОСКВА • FACTORY'))==[]
    with pytest.raises(LayoutChanged):ADAPTERS['lomr'].extract(body.replace('Где:</strong> Санкт-Петербург','Где:</strong> Москва'))


@pytest.mark.parametrize('slug',['raverscon','lomr'])
def test_changed_music_layout_never_means_empty_listing(slug):
    with pytest.raises(LayoutChanged):ADAPTERS[slug].extract('<html></html>')
    assert evaluate_robots('User-agent: *\nDisallow: /tilda/event*',ADAPTERS[slug].url).allowed


def test_lomr_does_not_merge_multiple_times_or_admit_moscow_badge():
    text=ADAPTERS['lomr'].extract(html('lomr'))[0].schedule_text
    for value in [text.replace('СПБ','МОСКВА'),text.replace('23:00','23:00 и 23:30')]:
        with pytest.raises(ValueError):parse_schedule(value,default_year=2026)
