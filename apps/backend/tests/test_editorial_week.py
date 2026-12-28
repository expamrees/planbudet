from contextlib import nullcontext
from datetime import date, datetime, timedelta
from shutil import which
from uuid import UUID

import pytest
from fastapi import FastAPI, HTTPException
from fastapi.testclient import TestClient

from app import editorial_week as week
from app.postmypost import publication_details


class Queue:
    def __init__(self):
        self.data = {}

    def get(self, key):
        return self.data.get(key)

    def set(self, key, value, **kwargs):
        self.data[key] = value

    def exists(self, key):
        return key in self.data

    def delete(self, key):
        self.data.pop(key, None)

    def hvals(self, key):
        return []

    def lock(self, *args, **kwargs):
        return nullcontext()


def offer(day, number, hour=20, *, conditions=None, price=None, category="music"):
    return {"id": str(UUID(int=number)), "title": f"Событие номер {number}", "venue": "Место",
            "categories": [category], "proposal": {"sessions": [{
                "starts_at": week.post_time(day, f"{hour:02d}:00").isoformat(),
                "price": {"kind": "paid", "minimum": price, "conditions": conditions},
            }]}}


@pytest.fixture
def queue(monkeypatch):
    redis = Queue()
    monkeypatch.setattr(week, "research_connection", lambda: nullcontext(redis))
    return redis


def test_week_plan_has_21_distinct_rubrics_with_moscow_times():
    assert week.WeekSettings().times == ("10:30", "16:30", "20:30")
    assert len({rule[0] for day in week.PLAN for rule in day}) == 21
    assert tuple(week.PLAN[0][0][1]) == tuple(range(7))
    assert week.PLAN[3][0][1] == (1, 2, 3)
    with pytest.raises(ValueError):
        week.WeekSettings(times=("10:30", "10:30", "20:30"))


def test_eligibility_uses_post_time_conditions_and_verified_price():
    day = date(2026, 11, 20)
    at = week.post_time(day, "10:30")
    item = offer(day, 1, conditions="По предварительной записи", price="800")
    session = item["proposal"]["sessions"][0]
    assert week.eligible_session(item, session, day, at, week.PLAN[2][2])
    assert week.eligible_session(item, session, day, at, week.PLAN[3][2])
    assert not week.eligible_session(item, session, day, week.post_time(day, "21:00"), week.PLAN[4][0])
    session["price"]["conditions"] = "Все билеты проданы"
    assert not week.eligible_session(item, session, day, at, week.PLAN[4][0])
    session["price"].update(conditions=None, minimum="801")
    assert not week.eligible_session(item, session, day, at, week.PLAN[3][2])


def test_monday_roundup_checks_seven_dates_and_fits_threads(queue, monkeypatch):
    day = date(2026, 11, 23)
    monkeypatch.setattr(week, "catalog", lambda day: [offer(day, day.day)])
    examined = []
    monkeypatch.setattr(week, "research_candidate", lambda item, category, at, single: examined.append(at.date()) or {
        "offer_id": item["id"], "title": item["title"] * 10, "venue": item["venue"],
        "identity": week.event_identity(item), "category": category, "event_at": at.isoformat(),
    })
    week.configure(week.WeekSettings(enabled=True, account_ids=[1]))
    now = week.post_time(day, "00:01")
    for _ in range(7):
        week.tick(queue, now)
    row = week.read(queue, week.slot_key(day, 0))
    assert row["state"] == "cover"
    assert len(row["text"]) <= 500
    assert examined == [day + timedelta(days=index) for index in range(7)]


def test_preview_runs_after_deadline_keeps_drafts_separate_and_never_sends(queue, monkeypatch):
    day = date(2026, 11, 20)
    monkeypatch.setattr(week, "catalog", lambda target: [offer(day, 1), offer(day, 2)] if target == day else [])
    attempted = []

    def research(item, category, at, single):
        attempted.append(item["id"])
        if item["id"] == str(UUID(int=1)):
            raise HTTPException(503, "Временно не удалось изучить карточку.")
        return {"offer_id": item["id"], "title": item["title"], "venue": item["venue"],
                "identity": week.event_identity(item), "category": category, "event_at": at.isoformat()}

    monkeypatch.setattr(week, "research_candidate", research)
    monkeypatch.setattr(week, "cover_media", lambda *args, **kwargs: (b"image", None))

    def unexpected_send(*args):
        pytest.fail("A preview must never reach PostMyPost")

    monkeypatch.setattr(week, "send", unexpected_send)
    live_config = week.WeekSettings(enabled=True, account_ids=[7])
    week.configure(live_config)
    week.save(queue, "preview-run", {"id": "calibration", "day": str(day), "running": True,
                                    "settings": live_config.model_dump()})
    for _ in range(15):
        week.tick_preview(queue, week.post_time(day, "23:00"))
    assert attempted == [str(UUID(int=1)), str(UUID(int=2))]
    assert week.read(queue, "preview:calibration:" + week.slot_key(day, 0))["state"] == "draft"
    assert week.read(queue, week.slot_key(day, 0)) is None
    assert not week.read(queue, "preview-run")["running"]


def test_ambiguous_delivery_is_not_repeated(queue, monkeypatch):
    now = datetime.now(week.MOSCOW)
    key = week.slot_key(now.date(), 0)
    config = week.WeekSettings(enabled=True, account_ids=[1, 2])
    week.configure(config)
    row = {"state": "ready", "post_at": (now + timedelta(hours=2)).isoformat(),
           "text": "Анонс", "label": "События", "groups": {"video": [1], "image": [2]}, "project": 1}
    queue.set(week.PREFIX + key + ":image", b"image")
    queue.set(week.PREFIX + key + ":video", b"video")
    attempts = []

    def deliver(_project, accounts, *args, **kwargs):
        attempts.append(accounts)
        if accounts == [2]:
            raise HTTPException(502, "Неизвестно, была ли принята отправка.")
        return {"id": 10}

    monkeypatch.setattr(week, "publish", deliver)
    monkeypatch.setattr(week, "catalog", lambda day: [])
    week.send(queue, key, row, config, week.PLAN[0][0])
    week.tick(queue, now.replace(hour=9))
    assert attempts == [[1], [2]]
    saved = week.read(queue, key)
    assert saved["state"] == "sending"
    assert saved["receipts"]["video"]["id"] == 10


def test_editor_routes_use_integer_url_slot_and_return_binary_preview(queue):
    app = FastAPI()
    app.include_router(week.router)
    app.dependency_overrides[week.authenticate] = lambda: None
    client = TestClient(app)
    day = datetime.now(week.MOSCOW).date()
    queue.set(week.PREFIX + week.slot_key(day, 0) + ":image", b"jpeg")
    assert client.get("/editor/editorial-week").json()["day"] == str(day)
    assert client.post("/editor/editorial-week/prepare", json={"day": str(day)}).status_code == 503
    queue.set(week.PREFIX + "preview-worker", "1")
    assert client.post("/editor/editorial-week/prepare", json={"day": str(day)}).json()["running"]
    assert client.post("/editor/editorial-week/prepare", json={"day": str(day)}).status_code == 409
    preview = client.get(f"/editor/editorial-week/slots/{day}/0/image")
    assert preview.status_code == 200
    assert preview.headers["content-type"] == "image/jpeg"
    assert preview.content == b"jpeg"
    assert client.get(f"/editor/editorial-week/slots/{day}/3/image").status_code == 422


def test_weekly_instagram_photo_preserves_reels_contract():
    assert publication_details("instagram", 1, "Название", "Текст", "image/jpeg",
                               instagram_feed=True)["publication_type"] == 1
    with pytest.raises(HTTPException):
        publication_details("instagram", 1, "Название", "Текст", "image/jpeg")


@pytest.mark.skipif(not which("ffmpeg"), reason="FFmpeg not installed")
def test_cover_encodes_jpeg_and_loop():
    image, video = week.cover_media("Пятница и выходные", [
        {"title": "Орган в планетарии", "event_at": "2026-11-20T19:00:00+03:00"},
    ], animated=True)
    assert image[:3] == b"\xff\xd8\xff"
    assert video[4:8] == b"ftyp"
