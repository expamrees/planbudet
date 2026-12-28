from datetime import date
from types import SimpleNamespace

from app.city_reconciliation import reconcile_item, url_key


def test_same_link_with_distinct_session_is_not_a_duplicate():
    url='https://example.org/show/'
    item=SimpleNamespace(detail_url=url,schedule_text='08.11.2026 19:00')
    sessions=[{'starts_on':'2026-11-08','starts_at':'2026-11-08T17:00:00+03:00'}]
    assert reconcile_item(item,{url_key(url):[('show',sessions)]},{},date(2026,11,8))=={
        'status':'needs_primary_verification'}
    sessions[0]['starts_at']='2026-11-08T16:00:00+00:00'
    assert reconcile_item(item,{url_key(url):[('show',sessions)]},{},date(2026,11,8))=={
        'status':'already_published','publication_ids':['show']}


def test_verified_secondary_alias_requires_matching_dates():
    item=SimpleNamespace(detail_url='https://visit-petersburg.ru/event/vystavka-ivan-ayvazovskiy/',
                         schedule_text='16.10.2026 - 10.05.2027')
    session={'starts_on':'2026-10-16','ends_on':'2027-05-10'}
    identities={('rusmuseum','Айвазовский'):[('exhibition',[session])]}
    assert reconcile_item(item,{},identities,date(2026,11,8))['status']=='already_published'
    session['ends_on']='2027-05-11'
    assert reconcile_item(item,{},identities,date(2026,11,8))['status']=='needs_primary_verification'
