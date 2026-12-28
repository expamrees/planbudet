import json
from unittest.mock import patch

import httpx
import pytest
from fastapi import HTTPException
from pydantic import SecretStr

from app import threads_copy


@pytest.mark.parametrize("quote,accepted", [("Камеры XIX века", True), ("Вход бесплатный", False)])
def test_threads_copy_accepts_only_source_quotes(monkeypatch, quote, accepted):
    monkeypatch.setattr(threads_copy.settings, "openai_api_key", SecretStr("test-key"))
    monkeypatch.setattr(threads_copy.settings, "threads_ai_model", "test-model")
    monkeypatch.setattr(threads_copy, "source_context", lambda _: (
        {"title": "История фотографии", "excerpt": "Камеры XIX века на выставке."},
        "https://example.org/afisha",
    ))

    def reply(request):
        payload = json.loads(request.content)
        assert payload["store"] is False
        assert "Камеры XIX века" in payload["input"]
        return httpx.Response(200, json={"status": "completed", "output": [
            {"content": [{"type": "output_text", "text": json.dumps({
                "hook": "Тречане, взгляните сюда.",
                "comment": "Я бы задержался у этого экспоната.",
                "quote": quote,
            })}]},
        ]})

    client = httpx.Client(transport=httpx.MockTransport(reply))
    event = threads_copy.ThreadsEvent(offer_id="f61fe848-5d24-4b91-be16-6a892d9b1aaf")
    with patch.object(threads_copy.httpx, "Client", return_value=client):
        if accepted:
            assert threads_copy.threads_copy(event).quote == quote
        else:
            with pytest.raises(HTTPException) as error:
                threads_copy.threads_copy(event)
            assert error.value.status_code == 502


def test_web_search_returns_cited_links_only(monkeypatch):
    monkeypatch.setattr(threads_copy, "active_prompt", lambda key, default: default)
    def reply(request):
        payload = json.loads(request.content)
        assert payload["tools"] == [{"type": "web_search"}]
        return httpx.Response(200, json={"output": [{"content": [{
            "text": "https://unverified.example",
            "annotations": [
                {"type": "url_citation", "url": "https://organizer.example/event"},
                {"type": "url_citation", "url": "http://unverified.example/event"},
            ],
        }]}]})

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        assert threads_copy.find_sources(client, {}, "test-model", {}, "") == [
            "https://organizer.example/event",
        ]


def test_kie_structured_draft_uses_same_quote_check(monkeypatch):
    monkeypatch.setattr(threads_copy.settings, "threads_ai_provider", "kie")
    monkeypatch.setattr(threads_copy.settings, "kie_api_key", SecretStr("test-kie"))
    monkeypatch.setattr(threads_copy, "source_context", lambda _: (
        {"title": "Выставка", "excerpt": "Камеры XIX века на выставке."},
        "https://example.org/afisha",
    ))

    def reply(request):
        assert request.url.host == "api.kie.ai"
        assert request.headers["authorization"] == "Bearer test-kie"
        assert "quote" in json.loads(request.content)["messages"][0]["content"][0]["text"]
        return httpx.Response(200, json={"choices": [{
            "finish_reason": "stop",
            "message": {"content": json.dumps({
                "hook": "Тречане, взгляните сюда.",
                "comment": "Мне уже любопытно.",
                "quote": "Выставка бесплатная",
            })},
        }]})

    client = httpx.Client(transport=httpx.MockTransport(reply))
    event = threads_copy.ThreadsEvent(offer_id="f61fe848-5d24-4b91-be16-6a892d9b1aaf")
    with patch.object(threads_copy.httpx, "Client", return_value=client):
        with pytest.raises(HTTPException, match="Kie не вернул пригодный черновик"):
            threads_copy.threads_copy(event)


def test_kie_gpt_keeps_draft_without_unverified_quote():
    def reply(request):
        assert request.url.path == "/codex/v1/responses"
        return httpx.Response(200, json={"status": "completed", "output": [{
            "content": [{"type": "output_text", "text": json.dumps({
                "hook": "Петербург в объективе.",
                "comment": "Хочется увидеть этот взгляд на город.",
                "quote": "Вход свободный",
            })}],
        }]})

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        draft = threads_copy.kie_gpt_copy(client, {}, {"excerpt": "Лекция о фотографии."}, "gpt-5-6-sol", "")
    assert draft.hook == "Петербург в объективе."
    assert draft.quote == ""


def test_source_detail_recovers_program_without_the_event_title():
    title = "Французский разговорный клуб"
    excerpt = f"{title}. В программе обсуждение современной французской литературы и обмен любимыми книгами."
    detail = threads_copy.source_detail(excerpt, title)
    assert detail == "В программе обсуждение современной французской литературы и обмен любимыми книгами."
    assert detail in excerpt
    assert not threads_copy.source_detail(f"{title}. Регистрация бесплатная.", title)


def test_story_author_receives_only_distinct_verified_fragments():
    setup = "Герои начинают вечер с игры в стикеры."
    twist = "Зрители в зале голосуют за поступки главных героев."
    calls = []

    def reply(request):
        text = json.loads(request.content)["input"][0]["content"][0]["text"]
        payload = json.loads(text.rsplit("\n", 1)[1])
        calls.append(payload)
        if len(calls) == 1:
            data = {"setup": 1, "development": 999, "audience_detail": 2}
        elif len(calls) == 2:
            assert payload["evidence"] == {"setup": setup, "audience_detail": twist}
            assert "excerpt" not in payload
            data = {"body": "Всё начинается со стикеров. А дальше зал голосует за поступки героев."}
        else:
            data = {"status":"ready", "supported_line":"зал голосует за поступки героев", "feedback":""}
        return httpx.Response(200, json={"status": "completed", "output": [
            {"content": [{"type": "output_text", "text": json.dumps(data)}]},
        ]})

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        body, evidence, mode = threads_copy.kie_story(
            client, {}, {"title": "Спектакль", "excerpt": f"{setup} {twist}"},
            "gpt-5-6-sol", "", 200,
        )
    assert "зал голосует" in body
    assert evidence.development == ""


def test_removed_gemini_pro_is_rejected():
    from pydantic import ValidationError

    with pytest.raises(ValidationError):
        threads_copy.ThreadsEvent(offer_id="f61fe848-5d24-4b91-be16-6a892d9b1aaf", kie_model="gemini-3.1-pro")


@pytest.mark.parametrize("first_body, first_review", [
    ({"body": "Автор — Чехов. Вечер обещает массу эмоций."},
     {"status": "rewrite", "supported_line": "", "feedback": "Расскажи про курортную встречу."}),
    ({"wrong_field": "Черновик"}, None),
])
def test_story_recovers_from_weak_draft_or_bad_format(first_body, first_review):
    synopsis = "Курортная встреча заставляет Гурова иначе посмотреть на прежнюю жизнь."
    revised = {"body": "После курортной встречи Гуров иначе смотрит на свою прежнюю жизнь."}
    replies = [{"setup": 1}, first_body]
    if first_review:
        replies.append(first_review)
    replies += [revised, {"status": "ready", "supported_line": revised["body"], "feedback": ""}]
    calls = []

    def reply(request):
        prompt = json.loads(request.content)["input"][0]["content"][0]["text"]
        calls.append(json.loads(prompt.rsplit("\n", 1)[1]))
        data = replies[len(calls) - 1]
        return httpx.Response(200, json={"status": "completed", "output": [
            {"content": [{"type": "output_text", "text": json.dumps(data)}]},
        ]})

    with httpx.Client(transport=httpx.MockTransport(reply)) as client:
        body, _, mode = threads_copy.kie_story(client, {}, {"title": "Дама с собачкой", "excerpt": synopsis},
                                         "gpt-5-6-sol", "", 200)
    assert body == revised["body"]
    assert calls[-2]["revision_feedback"]


def test_story_fragments_reject_staff_and_runtime():
    assert not threads_copy.story_fragments(
        "Режиссёр — Анатолий Праудин. Спектакль в одном действии без антракта.", "Дама с собачкой",
    )


def test_kie_story_retries_only_the_timed_out_stage(monkeypatch):
    import json

    calls = []

    def fake(_client, _headers, _model, _prompt, data, *, timeout=36):
        calls.append((data, timeout))
        if "fragments" in data:
            return '{"setup":1}'
        if "revision_feedback" in data and timeout == 36:
            raise httpx.ReadTimeout("slow provider")
        if "revision_feedback" in data:
            return '{"body":"Курортная встреча меняет взгляд Гурова на прежнюю жизнь."}'
        return json.dumps({"status": "ready", "supported_line": data["body"], "feedback": ""})

    monkeypatch.setattr(threads_copy, "kie_gpt_json", fake)
    context = {"title": "Дама с собачкой", "excerpt": "Курортная встреча заставляет Гурова пересмотреть свою прежнюю жизнь."}
    draft, _, mode = threads_copy.kie_story(None, {}, context, "gpt-5-6-sol", "", 220)
    assert "Курортная встреча" in draft
    assert [timeout for _, timeout in calls] == [36, 36, 60, 36]


def test_reviewer_timeout_uses_source_quote_instead_of_unchecked_draft(monkeypatch):
    source = "Курортная встреча заставляет Гурова пересмотреть свою прежнюю жизнь."
    calls = []

    def fake(_client, _headers, _model, _prompt, data, **_kwargs):
        calls.append(data)
        if "fragments" in data:
            return '{"setup":1}'
        if "revision_feedback" in data:
            return '{"body":"В финале Гуров уезжает в Париж."}'
        raise httpx.ReadTimeout("reviewer")

    monkeypatch.setattr(threads_copy, "kie_gpt_json", fake)
    body, _, mode = threads_copy.kie_story(None, {}, {"title":"Дама с собачкой", "excerpt":source},
                                         "gpt-5-6-sol", "", 160)
    assert body == f"«{source}»"
    assert mode == "source_quote"
    assert len(calls) == 3
