from datetime import datetime, timezone
from types import SimpleNamespace

from app.catalog_filters import EventCategory, categorize
from app.ingestion.business_adapters import BUSINESS_ADAPTERS
from app.normalization.engine import normalize


def test_jacobson_uses_tab_year_and_accepts_only_verified_local_venues():
    adapter = BUSINESS_ADAPTERS['jacobson-ballet']

    def card(venue, url):
        return (f'<article class="afisha-card"><a class="afisha-card__overlay" href="{url}"></a>'
                '<div class="relative inline-flex justify-between"><div>02 января</div><div>18:00</div></div>'
                f'<div><h3 class="afisha-card__title">Щелкунчик</h3></div><div>{venue}</div></article>')

    html = ('<section :class="activeTab === \'2027-01\'">'
            + card('Александринский театр', '/events/1')
            + card('Мариинский театр (Владикавказ)', '/events/2') + '</section>')
    item, = adapter.extract(html)
    assert item.detail_url.endswith('/events/1')
    now = datetime(2026, 11, 12, tzinfo=timezone.utc)
    proposal, issues, _ = normalize(
        item, SimpleNamespace(body=html, final_url=adapter.url), 'jacobson-ballet', now, now,
    )
    assert proposal.sessions[0].starts_at.isoformat() == '2027-01-02T18:00:00+03:00'
    assert not any(issue.code.startswith('core_evidence') for issue in issues)
    assert adapter.extract(html.replace('2027-01', '2027-02')) == []


def test_eifman_ballet_keeps_local_sessions_and_skips_academy_duplicate():
    adapter = BUSINESS_ADAPTERS['eifman-ballet']

    def card(title, city, hour):
        return (f'<div class="styles_card__test"><h4 class="styles_card__title">{title}</h4>'
                f'<time class="styles_cardTicketsPage__time" datetime="2099-11-25T{hour}:00:00+03:00">{hour}:00</time>'
                f'<p class="styles_card__city">{city}</p></div>')

    spb = 'Россия, Санкт-Петербург'
    html = (card('Балет', spb, '13') + card('Балет', spb, '19') +
            card('Гала «Юный Хореограф»', spb, '18') + card('Балет', 'Турция, Стамбул', '20'))
    items = adapter.extract(html)
    assert [item.schedule_text for item in items] == ['25.11.2099 13:00', '25.11.2099 19:00']
    now = datetime(2026, 11, 12, tzinfo=timezone.utc)
    proposal, issues, _ = normalize(
        items[0], SimpleNamespace(body=html, final_url=adapter.url), 'eifman-ballet', now, now,
    )
    assert proposal.sessions[0].starts_at.isoformat() == '2099-11-25T13:00:00+03:00'
    assert not any(issue.code.startswith('core_evidence') for issue in issues)


def test_summertime_swing_uses_only_dated_future_cards():
    adapter = BUSINESS_ADAPTERS['summertime-swing']
    card = '<a href="/parties/swing"><div class="party-info"><strong>Свинг | 25.11.2099</strong></div></a>'
    archive = f'<div data-block="previous">{card}</div>'
    assert adapter.extract(archive + '<div data-block="future"><p>Ожидайте анонса.</p></div>') == []
    html = archive + f'<div data-block="future">{card}</div>'
    item, = adapter.extract(html)
    assert item.title_text == 'Свинг'
    assert item.detail_url == 'https://summertimeswing.com/parties/swing'
    now = datetime(2026, 11, 12, tzinfo=timezone.utc)
    proposal, issues, _ = normalize(
        item, SimpleNamespace(body=html, final_url=adapter.url), 'summertime-swing', now, now,
    )
    assert proposal.sessions[0].starts_on.isoformat() == '2099-11-25'
    assert proposal.sessions[0].starts_at is None
    assert not any(issue.code.startswith('core_evidence') for issue in issues)


def test_business_listing_selects_startup_events_and_skips_duplicate_and_metall_expo():
    rows = [
        ('/startups', 'Встреча для стартапов', '17 ноября 2026'),
        ('/ai-instrument', 'ИИ-инструменты стартапа', '17 ноября 2026'),
        ('/barkamp_pitch_2026', 'Питчинг проектов', '11 ноября 2026'),
        ('/metal', 'Металл-Экспо: стартапы', '13 ноября 2026'),
    ]
    html = '<html><body>' + ''.join(
        f'<a class="swiper-slide event" href="{url}"><div class="title-event">{title}</div>'
        f'<div class="date-publish">{schedule}</div></a>' for url, title, schedule in rows
    ) + '</body></html>'
    assert [item.title_text for item in BUSINESS_ADAPTERS['lpm-business'].extract(html)] == ['Встреча для стартапов']


def test_meeting_time_and_business_category_come_from_the_same_event():
    html = '<html><body><section class="hero-bill"><h1>Встреча предпринимателей</h1><dl><div>' \
           '<dt>Когда</dt><dd>Вторник 24 ноября 18:30</dd></div></dl></section></body></html>'
    adapter = BUSINESS_ADAPTERS['business-proryv']
    item, = adapter.extract(html)
    now = datetime(2026, 11, 11, tzinfo=timezone.utc)
    proposal, issues, facts = normalize(item, SimpleNamespace(body=html, final_url=adapter.url), 'business-proryv', now, now)
    assert proposal.sessions[0].starts_at.isoformat() == '2026-11-24T18:30:00+03:00'
    assert any(fact.excerpt == 'Вторник 24 ноября 18:30' for fact in facts)
    assert not any(issue.code.startswith('core_evidence') for issue in issues)
    assert categorize(item.title_text, hint=item.locators['category_hint']) == [EventCategory.business]
    assert EventCategory.business in categorize('Бизнес-завтрак для предпринимателей')
    assert EventCategory.business not in categorize('Металл-Экспо 2026')


def test_recurring_business_landings_extract_printed_times():
    cases = [
        ('b2b-community', '<div id="konfa-page"><section class="hero"><h1>Конференция</h1>'
            '<dl class="hero-facts"><div><dt>Когда</dt><dd>26 ноября 2026, 17:00–21:00</dd></div>'
            '<div><dt>Где</dt><dd>Санкт-Петербург</dd></div></dl></section></div>', '17:00'),
        ('raketa-networking', '<h1 class="text-style-title"><span>Бизнес-нетворкинг</span>'
            '<br><br><span><span style="font-size: 0.77em">28 ноября в 12:00</span></span></h1>', '12:00'),
    ]
    now = datetime(2026, 11, 11, tzinfo=timezone.utc)
    for slug, html, time in cases:
        adapter = BUSINESS_ADAPTERS[slug]
        item, = adapter.extract(html)
        proposal, issues, _ = normalize(item, SimpleNamespace(body=html, final_url=adapter.url), slug, now, now)
        assert proposal.sessions[0].starts_at.strftime('%H:%M') == time
        assert not any(issue.code.startswith('core_evidence') for issue in issues)
