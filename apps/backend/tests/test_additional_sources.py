from pathlib import Path
from datetime import datetime,timezone,date
from types import SimpleNamespace
from bs4 import BeautifulSoup
import pytest
from app.ingestion.adapters import ADAPTERS,LayoutChanged
from app.ingestion.robots import evaluate_robots
from app.normalization.engine import scope_for,normalize
from app.normalization.parsing import parse_schedule,clean

COUNTS={'artmuza':7,'tboil':16,'pl-spb':20,'new-holland':10,'akhmatova':63,'alexandrinsky':32,'vsmysle':7,'spdm':4,'planetarium-one':30}


def html(slug):return Path(__file__).with_name('fixtures').joinpath(slug+'-cards.html').read_text(encoding='utf-8')


def test_kolokol_keeps_scheduled_workshops_with_closed_registration():
    body = """<main><section><span class="textStyle-headline.h3">11 ноября, ср</span><ul>
      <li><a href="/schedule/workshop"><span class="textStyle-paragraph.small.bold">Боул с росписью</span>
      <span class="textStyle-comment">15:00-17:30</span><span>Запись закрыта</span></a></li>
      <li><a href="/schedule/course"><span class="textStyle-paragraph.small.bold">Базовый курс</span>
      <span class="textStyle-comment">19:00-22:00</span><span>Осталось мест: 2</span></a></li>
    </ul></section></main>"""
    items = ADAPTERS["kolokol"].extract(body)
    assert [(item.title_text, item.schedule_text) for item in items] == [("Боул с росписью", "11 ноября 15:00")]


def test_kolokol_poster_is_scoped_to_its_own_workshop():
    body = '''<main><section><span class="textStyle-headline.h3">21 ноября, сб</span><ul>
      <li><a href="/schedule/one"><picture><img src="https://cdn-static.kolokol.school/one"/></picture>
      <span class="textStyle-paragraph.small.bold">Чайная пара</span><span class="textStyle-comment">11:00-14:00</span></a></li>
      <li><a href="/schedule/two"><picture><img src="https://cdn-static.kolokol.school/two"/></picture>
      <span class="textStyle-paragraph.small.bold">Миска</span><span class="textStyle-comment">15:00-17:00</span></a></li>
    </ul></section></main>'''
    items = ADAPTERS['kolokol'].extract(body)
    assert [item.locators['image_url'] for item in items] == [
        'https://cdn-static.kolokol.school/one', 'https://cdn-static.kolokol.school/two']


@pytest.mark.parametrize('slug,count',COUNTS.items())
def test_actual_saved_cards_have_independent_identity_and_exact_evidence(slug,count):
    body=html(slug);soup=BeautifulSoup(body,'html.parser');items=ADAPTERS[slug].extract(body)
    assert len(items)==count and len({i.source_key for i in items})==count
    for item in items:
        scope=scope_for(soup,item,slug)
        assert scope is not None
        for field,value in [('title',item.title_text),('schedule',item.schedule_text)]:
            nodes=soup.select(item.locators[field])
            assert len(nodes)==1 and clean(nodes[0].get_text(' ',strip=True))==clean(value)
            assert any(parent is scope for parent in nodes[0].parents)
        assert item.detail_url.startswith('https://')


@pytest.mark.parametrize('slug',COUNTS)
def test_missing_layout_is_not_treated_as_empty_calendar(slug):
    with pytest.raises(LayoutChanged):ADAPTERS[slug].extract('<html></html>')


def test_alexandrinsky_keeps_each_session_separate_and_ignores_short_mirror():
    items=ADAPTERS['alexandrinsky'].extract(html('alexandrinsky'))
    ruslan=[i for i in items if i.title_text=='РУСЛАН И ЛЮДМИЛА']
    assert len(ruslan)==6
    assert len({i.source_key for i in ruslan})==6


def test_spdm_filters_non_spb_cities_and_normalizes_explicit_year():
    body=html('spdm');items=ADAPTERS['spdm'].extract(body)
    now=datetime(2026,11,4,9,tzinfo=timezone.utc)
    for item in items:
        proposal,issues,_=normalize(item,SimpleNamespace(body=body,final_url=ADAPTERS['spdm'].url),'spdm',now,now)
        assert proposal.sessions[0].city=='Санкт-Петербург'
        assert proposal.sessions[0].starts_on.year==2026
        assert not any(i.code=='core_evidence_mismatch' for i in issues)
    assert not any('/041126k'==i.source_key.removeprefix('https://www.spdm.ru') for i in items)


def test_compact_numeric_range_and_intraday_range_are_exact():
    assert parse_schedule('13.11.2026–15.11.2026')['ends_on']==date(2026,11,15)
    result=parse_schedule('05.11.2026 19:00 - 20:00')
    assert result['starts_at'].hour==19 and result['ends_at'].hour==20
    with pytest.raises(ValueError):parse_schedule('05.11.2026 20:00 - 19:00')


def test_new_holland_pagination_is_not_a_reason_to_bypass_robots():
    robots='User-Agent: *\nDisallow: /*PAGEN'
    assert not evaluate_robots(robots,'https://www.newhollandsp.ru/include/ajax/events_show_more.php?PAGEN_1=2').allowed


def test_source_attached_images_and_primary_planetarium_links():
    for slug in ['new-holland','akhmatova','alexandrinsky','planetarium-one']:
        items=ADAPTERS[slug].extract(html(slug))
        assert all('image_url' in i.locators for i in items)
    assert all(i.detail_url.startswith('https://planetarium.one/') for i in items)


def test_tboil_explicit_date_time_without_inferred_range_year():
    result=parse_schedule('06 ноября 2026 17:30 - 19:30')
    assert result['starts_on']==date(2026,11,6)
    assert result['starts_at'].hour==17 and result['ends_at'].hour==19
    with pytest.raises(ValueError):parse_schedule('11 ноября - 12 ноября 2026 10:00')


def test_mayakovsky_does_not_infer_year_or_invent_images():
    items=ADAPTERS['pl-spb'].extract(html('pl-spb'))
    assert all('image_url' not in item.locators for item in items)
    with pytest.raises(ValueError):parse_schedule(items[0].schedule_text)


def test_mayakovsky_limit_also_excludes_previously_collected_items():
    body=html('pl-spb');soup=BeautifulSoup(body,'html.parser')
    cards=soup.select('a.events__item[href]')
    assert len(cards)>20
    from urllib.parse import urljoin
    old_item=SimpleNamespace(source_key=urljoin(ADAPTERS['pl-spb'].url,cards[20]['href']))
    assert scope_for(soup,old_item,'pl-spb') is None
    assert len(ADAPTERS['pl-spb'].extract(body))==20
