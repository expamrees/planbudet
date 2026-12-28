from pathlib import Path
from types import SimpleNamespace
import pytest
from bs4 import BeautifulSoup
from app.ingestion.adapters import ADAPTERS,LayoutChanged
from app.normalization.engine import scope_for
from app.normalization.engine import normalize
from app.normalization.parsing import parse_schedule,ParseBlocked
from datetime import datetime,timezone,date

HTML=Path(__file__).with_name('fixtures').joinpath('vokzal-cards.html').read_text(encoding='utf-8')


def test_detail_schedule_uses_time_from_the_event_card():
    adapter = ADAPTERS['vokzal1853']
    url = 'https://vokzal1853.ru/events/kviz-kinomaniya/'
    html = """<h1 class="layout__title">Квиз «Киномания»</h1>
    <div class="event-page_event"><div class="event-page__right">
    <div class="event-page__title">15.11.2026, Воскресенье</div>
    <div class="event-page__info-item_time">18:00</div></div></div>
    <div class="event-page__info-item_time">20:00</div>"""
    item, = adapter.extract_page(html, url)
    now = datetime(2026, 11, 14, tzinfo=timezone.utc)
    proposal, issues, _ = normalize(item, SimpleNamespace(body=html, final_url=url), 'vokzal1853', now, now)
    assert proposal.sessions[0].starts_at.isoformat() == '2026-11-15T18:00:00+03:00'
    assert not any(issue.code.startswith('core_evidence') for issue in issues)


def test_real_saved_cards_have_distinct_provenance_and_source_images():
    items=ADAPTERS['vokzal1853'].extract(HTML)
    assert len(items)>=3
    assert len({i.source_key for i in items})==len(items)
    soup=BeautifulSoup(HTML,'html.parser')
    for item in items:
        assert scope_for(soup,item,'vokzal1853') is not None
        for field,value in [('title',item.title_text),('schedule',item.schedule_text)]:
            nodes=soup.select(item.locators[field])
            assert len(nodes)==1 and nodes[0].get_text(' ',strip=True)==value
        assert item.locators['image_url'].startswith('https://vokzal1853.ru/upload/')


def test_tournament_start_is_taken_from_program_not_award_ceremony():
    adapter = ADAPTERS['vokzal1853']
    url = 'https://vokzal1853.ru/events/chess/'
    html = '''<h1 class="layout__title">Кубок огня</h1>
    <div class="event-page_event"><div class="event-page__right">
    <div class="event-page__title">15.11.2026, Воскресенье</div></div>
    <div class="event-page__text">Программа включает турнирную часть
    (12:15–15:00) и церемонию награждения в 15:10.</div></div>'''
    item, = adapter.extract_page(html, url)
    now = datetime(2026, 11, 14, tzinfo=timezone.utc)
    proposal, issues, _ = normalize(item, SimpleNamespace(body=html, final_url=url), 'vokzal1853', now, now)
    assert proposal.sessions[0].starts_at.isoformat() == '2026-11-15T12:15:00+03:00'
    assert not any(issue.code.startswith('core_evidence') for issue in issues)


def test_duplicate_cards_are_not_silently_merged():
    with pytest.raises(LayoutChanged):ADAPTERS['vokzal1853'].extract(HTML+HTML)


def test_layout_change_is_not_an_empty_calendar():
    with pytest.raises(LayoutChanged):ADAPTERS['vokzal1853'].extract('<html></html>')


def test_real_card_dates_and_free_price_do_not_invent_address():
    item=next(i for i in ADAPTERS['vokzal1853'].extract(HTML) if i.title_text=='ТУ-ТУ ФЕСТ')
    now=datetime(2026,11,4,9,tzinfo=timezone.utc)
    proposal,issues,_=normalize(item,SimpleNamespace(body=HTML,final_url=ADAPTERS['vokzal1853'].url),'vokzal1853',now,now)
    session=proposal.sessions[0]
    assert session.starts_on==date(2026,11,28) and session.ends_on==date(2026,11,29)
    assert session.price.kind=='free'
    assert session.address is None and session.city is None
    assert any(i.code=='missing_address' for i in issues)


@pytest.mark.parametrize('value',['31.02.2026','05.11.2026 - 04.11.2026','05.11 - 06.11.2026','05.11.2026, 25:00'])
def test_invalid_or_incomplete_numeric_dates_block(value):
    with pytest.raises(ParseBlocked):parse_schedule(value)


def test_numeric_time_is_moscow_and_sessions_are_not_merged():
    result=parse_schedule('05.11.2026, 19:30')
    assert result['starts_at'].utcoffset().total_seconds()==10800
    with pytest.raises(ParseBlocked):parse_schedule('05.11.2026, 19:30; 06.11.2026, 20:00')
