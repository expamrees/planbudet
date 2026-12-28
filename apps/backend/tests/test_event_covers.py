from types import SimpleNamespace

from app import event_covers
from app.offers import offer_image


def test_approved_cover_survives_new_source_image(monkeypatch):
    monkeypatch.setattr(event_covers, 'COVERS', {'https://example.org/event': {
        'status': 'approved', 'image': '/art/approved.png'}})
    item = SimpleNamespace(title_text='Event', locators={'image_url': 'https://example.org/new.jpg'})
    assert offer_image('test', item, 'https://example.org/event/?ticket=1') == '/art/approved.png'


def test_reviewed_cover_only_replaces_the_exact_audited_image(monkeypatch):
    monkeypatch.setattr(event_covers, 'COVERS', {'https://example.org/event': {
        'status': 'reviewed', 'image': 'full.jpg', 'replaces_image': 'thumbnail.jpg'}})
    item = SimpleNamespace(title_text='Event', locators={'image_url': 'thumbnail.jpg'})
    assert offer_image('test', item, 'https://example.org/event') == 'full.jpg'
    item.locators['image_url'] = 'new-organizer-image.jpg'
    assert offer_image('test', item, 'https://example.org/event') == 'new-organizer-image.jpg'


def test_shared_calendar_cover_is_scoped_to_event_title(monkeypatch):
    monkeypatch.setattr(event_covers, 'COVERS', {'https://example.org::night event': {
        'status': 'reviewed', 'image': 'night.png'}})
    assert event_covers.event_cover('https://example.org/#events', 'Night  Event')['image'] == 'night.png'
    assert event_covers.event_cover('https://example.org/#events', 'Morning Event') is None


def test_unreviewed_candidate_is_never_published(monkeypatch):
    monkeypatch.setattr(event_covers, 'COVERS', {'https://example.org/event': {
        'status': 'pending_visual_review', 'image': 'wrong.jpg'}})
    assert event_covers.event_cover('https://example.org/event') is None


def test_query_event_ids_are_not_merged():
    assert event_covers.cover_key('https://example.org/event?id=1&utm_source=vk') == 'https://example.org/event?id=1'
    assert event_covers.cover_key('https://example.org/event?id=1') != event_covers.cover_key('https://example.org/event?id=2')
