from datetime import date,datetime,timedelta,timezone
from types import SimpleNamespace
from app.catalog_filters import chronological_offers
from app.normalization.contracts import PartialSession


def offer(identifier,day=None,moment=None):
    session=PartialSession(source_session_key=identifier,original_schedule='TEST ONLY',starts_on=day,starts_at=moment)
    return SimpleNamespace(id=identifier,title=identifier,proposal=SimpleNamespace(sessions=[session]))


def test_dates_then_time_then_unknown_without_guessing_year():
    rows=[offer('unknown'),offer('january',date(2027,1,1)),
        offer('late',date(2026,11,5),datetime(2026,11,5,16,tzinfo=timezone.utc)),
        offer('early',date(2026,11,5),datetime(2026,11,5,10,tzinfo=timezone.utc)),
        offer('today',date(2026,11,4))]
    assert [r.id for r in chronological_offers(rows)]==['today','early','late','january','unknown']


def test_sort_before_limiting_does_not_drop_earliest_events():
    day=date(2026,11,4)
    rows=[offer(str(i),day+timedelta(days=i)) for i in reversed(range(205))]
    result=chronological_offers(rows)
    assert len(result)==200 and result[0].id=='0' and result[-1].id=='199'


def test_unknown_dates_have_stable_order():
    rows=[offer('z'),offer('a')]
    assert [r.id for r in chronological_offers(rows)]==['a','z']


def test_second_page_keeps_future_events_after_first_thousand():
    day=date(2026,11,8)
    rows=[offer(str(i),day+timedelta(days=i)) for i in reversed(range(1003))]
    assert [r.id for r in chronological_offers(rows,limit=1000,offset=1000)]==['1000','1001','1002']
