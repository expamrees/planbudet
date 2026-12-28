import json
from datetime import datetime, timezone
from types import SimpleNamespace

import pytest

from app.ingestion.stage_widgets import bundle_observation, normalize_widget, widget_cards


EVENT = "6ad65710bb35349b107f368c"
CARD = f'<div class="t829__grid-item"><a href="#ticketscloud:event={EVENT}&amp;token=public-widget-token">Купить билет</a></div>'


def bundle(**changes):
    payload = {
        "tz": "Europe/Moscow", "closed_sales": True,
        "event": {"id": EVENT, "title": {"text": "Открытый микрофон / 17 ноября / 21:30", "desc": ""},
                  "lifetime": {"start": "2026-11-17 18:30:00"}, "media": {}},
        "venue": {"id": "5d72d3cbcccd321d1725438b", "name": "Stage StandUp Club | Синий зал",
                  "city": {"name": {"en": "Saint Petersburg"}}},
        "sets": {"one": {"prices": [{"nominal": "100.00"}]}},
    }
    payload.update(changes)
    return json.dumps({"event_id": EVENT, "card_html": CARD, "response_body": json.dumps(payload)})


def test_only_explicit_widget_links_are_collected_and_duplicates_collapse():
    cards = widget_cards(CARD + CARD + '<a href="#ticketscloud:event=unverified&token=unknown">Билет</a>')
    assert list(cards) == [EVENT]
    assert cards[EVENT].token == "public-widget-token"


def test_sold_out_does_not_block_a_verified_future_event():
    body = bundle()
    item, _, _ = bundle_observation(body)
    now = datetime(2026, 11, 11, tzinfo=timezone.utc)
    proposal, issues, facts = normalize_widget(item, SimpleNamespace(body=body), now, now)
    assert not issues
    assert proposal.sessions[0].starts_at.isoformat() == "2026-11-17T21:30:00+03:00"
    assert proposal.sessions[0].price.kind == "paid"
    assert facts
    assert item.detail_url.startswith("https://stagestandup.ru/#ticketscloud:event=")


def test_wrong_venue_and_changed_observation_are_rejected():
    with pytest.raises(ValueError):
        bundle_observation(bundle(venue={"id": "another"}))
    with pytest.raises(ValueError):
        bundle_observation(bundle(venue={"id": EVENT, "name": "Another club"}))
    body = bundle()
    item, _, _ = bundle_observation(body)
    item.title_text = "Подменённый заголовок"
    now = datetime(2026, 11, 11, tzinfo=timezone.utc)
    _, issues, _ = normalize_widget(item, SimpleNamespace(body=body), now, now)
    assert issues[0].code == "core_evidence_mismatch"


@pytest.mark.parametrize("room", ["Основной зал", "Красный зал", "Синий зал"])
def test_all_official_club_rooms_are_accepted(room):
    venue = {"id": "670feefad4ced7a4e82991a8", "name": "Stage StandUp Club | " + room,
             "city": {"name": {"en": "Saint Petersburg"}}}
    item, _, _ = bundle_observation(bundle(venue=venue))
    assert item.source_key == "stage-widget:" + EVENT


def test_past_events_remain_blocked_regardless_of_ticket_availability():
    body = bundle()
    item, _, _ = bundle_observation(body)
    now = datetime(2026, 11, 18, tzinfo=timezone.utc)
    _, issues, _ = normalize_widget(item, SimpleNamespace(body=body), now, now)
    assert any(issue.code == "session_started_or_ended" for issue in issues)


def test_utc_clock_must_match_the_published_local_clock():
    body = bundle().replace("18:30:00", "17:30:00")
    with pytest.raises(ValueError, match="widget_clock_not_confirmed"):
        bundle_observation(body)


def test_widget_transport_posts_read_only_request_and_preserves_sold_out_response():
    import httpx
    from app.ingestion.collector import SafeFetcher
    from app.ingestion.stage_widgets import ENDPOINT
    from tests.test_ingestion import FakeRedis

    def response(request):
        assert request.method == "POST"
        assert json.loads(request.content) == {"event": EVENT}
        return httpx.Response(400, json={"error_core": "tickets_sold_out"})

    with httpx.Client(transport=httpx.MockTransport(response)) as client:
        body, mime, metadata = SafeFetcher(client, FakeRedis(), "https://ticketscloud.com").get(
            ENDPOINT, limit=4096, html=False, json_response=True,
            json_body={"event": EVENT}, accepted_statuses=(400,))
    assert json.loads(body)["error_core"] == "tickets_sold_out"
    assert mime == "application/json"
    assert metadata["http_status"] == 400


def test_daily_widget_batches_keep_delayed_tasks_below_broker_visibility(monkeypatch):
    from app.ingestion.tasks import collect_stage_batch, collect_stage_widget

    widgets, continuation = [], []
    monkeypatch.setattr(collect_stage_widget, "apply_async", lambda **job: widgets.append(job))
    monkeypatch.setattr(collect_stage_batch, "apply_async", lambda **job: continuation.append(job))
    result = collect_stage_batch.run("listing", [str(index) for index in range(81)])
    assert result == {"queued": 40}
    assert len(widgets) == 40
    assert max(job["countdown"] for job in widgets) < 900
    assert continuation[0]["countdown"] == 480
    assert len(continuation[0]["args"][1]) == 41
