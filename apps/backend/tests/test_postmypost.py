import json
from contextlib import nullcontext
from datetime import datetime, timedelta, timezone

import pytest
from fastapi import HTTPException

from app import postmypost


def test_destinations_never_returns_other_projects(monkeypatch):
    monkeypatch.setattr(postmypost.settings, "postmypost_project_id", None)
    monkeypatch.setattr(postmypost, "rows", lambda *_args, **_kwargs: [{"id": 23, "name": "Другой проект"}])
    assert postmypost.destinations(None)["accounts"] == []
    assert postmypost.destinations(None)["project"] is None


def test_destinations_discover_new_channels_and_hide_disconnected(monkeypatch):
    monkeypatch.setattr(postmypost.settings, "postmypost_project_id", 3)
    data = {
        "projects": [{"id": 3, "name": "Афиша"}],
        "channels": [{"id": 7, "code": "odnoklassniki"}, {"id": 81, "code": "new", "name": "Новый канал"}],
        "accounts": [{"id": 20, "chanel_id": 7, "connection_status": 1},
                     {"id": 21, "channel_id": 81, "connection_status": 1},
                     {"id": 22, "channel_id": 81, "connection_status": 0}],
    }
    monkeypatch.setattr(postmypost, "rows", lambda _, path, **kwargs: data[path])
    accounts = postmypost.destinations(None)["accounts"]
    assert [(row["id"], row["label"]) for row in accounts] == [(20, "Одноклассники"), (21, "Новый канал")]


def test_youtube_and_threads_use_distinct_publication_types():
    assert postmypost.publication_details("threads", 9, "", "Текст", None)["publication_type"] == 1
    assert postmypost.publication_details("youtube", 8, "Название", "", "video/mp4") == {
        "account_id": 8, "publication_type": 4, "content": "", "title": "Название", "youtube_privacy_status": 1,
    }
    with pytest.raises(HTTPException) as error:
        postmypost.publication_details("instagram", 8, "Название", "", "image/png")
    assert error.value.status_code == 422


def test_publish_sends_processed_file_once(monkeypatch):
    cache = {}
    calls = []

    class Cache:
        def set(self, key, value, *, nx=False, ex=None):
            if nx and key in cache:
                return False
            cache[key] = value.encode()
            return True

        def get(self, key):
            return cache.get(key)

        def delete(self, key):
            cache.pop(key, None)

    monkeypatch.setattr(postmypost, "api_client", lambda: nullcontext(None))
    monkeypatch.setattr(postmypost.Redis, "from_url", lambda *_args, **_kwargs: nullcontext(Cache()))
    monkeypatch.setattr(postmypost, "destinations", lambda _: {
        "project": {"id": 3}, "accounts": [{"id": 7, "name": "Афиша", "platform": "youtube"},
                                              {"id": 8, "name": "Группа", "platform": "vkontakte"}],
    })
    monkeypatch.setattr(postmypost, "upload_media", lambda *_: 99)

    def api(_client, method, path, **kwargs):
        calls.append((method, path, kwargs["json"]))
        return {"id": 77, "publication_status": 5}

    monkeypatch.setattr(postmypost, "api", api)
    args = (3, 7, "Название", "Анонс", b"video", "video/mp4")
    assert postmypost.publish(*args) == postmypost.publish(*args)
    assert len(calls) == 1
    assert calls[0][2]["details"][0]["file_ids"] == [99]
    assert calls[0][2]["publication_status"] == 5
    assert json.loads(next(iter(cache.values())))["id"] == 77

    scheduled = datetime.now(timezone.utc).replace(microsecond=0) + timedelta(hours=2)
    result = postmypost.publish(3, [8, 7], "Название", "Анонс", b"video", "video/mp4", scheduled)
    assert result == postmypost.publish(3, [7, 8], "Название", "Анонс", b"video", "video/mp4", scheduled)
    assert len(calls) == 2
    payload = calls[-1][2]
    assert payload["account_ids"] == [7, 8]
    assert payload["post_at"] == scheduled.isoformat()
    assert [detail["publication_type"] for detail in payload["details"]] == [4, 1]
    assert [detail["file_ids"] for detail in payload["details"]] == [[99], [99]]
