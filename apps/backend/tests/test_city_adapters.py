from app.ingestion.city_adapters import CITY_ADAPTERS
from app.ingestion.adapters import ADAPTERS, LayoutChanged, PosterOnlySchedule
import pytest


def test_vnvnc_keeps_event_urls_and_checks_moscow_time():
    from datetime import datetime, timezone
    from types import SimpleNamespace
    from app.normalization.engine import normalize

    html = '''<main id="event-html-fallback"><ul>
        <li><a href="https://vnvnc.ru/events/aaaaaaaaaaaaaaaaaaaaaaaa">Танцевальная ночь</a>
            <time datetime="2026-11-13T20:00:00+00:00">13 ноября 2026, 23:00</time></li>
        <li><a href="https://vnvnc.ru/events/bbbbbbbbbbbbbbbbbbbbbbbb">Танцевальная ночь</a>
            <time datetime="2026-11-14T20:00:00+00:00">14 ноября 2026, 23:00</time></li>
        </ul></main>'''
    adapter = ADAPTERS['vnvnc']
    first, second = adapter.extract(html)
    assert first.source_key != second.source_key
    now = datetime(2026, 11, 10, tzinfo=timezone.utc)
    proposal, issues, _ = normalize(first, SimpleNamespace(body=html, final_url=adapter.url), 'vnvnc', now, now)
    assert proposal.sessions[0].starts_at.isoformat() == '2026-11-13T23:00:00+03:00'
    assert not any(issue.code.startswith('core_evidence') for issue in issues)
    with pytest.raises(LayoutChanged, match='times disagree'):
        adapter.extract(html.replace('13 ноября 2026, 23:00', '13 ноября 2026, 22:00'))


def test_visit_petersburg_collects_exact_dates_and_ignores_navigation():
    html = '''
    <a href="/event/">События</a>
    <a class="sight_block" id="one" href="/event/exhibit/">
      <div class="item__date"><span>06.06.2026 - 11.01.2027</span></div>
      <span class="item__title">Выставка</span>
    </a>'''
    adapter = CITY_ADAPTERS['visit-petersburg']
    item, = adapter.extract(html)
    assert adapter.discovery_only
    assert item.schedule_text == '06.06.2026 - 11.01.2027'
    assert item.detail_url == 'https://visit-petersburg.ru/event/exhibit/'


def test_city_discovery_does_not_use_article_date_as_event_schedule():
    html = '''
    <a class="card card--md" id="one" href="/events/kalendar-sobytiy/festival/">
      <div class="card__date">06 ноября</div><h4 class="card__title">Фестиваль</h4>
    </a>'''
    item, = CITY_ADAPTERS['spbcult'].extract(html)
    assert item.title_text == 'Фестиваль'
    assert item.schedule_text is None


def test_press_monitor_only_keeps_matching_city_announcements():
    html = '''
    <a class="news_object-list__title" href="/press/governor/111/">
      <div class="news-list__date_font">08.11.2026</div>
      <div class="object-list__title">План новогодних мероприятий</div>
    </a>
    <a class="news_object-list__title" href="/press/governor/222/">
      <div class="object-list__title">Губернатор провёл совещание</div>
    </a>'''
    item, = CITY_ADAPTERS['city-new-year'].extract(html)
    assert item.detail_url == 'https://www.gov.spb.ru/press/governor/111/'
    assert item.schedule_text is None


def test_roerich_keeps_one_festival_range_and_ignores_its_ticket_date():
    html = '''
    <div class="news-main">
      <h1 class="news-title">XIX Международный фестиваль «Ситар в Петербурге»</h1>
      <div class="news-date">24.10.2026 - 30.11.2026</div>
      <a href="/tickets/2026-10-24/17:30">Купить билет</a>
    </div>'''
    item, = CITY_ADAPTERS['roerich-sitar'].extract(html)
    assert item.schedule_text == '24.10.2026 - 30.11.2026'
    assert item.locators['category_hint'] == 'festival'


def test_stage_posters_without_textual_schedule_are_reported_as_unavailable():
    html='<div class="t829__grid-item"><img src="/poster.png"><a href="#ticketscloud:event=fixture">Билет</a></div>'
    with pytest.raises(PosterOnlySchedule):
        ADAPTERS['stage-standup'].extract(html)
