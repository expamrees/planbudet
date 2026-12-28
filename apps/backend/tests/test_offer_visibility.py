from datetime import datetime,timedelta,timezone
import pytest
from app.normalization.contracts import Proposal,PartialSession
from app.offers import ensure_current

NOW=datetime(2026,11,4,12,tzinfo=timezone.utc)


def proposal(**kwargs):
    return Proposal(title='TEST ONLY',source_url='https://example.org/',sessions=[PartialSession(source_session_key='test',original_schedule='TEST ONLY',**kwargs)])


def test_unknown_date_can_only_stay_visible_while_recently_observed():
    ensure_current(proposal(),NOW,NOW)
    with pytest.raises(ValueError,match='stale_snapshot'):ensure_current(proposal(),NOW-timedelta(hours=49),NOW)


def test_known_ended_session_disappears_without_waiting_for_next_collection():
    start=NOW-timedelta(hours=1)
    with pytest.raises(ValueError,match='session_started_or_ended'):
        ensure_current(proposal(starts_on=start.date(),starts_at=start),NOW,NOW)


def test_ongoing_range_remains_visible_until_it_ends():
    ensure_current(proposal(starts_on=NOW.date(),ends_on=NOW.date(),starts_at=NOW-timedelta(hours=1),ends_at=NOW+timedelta(hours=1)),NOW,NOW)
