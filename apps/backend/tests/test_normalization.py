from datetime import datetime,timedelta,timezone
from pathlib import Path
from types import SimpleNamespace
from decimal import Decimal
import pytest
from app.normalization.engine import ai_input,normalize,scope_for
from app.normalization.contracts import Quote,Selection
from app.normalization.parsing import ParseBlocked,parse_price,parse_schedule,schedules_conflict
from app.ingestion.adapters import ADAPTERS
from bs4 import BeautifulSoup

NOW=datetime(2026,11,4,9,tzinfo=timezone.utc)
HTML='''<div class="t-popup" data-tooltip-hook="#popup:test">
<div class="t390__title">TEST FIXTURE ONLY</div>
<div class="t390__uptitle">5 ноября 2026, 12:00</div>
<p>Город: Санкт-Петербург</p><p>Адрес: TEST STREET 1</p><p>Стоимость: 500 руб.</p>
</div>'''


def objects(html=HTML):
    obs=ADAPTERS['levashovsky'].extract(html)[0]
    return obs,SimpleNamespace(body=html,final_url='https://levashovsky.ru/afisha')


def evaluate(html=HTML,**kwargs):
    item,snapshot=objects(html)
    return normalize(item,snapshot,'levashovsky',NOW,kwargs.pop('observed_at',NOW),**kwargs)


@pytest.mark.parametrize('text,code',[
    ('5 ноября, 12:00','missing_year'),
    ('13 ноября — 31 января 2027','missing_year'),
    ('5 и 6 ноября 2026','unsupported_schedule'),
    ('31 февраля 2026','invalid_date_or_time'),
    ('5 ноября 2026, 24:00','invalid_date_or_time'),
    ('6 ноября 2026 — 5 ноября 2026','reversed_dates'),
    ('5 ноября 2026, 12:00 — 6 ноября 2026','mixed_date_time_range'),
])
def test_ambiguous_dates_never_guessed(text,code):
    with pytest.raises(ParseBlocked) as error:parse_schedule(text)
    assert str(error.value)==code


def test_explicit_cross_year_range_and_date_only():
    result=parse_schedule('13 ноября 2026 — 31 января 2027')
    assert str(result['ends_on'])=='2027-01-31' and result['starts_at'] is None
    moment=parse_schedule('5 ноября 2026, 00:30')['starts_at']
    assert moment.astimezone(timezone.utc).isoformat()=='2026-11-04T21:30:00+00:00'


@pytest.mark.parametrize('text',[
    'бесплатно при покупке входного билета','Стоимость: 500 руб. плюс 100 руб.',
    'от 0 руб.','100-50 руб.','500 USD','500.001 руб.',
])
def test_complex_or_invalid_prices_blocked(text):
    with pytest.raises(ParseBlocked):parse_price(text)


def test_exact_price_range():
    assert parse_price('Стоимость: 500–1000 руб.').maximum==Decimal(1000)
    assert parse_price('от 500 руб.').maximum is None
    assert parse_price('Вход: бесплатно').kind=='free'


def test_fully_explicit_fixture_has_provenance_and_validates():
    proposal,issues,facts=evaluate()
    assert issues==[]
    assert proposal.sessions[0].starts_on.isoformat()=='2026-11-05'
    assert proposal.sessions[0].price.minimum==Decimal(500)
    assert {'title','sessions.0.starts_on','sessions.0.starts_at','sessions.0.price','sessions.0.city','sessions.0.address'}<={f.field_path for f in facts}
    for fact in facts:
        nodes=BeautifulSoup(HTML,'html.parser').select(fact.locator)
        assert len(nodes)==1 and nodes[0].get_text(' ',strip=True)==fact.excerpt


def test_conflict_between_list_and_popup_blocks():
    html=HTML+'<a href="#popup:test">6 ноября, 12:00</a>'
    _,issues,_=evaluate(html)
    assert 'conflicting_schedule' in {i.code for i in issues}
    assert schedules_conflict('5 ноября, 12:00','5 ноября 2026, 12:00') is False


def test_footer_facts_are_not_inherited():
    html=HTML.replace('<p>Адрес: TEST STREET 1</p>','')+'<footer><p>Адрес: OTHER VENUE 1</p></footer>'
    proposal,issues,_=evaluate(html)
    assert proposal.sessions[0].address is None
    assert 'missing_address' in {i.code for i in issues}


def test_invented_ai_quote_is_rejected():
    selection=Selection(price=Quote(selector='p:nth-of-type(3)',quote='Стоимость: бесплатно'),
                        city=Quote(selector='p:nth-of-type(1)',quote='Город: Санкт-Петербург'),
                        address=Quote(selector='p:nth-of-type(2)',quote='Адрес: TEST STREET 1'))
    proposal,issues,_=evaluate(selection=selection)
    assert proposal.sessions[0].price.kind=='unknown'
    assert 'evidence_quote_mismatch' in {i.code for i in issues}


@pytest.mark.parametrize('selector',[':scope','footer p','[broken'])
def test_ai_cannot_select_whole_page_or_invalid_selector(selector):
    selection=Selection(price=Quote(selector=selector,quote='free'),city=None,address=None)
    _,issues,_=evaluate(selection=selection)
    assert any(i.field_path=='sessions.0.price' for i in issues)


def test_stale_and_past_data_are_blocked():
    _,issues,_=evaluate(observed_at=NOW-timedelta(hours=49))
    assert 'stale_or_future_snapshot' in {i.code for i in issues}
    _,issues,_=evaluate(HTML.replace('5 ноября 2026','3 ноября 2026'))
    assert 'event_in_past' in {i.code for i in issues}


def test_real_fixture_uses_authorized_year_and_keeps_original_quote():
    html=Path(__file__).with_name('fixtures').joinpath('levashovsky.html').read_text(encoding='utf-8')
    proposal,issues,_=evaluate(html)
    assert proposal.sessions[0].starts_on.year==2026
    assert 'schedule_year_policy' in proposal.missing_reasons
    assert '2026' not in proposal.sessions[0].original_schedule


def test_ai_input_omits_html_scripts_forms_and_global_footer():
    item,snapshot=objects(HTML.replace('</div>','</div>',1)+'<footer>OTHER VENUE</footer>')
    scope=scope_for(BeautifulSoup(snapshot.body,'html.parser'),item,'levashovsky')
    scope.append(BeautifulSoup('<form><p>PRIVATE FORM</p></form><script>INJECTION</script>','html.parser'))
    block=ai_input(scope)
    assert '<script' not in block and 'INJECTION' not in block and 'PRIVATE FORM' not in block and 'OTHER VENUE' not in block


@pytest.mark.parametrize('text,expected',[
 ('5 ноября, 12:00','2026-11-05'),
 ('пт, 06 ноября 21:00 | Санкт-Петербург','2026-11-06'),
 ('9 ноября (пн) 18:30 - 20:00','2026-11-09'),
 ('07 ноя 11:00','2026-11-07'),
 ('Артмуза с 6.11.26 по','2026-11-06'),
 ('Артмуза с 2025-04-30 по','2025-04-30'),
 ('19 ноября в 19:30','2026-11-19'),
 ('08.11 Публичная программа','2026-11-08'),
 ('5 ноября, 20:00 Сольный концерт Васи Васина','2026-11-05'),
])
def test_operator_year_policy_supports_real_source_formats(text,expected):
    assert str(parse_schedule(text,default_year=2026)['starts_on'])==expected


def test_operator_year_preserves_explicit_year_and_does_not_invent_rollover():
    parsed=parse_schedule('13 ноября — 31 января 2027',default_year=2026)
    assert str(parsed['starts_on'])=='2026-11-13' and str(parsed['ends_on'])=='2027-01-31'
    with pytest.raises(ParseBlocked):parse_schedule('28 октября — 19 января',default_year=2026)
    assert parse_schedule('9 ноября (пн) 18:30 - 20:00',default_year=2026)['ends_at'].hour==20
