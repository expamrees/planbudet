from datetime import date, datetime, timezone
from types import SimpleNamespace

from app.ingestion.adapters import ADAPTERS
from app.normalization.engine import normalize


def test_tyuz_keeps_separate_times_and_skips_finished_sessions():
    adapter = ADAPTERS['tyuz']
    body = '''<html><body><div class="afishaline">
        <a href="/spektakli/example.html"><div class="perf_name">Спектакль</div></a>
        <div class="perf_date">14 ноября</div>
        <div class="buytickettime finish"><span>11:00</span></div>
        <div class="buytickettime" data-performance_id="123"><span>13:00</span></div>
        <div class="buytickettime" data-performance_id="123"><span>13:00</span></div>
        <div class="buytickettime"><span>17:00</span></div>
    </div></body></html>'''
    snapshot = SimpleNamespace(body=body, final_url=adapter.url)
    now = datetime(2026, 11, 8, 10, tzinfo=timezone.utc)
    items = adapter.extract(body)
    assert len({item.source_key for item in items}) == 2
    starts = [normalize(item, snapshot, 'tyuz', now, now)[0].sessions[0].starts_at.isoformat() for item in items]
    assert starts == ['2026-11-14T13:00:00+03:00', '2026-11-14T17:00:00+03:00']


def test_upsala_preserves_only_confirmed_spb_dates_and_times():
    adapter = ADAPTERS['upsala']
    cards = [
        ('noyabr-26/show/', 'Шоу, 14 ноября', 'Спб, Свердловская наб.'),
        ('dekabr-26/show/', 'Шоу, 28 декабря, 19:00', 'Спб, Свердловская наб.'),
        ('yanvar-27/show/', 'Шоу, 2 января', 'Спб, Свердловская наб.'),
        ('noyabr-26/tour/', 'Шоу, 15 ноября', 'Москва, Театр'),
    ]
    body = '<div class="afisha-list__block">' + ''.join(
        f'<a class="afisha-list__item" href="spektakli/afisha/{href}"><span class="address">{address}</span>'
        f'<div class="name">{title}</div></a>' for href, title, address in cards
    ) + '</div>'
    snapshot = SimpleNamespace(body=body, final_url=adapter.url)
    now = datetime(2026, 11, 7, 10, tzinfo=timezone.utc)
    first, second = adapter.extract(body)
    first_session = normalize(first, snapshot, 'upsala', now, now)[0].sessions[0]
    second_session = normalize(second, snapshot, 'upsala', now, now)[0].sessions[0]
    assert first_session.starts_on == date(2026, 11, 14)
    assert first_session.starts_at is None
    assert second_session.starts_at.isoformat() == '2026-12-28T19:00:00+03:00'


def test_ice_palace_keeps_distinct_sessions_and_original_posters():
    adapter = ADAPTERS['ice-palace']
    cards = []
    for day in (14, 15):
        cards.append(f'''<a class="cards-wrap__item" id="session-{day}"
            onclick="window.location.href='/afisha/ice-show/';">
            <div class="cards-wrap-item__img" data-src="/upload/ice-show.jpg"></div>
            <h2 class="cards-wrap-item__title">Шоу на льду</h2>
            <div class="cards-wrap-item__time">{day} ноября 2026
                <span class="cards-wrap-item-time__time">18:30</span>
            </div></a>''')
    body = ''.join(cards)
    snapshot = SimpleNamespace(body=body, final_url=adapter.url)
    now = datetime(2026, 11, 7, 10, tzinfo=timezone.utc)
    items = adapter.extract(body)
    assert len({item.source_key for item in items}) == 2
    for item, day in zip(items, (14, 15), strict=True):
        proposal, issues, _ = normalize(item, snapshot, 'ice-palace', now, now)
        assert proposal.sessions[0].starts_at.isoformat() == f'2026-11-{day}T18:30:00+03:00'
        assert 'core_evidence_outside_scope' not in {issue.code for issue in issues}
        assert 'image' in item.locators


def test_yubileyny_keeps_shared_dates_with_their_own_sessions():
    adapter = ADAPTERS['yubileyny']
    days = []
    for day, hour in [(14, 18), (15, 13)]:
        days.append(f'''<div class="item-afisha">
        <div class="item-afisha__aside"><div class="aside-afisha__inner">{day} ноября</div></div>
        <div class="item-afisha__list"><div class="item-afisha__item" id="repeated-id">
        <h2 class="card-afisha__title">Юбилейное шоу</h2>
        <span class="card-afisha__badge" title="Шоу"></span>
        <div class="card-afisha__time"><span>Начало в {hour}:00</span></div>
        <a class="card-afisha__link" href="/afisha/shows/one/"></a>
        </div></div></div>''')
    body = '<html><body>' + ''.join(days) + '</body></html>'
    snapshot = SimpleNamespace(body=body, final_url=adapter.url)
    now = datetime(2026, 11, 7, 10, tzinfo=timezone.utc)
    items = adapter.extract(body)
    assert len({item.source_key for item in items}) == 2
    for item, (day, hour) in zip(items, [(14, 18), (15, 13)]):
        proposal, issues, _ = normalize(item, snapshot, 'yubileyny', now, now)
        assert proposal.sessions[0].starts_at.day == day
        assert proposal.sessions[0].starts_at.hour == hour
        assert {issue.code for issue in issues} <= {'missing_price', 'missing_city', 'missing_address'}

    items[0].locators['schedule_day'] = items[1].locators['schedule_day']
    _, issues, _ = normalize(items[0], snapshot, 'yubileyny', now, now)
    assert 'core_evidence_outside_scope' in {issue.code for issue in issues}


def test_pushkin_marathon_keeps_the_printed_year_without_guessing_start_time():
    adapter = ADAPTERS['pushkin-run']
    body = '''<div id="allrecords">
        <div id="rec4145644001"><h1>Петербургский марафон</h1></div>
        <div id="rec4145645601"><div data-elem-id="1722293038761">
            <strong>утро воскресенья 5 сентября 2027 года.</strong>
        </div></div><p>Выдача номеров 2 сентября 2027 в 16:00</p></div>'''
    now = datetime(2026, 11, 7, 10, tzinfo=timezone.utc)
    item, = adapter.extract(body)
    proposal, issues, _ = normalize(item, SimpleNamespace(body=body, final_url=adapter.url), 'pushkin-run', now, now)
    session, = proposal.sessions
    assert session.starts_on == date(2027, 9, 5)
    assert session.starts_at is None
    assert {issue.code for issue in issues} <= {'missing_price', 'missing_city', 'missing_address'}


def test_zenit_binds_each_home_match_to_its_own_start():
    adapter = ADAPTERS['vc-zenit']
    body = '''<div class="post_header_single"><h1>Домашние матчи декабря</h1></div>
        <article id="post-73409"><div class="entry-content">
        <div class="wpb_text_column"><p>«Зенит» сыграет против ВК «Белогорье» и ВК «Кузбасс».
        Играют против белгородской команды, встреча начнется 12 декабря в 17.00.
        Матч против «Кузбасса» пройдет в Академии Платонова 16 декабря в 19.00.</p>
        <p>На выезде 19 декабря в 17.00.</p></div></div></article>'''
    now = datetime(2026, 11, 7, 10, tzinfo=timezone.utc)
    snapshot = SimpleNamespace(body=body, final_url=adapter.url)
    items = adapter.extract(body)
    assert len({item.source_key for item in items}) == 2
    for item, (opponent, day, hour) in zip(items, [('Белогорье', 12, 17), ('Кузбасс', 16, 19)], strict=True):
        proposal, issues, _ = normalize(item, snapshot, 'vc-zenit', now, now)
        assert proposal.title == f'«Зенит» — «{opponent}»'
        assert proposal.sessions[0].starts_at.isoformat() == f'2026-12-{day}T{hour}:00:00+03:00'
        assert {issue.code for issue in issues} <= {'missing_price', 'missing_city', 'missing_address'}
    items[0].schedule_text = items[1].schedule_text
    _, issues, _ = normalize(items[0], snapshot, 'vc-zenit', now, now)
    assert 'core_evidence_mismatch' in {issue.code for issue in issues}
