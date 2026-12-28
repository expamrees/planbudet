from contextlib import nullcontext
import json

import pytest

from app import content_media


@pytest.fixture(autouse=True)
def empty_content_store(monkeypatch):
    from app import event_research

    class EmptyStore:
        def exists(self, key):
            return False

        def get(self, key):
            return None

    def connection():
        return nullcontext(EmptyStore())

    monkeypatch.setattr(content_media, "research_connection", connection)
    monkeypatch.setattr(event_research, "research_connection", connection)


def test_media_status_exposes_only_secure_result_link(monkeypatch):
    def market(method, action, **kwargs):
        assert (method, action, kwargs["params"]["taskId"]) == ("GET", "recordInfo", "task_123")
        return {"state": "success", "resultJson": json.dumps({
            "resultUrls": ["javascript:alert(1)", "https://example.org/cover.png"],
        })}

    monkeypatch.setattr(content_media, "market_request", market)
    assert content_media.content_media_status("task_123") == {
        "state": "success", "url": "https://example.org/cover.png",
    }


def test_images_are_landscape_and_video_is_portrait():
    context = {"title": "Вечер в театре", "excerpt": ""}
    for model in ("gpt-image-2-text-to-image", "nano-banana-pro"):
        payload = content_media.media_input(model, context)
        assert payload["aspect_ratio"] == "16:9"
        assert "План будет!" in payload["prompt"]
        assert '"poster_text"' in payload["prompt"]
    video = content_media.media_input("kling-3.0/video", context)
    assert (video["aspect_ratio"], video["duration"]) == ("9:16", "5")


def test_scripted_reel_uses_three_timed_kling_shots():
    from app.reel_script import ReelScript, kling_reel_input

    script = ReelScript.model_validate({
        "scenes": [{"visual": "A fictional person opens a notebook.", "caption": "Что внутри?"}] * 3,
        "music_mood": "curious", "bpm": 100,
    })
    payload = kling_reel_input(script)
    assert payload["multi_shots"] is True
    assert payload["aspect_ratio"] == "9:16"
    assert [shot["duration"] for shot in payload["multi_prompt"]] == [3, 3, 3]
    assert sum(shot["duration"] for shot in payload["multi_prompt"]) == int(payload["duration"])
    assert all(len(shot["prompt"]) <= 500 for shot in payload["multi_prompt"])


def test_kling_failure_keeps_provider_error(monkeypatch):
    monkeypatch.setattr(content_media, "market_request", lambda *_a, **_kw: {
        "state": "fail", "failCode": "500", "failMsg": "internal error, please try again later.",
    })
    status = content_media.content_media_status("fixture")
    assert status["state"] == "fail"
    assert "500" in status["error"]
    assert "Внутренняя ошибка" in status["error"]
