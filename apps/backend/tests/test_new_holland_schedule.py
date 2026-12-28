from datetime import datetime, timezone
from types import SimpleNamespace

from app.ingestion.adapters import ADAPTERS
from app.normalization.engine import normalize


HTML = '''
<div id="content"><h1>Показ фильма «Ваня»</h1><article><div class="event">
<div class="date">15.11.2026</div><span class="prop TIME">17:00</span>
</div></article></div><span class="prop TIME">20:00</span>
'''
URL = 'https://www.newhollandsp.ru/events/cinema-and-theatre/vanya/'


def test_new_holland_checks_time_against_the_same_event():
    item, = ADAPTERS['new-holland'].extract_page(HTML, URL)
    now = datetime(2026, 11, 14, tzinfo=timezone.utc)
    proposal, issues, _ = normalize(item, SimpleNamespace(body=HTML, final_url=URL), 'new-holland', now, now)
    assert proposal.sessions[0].starts_at.isoformat() == '2026-11-15T17:00:00+03:00'
    assert not any(issue.code.startswith('core_evidence') for issue in issues)


def test_new_holland_does_not_take_time_from_outside_the_event():
    html = HTML.replace('<span class="prop TIME">17:00</span>', '')
    assert ADAPTERS['new-holland'].extract_page(html, URL) == []
