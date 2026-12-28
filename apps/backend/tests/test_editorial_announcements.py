from datetime import datetime, timezone
from pathlib import Path

import pytest
from pydantic import TypeAdapter

from app.editorial_announcements import Announcement, prepare
from app.offers import ensure_current


def test_batch_dates_are_valid_and_each_session_has_a_distinct_key():
    file = Path(__file__).parents[1] / 'app/data/business_announcements_20261111.json'
    rows = TypeAdapter(list[Announcement]).validate_json(file.read_bytes())
    now = datetime(2026, 11, 11, tzinfo=timezone.utc)
    prepared = [prepare(row, now) for row in rows]
    assert len({key for key, _ in prepared}) == len(rows)
    assert {proposal.sessions[0].city for _, proposal in prepared} == {'Санкт-Петербург'}
    assert all(not proposal.title.startswith('Металл-Экспо') for _, proposal in prepared)


def test_editorial_event_stays_available_until_its_confirmed_date():
    row = Announcement(slug='source', organizer='Организатор', url='https://example.com/event',
        title='Деловая встреча', schedule='2 декабря 2026 10:30', schedule_evidence='2 декабря в 10:30',
        city='Санкт-Петербург')
    observed = datetime(2026, 11, 11, tzinfo=timezone.utc)
    _, proposal = prepare(row, observed)
    now = datetime(2026, 12, 1, tzinfo=timezone.utc)
    ensure_current(proposal, observed, now, editorial=True)
    with pytest.raises(ValueError, match='stale_snapshot'):
        ensure_current(proposal, observed, now)
    with pytest.raises(ValueError, match='event_in_past'):
        ensure_current(proposal, observed, datetime(2026, 12, 3, tzinfo=timezone.utc), editorial=True)
