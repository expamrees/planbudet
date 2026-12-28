from datetime import datetime
from contextlib import nullcontext

import pytest
from fastapi import HTTPException

from app import content_auto as auto


def test_active_video_prevents_starting_another_post():
    clocks = ["10:30", "12:00", "16:30"]
    rows = [None, {"state": "video"}, {"state": "approved"}]
    assert auto.work_order(rows, clocks) == [1]
    assert auto.work_order(rows, clocks, manual=True) == []
    rows[1]["state"] = "submitted"
    assert auto.work_order(rows, clocks)[0] == 2


def test_insufficient_source_stops_before_author(monkeypatch):
    monkeypatch.setattr(auto, "research_public_event", lambda request: {"research_id": "fixture"})
    monkeypatch.setattr(auto, "read_research", lambda *args: ({"excerpt": "Билеты"}, "https://example.org"))
    monkeypatch.setattr(auto, "threads_copy", lambda *args: pytest.fail("Author was called"))
    with pytest.raises(HTTPException, match="мало подтверждённых"):
        auto.make_draft({"id": "a8192e92-e8a2-4885-b804-c0a04efc4335", "title": "Тест"},
                        datetime.fromisoformat("2026-11-15T19:00:00+03:00"), auto.AutoSettings())


def test_candidates_exclude_repeats_and_sessions_without_lead(monkeypatch):
    def offer(key, category, hour):
        return {"id": key, "categories": [category], "proposal": {"sessions": [
            {"starts_at": f"2026-11-15T{hour}:00:00+03:00"}]}}
    monkeypatch.setattr(auto, "catalog", lambda day: [
        offer("previous", "concert", 20), offer("category", "theatre", 20),
        offer("early", "exhibition", 18), offer("new", "exhibition", 20)])
    earliest = datetime.fromisoformat("2026-11-15T19:00:00+03:00")
    assert [item[0]["id"] for item in auto.candidates(earliest.date(), earliest, {"previous"}, {"theatre"}, {})] == ["new"]


def test_immediate_opens_on_publication_day():
    post_at = datetime.fromisoformat("2026-11-15T21:00:00+03:00")
    assert auto.preparation_opens(auto.AutoSettings(preparation_mode="immediate"), post_at).isoformat() == "2026-11-15T00:01:00+03:00"
    assert auto.preparation_opens(auto.AutoSettings(preparation_hours=4), post_at).hour == 17


def test_three_distinct_event_failures_block_venue():
    class RedisFixture:
        value = None

        def lock(self, *args, **kwargs):
            return nullcontext()

        def hget(self, *args):
            return self.value

        def hset(self, key, field, value):
            self.value = value

    redis = RedisFixture()
    for title in ("Первое", "Первое", "Второе"):
        auto.record_venue_failure(redis, {"venue": "Театр", "title": title}, "Тайм-аут")
    assert not auto.json.loads(redis.value)["blocked"]
    auto.record_venue_failure(redis, {"venue": "Театр", "title": "Третье"}, "Тайм-аут")
    assert auto.json.loads(redis.value)["blocked"]


def test_unavailable_card_is_distinct_from_public_catalog_error(monkeypatch):
    def unavailable(request):
        raise HTTPException(503, "Не удалось завершить исследование карточки. Повторите запрос.")

    monkeypatch.setattr(auto, "research_public_event", unavailable)
    with pytest.raises(auto.ResearchUnavailable):
        auto.make_draft({"id": "a8192e92-e8a2-4885-b804-c0a04efc4335"},
                        datetime.fromisoformat("2026-11-15T19:00:00+03:00"), auto.AutoSettings())
