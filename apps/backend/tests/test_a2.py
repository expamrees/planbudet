from datetime import date, datetime, timezone
from types import SimpleNamespace

from app.ingestion.adapters import ADAPTERS
from app.normalization.engine import normalize


def test_archive_follows_new_last_page_and_stops_before_historical_pages():
    adapter = ADAPTERS['a2']
    root = '<nav class="pagination"><a href="?page=62">&gt;&gt;</a></nav>'
    last = '<a class="search-card" href="/events/future"><span class="search-card__date">12 марта 2028</span></a>'
    last += '<nav class="pagination"><a rel="prev" href="?page=61">&lt;</a></nav>'
    previous = '<a class="search-card" href="/events/old"><span class="search-card__date">10 ноября 2026</span></a>'
    pages = {62: last, 61: previous}
    assert list(adapter.planned_pages(root, lambda url: pages[adapter.archive_number(url)], date(2026, 11, 15))) == [
        'https://a2.fm/events/future']


def test_detail_proves_concert_time_and_reads_age():
    adapter = ADAPTERS['a2']
    url = 'https://a2.fm/events/test'
    body = '''<div class="event-header"><h1 class="event-header__title">Сольный концерт</h1>
    <div class="event-date__date"><span>16 декабря 2026</span></div>
    <div class="event-date__time"><span>20:00 Ср</span></div><div class="event-date__age">18+</div></div>
    <div class="event__poster"><img src="/system/poster.jpg"></div>'''
    item, = adapter.extract_page(body, url)
    now = datetime(2026, 11, 15, tzinfo=timezone.utc)
    proposed, issues, _ = normalize(item, SimpleNamespace(body=body, final_url=url), 'a2', now, now)
    assert proposed.sessions[0].starts_at.isoformat() == '2026-12-16T20:00:00+03:00'
    assert not any(issue.code.startswith('core_evidence') for issue in issues)
    assert item.locators['age_rating'] == '18+'
    assert item.locators['image_url'] == 'https://a2.fm/system/poster.jpg'
