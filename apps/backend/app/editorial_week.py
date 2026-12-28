"""Schedule the weekly editorial edition through a Redis queue."""
import argparse
import hashlib
import json
import logging
import re
import subprocess
from datetime import date, datetime, time, timedelta
from decimal import Decimal
from threading import Thread
from time import sleep
from typing import Annotated, Literal
from urllib.parse import urlencode
from uuid import uuid4

import httpx
from fastapi import APIRouter, Depends, HTTPException, Response
from pydantic import Field, model_validator
from redis.exceptions import LockError, RedisError

from app.content_auto import MOSCOW, PREFIX as VIDEO_PREFIX, SITE, catalog, venue_key
from app.editor import authenticate
from app.editorial_cover import cover_media
from app.event_research import ResearchRequest, normalized, research_connection, research_public_event
from app.postmypost import get_destinations, publication_details, publish
from app.schemas import StrictModel
from app.threads_copy import ThreadsEvent, story_fragments, threads_copy

PREFIX = "content:editorial-week:"
TTL = 14 * 86400
CLOCK = r"^(?:[01]\d|2[0-3]):[0-5]\d$"
Clock = Annotated[str, Field(pattern=CLOCK)]
Slot = Annotated[int, Field(ge=0, le=2)]
BOOKING = re.compile(r'по (?:предварительной )?(?:записи|регистрации)|(?:регистрация|запись) (?:обязательна|необходима)', re.I)
UNAVAILABLE = re.compile(r'все билеты проданы|билеты распроданы|мест нет|места закончились', re.I)
router = APIRouter(prefix="/editor/editorial-week", dependencies=[Depends(authenticate)])
logger = logging.getLogger(__name__)

# label, date offsets from publication, number of events, category preference, filter
PLAN = (
    (("Неделя вне дома", range(7), 7, (), ""),
     ("Необычное событие недели", range(7), 1, ("show", "festival", "exhibition"), ""),
     ("Что посетить во вторник или среду", (1, 2), 2, (), "")),
    (("Что успеть сегодня вечером", (0,), 3, (), "evening"),
     ("Попробовать впервые", (0, 1, 2, 3), 1, ("workshop", "tour"), "category"),
     ("Один повод выйти в среду", (1,), 1, (), "")),
    (("Середина недели", (0, 1), 2, (), ""),
     ("Планы вдвоём или компанией", (0, 1, 2, 3, 4), 3, ("boardgames", "quiz", "show", "theatre"), ""),
     ("Выходные по записи", (3, 4), 2, (), "booking")),
    (("Пятница и выходные", (1, 2, 3), 3, (), ""),
     ("Одно событие выходных", (2, 3), 1, (), ""),
     ("Выходные с небольшим бюджетом", (2, 3), 3, (), "budget")),
    (("Куда пойти после работы", (0,), 3, (), "evening"),
     ("Суббота по настроению", (1,), 4, ("exhibition", "sport", "children", "boardgames"), ""),
     ("Один яркий анонс на субботу", (1,), 1, (), "")),
    (("Что ещё можно посетить сегодня", (0,), 3, (), ""),
     ("Воскресенье с планом", (1,), 3, (), ""),
     ("Воскресное событие крупным планом", (1,), 1, (), "")),
    (("Куда выбраться сегодня", (0,), 3, (), ""),
     ("Следующая неделя", range(1, 8), 4, (), ""),
     ("Один повод выйти в понедельник", (1,), 1, (), "")),
)
DAYS = ("Понедельник", "Вторник", "Среда", "Четверг", "Пятница", "Суббота", "Воскресенье")


class WeekSettings(StrictModel):
    enabled: bool = False
    approval: bool = False
    times: tuple[Clock, Clock, Clock] = ("10:30", "16:30", "20:30")
    animation_slot: int | None = Field(default=1, ge=0, le=2)
    account_ids: list[int] = Field(default_factory=list, max_length=20)

    @model_validator(mode="after")
    def validate_schedule(self):
        if list(self.times) != sorted(set(self.times)) or self.times[0] < "00:10":
            raise ValueError("Укажите три времени по порядку начиная с 00:10.")
        if self.enabled and not self.account_ids:
            raise ValueError("Выберите хотя бы одну площадку PostMyPost.")
        return self


class PreviewRequest(StrictModel):
    day: date


class DraftEdit(StrictModel):
    text: str = Field(min_length=1, max_length=500)
    approve: bool = False


def read(redis, key, default=None):
    raw = redis.get(PREFIX + key)
    return json.loads(raw) if raw else default


def save(redis, key, value):
    redis.set(PREFIX + key, json.dumps(value, ensure_ascii=False), ex=None if key == "settings" else TTL)


def config_for(redis):
    return WeekSettings.model_validate(read(redis, "settings", {}))


def slot_key(day, slot):
    return f"{day}:{slot}"


def post_time(day, clock):
    return datetime.combine(day, time.fromisoformat(clock), MOSCOW)


def expiry(row):
    return datetime.fromisoformat(row["post_at"]) - timedelta(minutes=3)


def display(row):
    if not row:
        return row
    return {key: value for key, value in row.items() if key not in {"attempted", "delivery_intent", "groups"}}


@router.get("")
def overview():
    now = datetime.now(MOSCOW)
    day = now.date()
    with research_connection() as redis:
        config = config_for(redis)
        return {"day": day, "settings": config, "worker_online": bool(redis.exists(PREFIX + "worker")),
                "preview_worker_online": bool(redis.exists(PREFIX + "preview-worker")),
                "preview": preview_overview(redis, read(redis, "preview-run")),
                "week": [{"day": name, "labels": [rule[0] for rule in PLAN[index]]}
                         for index, name in enumerate(DAYS)],
                "slots": [display(read(redis, slot_key(day, index))) or
                          {"label": rule[0], "state": "waiting", "post_at": post_time(day, config.times[index])}
                          for index, rule in enumerate(PLAN[day.weekday()])]}


@router.post("")
def configure(config: WeekSettings):
    with research_connection() as redis:
        save(redis, "settings", config.model_dump())
    return config


def preview_overview(redis, job):
    if not job:
        return None
    day = date.fromisoformat(job["day"])
    config = WeekSettings.model_validate(job["settings"])
    namespace = f"preview:{job['id']}:"
    slots = [display(read(redis, namespace + slot_key(day, index))) or
             {"label": rule[0], "state": "waiting", "post_at": post_time(day, config.times[index])}
             for index, rule in enumerate(PLAN[day.weekday()])]
    return {"day": day, "running": job["running"], "slots": slots}


@router.post("/prepare")
def prepare(request: PreviewRequest):
    today = datetime.now(MOSCOW).date()
    if not today <= request.day <= today + timedelta(days=14):
        raise HTTPException(422, "Выберите дату от сегодняшнего дня до двух недель вперёд.")
    try:
        with research_connection() as redis, redis.lock(PREFIX + "preview-request", timeout=15, blocking_timeout=0):
            if not redis.exists(PREFIX + "preview-worker"):
                raise HTTPException(503, "Обработчик черновиков не подключён. Запуск не поставлен в очередь.")
            job = read(redis, "preview-run", {})
            if job.get("running"):
                raise HTTPException(409, "Подготовка черновиков уже идёт.")
            job = {"id": uuid4().hex, "day": str(request.day), "running": True,
                   "settings": config_for(redis).model_dump()}
            save(redis, "preview-run", job)
            return preview_overview(redis, job)
    except LockError:
        raise HTTPException(409, "Подготовка черновиков уже запускается.") from None


@router.post("/slots/{day}/{slot}")
def edit(day: date, slot: Slot, request: DraftEdit):
    if day != datetime.now(MOSCOW).date():
        raise HTTPException(409, "Дата очереди изменилась. Обновите вкладку.")
    key = slot_key(day, slot)
    try:
        with research_connection() as redis, redis.lock(PREFIX + key + ":lock", timeout=45, blocking_timeout=0):
            row = read(redis, key)
            if not row or row["state"] != "review" or datetime.now(MOSCOW) >= expiry(row):
                raise HTTPException(409, "Черновик уже недоступен для редактирования.")
            if not request.text.strip():
                raise HTTPException(422, "Текст пуст.")
            row.update(text=request.text.strip(), state="ready" if request.approve else "review")
            save(redis, key, row)
            return display(row)
    except LockError:
        raise HTTPException(409, "Обработчик обновляет карточку.") from None


@router.get("/slots/{day}/{slot}/{kind}")
def preview(day: date, slot: Slot, kind: Literal["image", "video"]):
    with research_connection() as redis:
        data = redis.get(PREFIX + slot_key(day, slot) + ":" + kind)
    return media_response(data, kind)


@router.get("/preview-slots/{day}/{slot}/{kind}")
def preview_media(day: date, slot: Slot, kind: Literal["image", "video"]):
    with research_connection() as redis:
        job = read(redis, "preview-run", {})
        if job.get("day") != str(day):
            raise HTTPException(404, "Этот прогон уже недоступен.")
        data = redis.get(PREFIX + f"preview:{job['id']}:" + slot_key(day, slot) + ":" + kind)
    return media_response(data, kind)


def media_response(data, kind):
    if not data:
        raise HTTPException(404, "Обложка пока недоступна.")
    return Response(data, media_type="video/mp4" if kind == "video" else "image/jpeg",
                    headers={"Cache-Control": "private, no-store", "X-Content-Type-Options": "nosniff"})


def compact(value, limit):
    value = " ".join(value.split())
    return value if len(value) <= limit else value[:limit - 1].rstrip() + "…"


def event_identity(offer):
    return normalized(offer["title"]) + "|" + venue_key(offer)


def event_link(day, slot, event=None, *, first_day=None):
    target = event["event_at"][:10] if event else first_day or day.isoformat()
    params = {"utm_source": "crosspost", "utm_medium": "social", "utm_campaign": "editorial-week",
              "utm_content": f"{day:%Y%m%d}-{slot + 1}", "on": target}
    if event:
        params.update(event=event["offer_id"], at=event["event_at"])
    return f"{SITE}/afisha?{urlencode(params)}" + (f"#{event['offer_id']}" if event else "")


def make_caption(day, slot, label, events):
    if len(events) == 1:
        event = events[0]
        at = datetime.fromisoformat(event["event_at"])
        link = event_link(day, slot, event)
        info = f"«{compact(event['title'], 70)}»\n{at:%d.%m · %H:%M} · {compact(event['venue'], 42)}\n{link}"
        body = compact(event.get("body", ""), max(1, 498 - len(info)))
        return f"{body}\n\n{info}" if body else info
    link = event_link(day, slot, first_day=events[0]["event_at"][:10])
    stamps = [datetime.fromisoformat(event["event_at"]).strftime("%d.%m %H:%M") for event in events]
    limit = (500 - len(label) - len(link) - 3 - sum(len(stamp) + 4 for stamp in stamps)) // len(events)
    lines = [f"{stamp} · {compact(event['title'], limit)}" for stamp, event in zip(stamps, events, strict=True)]
    return f"{label}\n" + "\n".join(lines) + "\n\n" + link


def eligible_session(offer, session, day, post_at, rule):
    _, _, _, categories, condition = rule
    price = session.get("price") or {}
    conditions = price.get("conditions") or ""
    if offer.get("adult_only") or UNAVAILABLE.search(conditions) or not session.get("starts_at"):
        return None
    at = datetime.fromisoformat(session["starts_at"]).astimezone(MOSCOW)
    if at.date() != day or at <= post_at or condition == "evening" and at.hour < 17:
        return None
    if condition == "category" and not set(categories).intersection(offer["categories"]):
        return None
    if condition == "booking" and not BOOKING.search(conditions):
        return None
    if condition == "budget":
        amount = price.get("maximum") or price.get("minimum")
        if price.get("kind") != "free" and not (price.get("kind") == "paid" and amount is not None and Decimal(str(amount)) <= 800):
            return None
    return at


def next_candidate(redis, day, row, rule, post_at, namespace=""):
    _, offsets, total, preferred, _ = rule
    venue_issues = map(json.loads, redis.hvals(VIDEO_PREFIX + "venue-issues"))
    shared_blocklist = {issue["key"] for issue in venue_issues if issue.get("blocked")}
    used = {event["identity"] for event in row["events"]}
    recent = set()
    categories = {event["category"] for event in row["events"]}
    for back in range(1 if namespace else 7):
        for other in range(3):
            if back == 0 and other == row["slot"]:
                continue
            previous = read(redis, namespace + slot_key(day - timedelta(days=back), other)) or {}
            events = previous.get("events", []) if previous.get("state") not in {"failed", "expired", "skipped"} else []
            if previous.get("single") == (total == 1):
                recent.update(event["identity"] for event in events)
            if back == 0:
                categories.update(event["category"] for event in events)
    covered_days = {event["event_at"][:10] for event in row["events"]}
    best = None
    for offset in offsets:
        target = day + timedelta(days=offset)
        if str(target) in row.get("exhausted_days", []):
            continue
        if total >= len(offsets) > 1 and str(target) in covered_days and not row.get("fill_remaining"):
            continue
        candidates = []
        for offer in catalog(target):
            identity = event_identity(offer)
            if identity in used or identity in recent or venue_key(offer) in shared_blocklist:
                continue
            matches = [at for session in offer["proposal"]["sessions"]
                       if (at := eligible_session(offer, session, target, post_at, rule))]
            key = f"{offer['id']}:{target}"
            if matches and key not in row["attempted"]:
                category = next(iter(offer["categories"]), "")
                genre_rank = next((index for index, item in enumerate(preferred)
                                   if item in offer["categories"]), len(preferred))
                rank = (str(target) in covered_days, category in categories, genre_rank, min(matches))
                candidates.append((rank, key, offer, category))
        if candidates:
            candidate = min(candidates, key=lambda item: item[0])
            if best is None or candidate[0] < best[0]:
                best = candidate
            # The one-per-day editions prioritise each date in chronological order.
            if total >= len(offsets) > 1 and not row.get("fill_remaining"):
                break
        else:
            row.setdefault("exhausted_days", []).append(str(target))
    if best:
        rank, key, offer, category = best
        return key, offer, category, rank[-1]
    if total > len(offsets) > 1 and not row.get("fill_remaining"):
        row.update(fill_remaining=True, exhausted_days=[])
        return next_candidate(redis, day, row, rule, post_at, namespace)
    return None


def research_candidate(offer, category, at, single):
    brief = research_public_event(ResearchRequest(offer_id=offer["id"], starts_at=at))
    if UNAVAILABLE.search(brief["excerpt"]):
        raise HTTPException(422, "В источнике нет доступных мест.")
    fragments = story_fragments(brief["excerpt"], offer["title"])
    if not fragments or sum(len(text) for text in fragments.values()) < 100:
        raise HTTPException(422, "В источнике мало подтверждённых деталей программы.")
    event = {"offer_id": offer["id"], "title": offer["title"], "venue": offer["venue"],
             "category": category, "identity": event_identity(offer), "event_at": at.isoformat(),
             "source": brief["source_url"], "excerpt": brief["excerpt"][:3000]}
    if single:
        draft = threads_copy(ThreadsEvent(offer_id=offer["id"], research_id=brief["research_id"],
                                         kie_model="gpt-5-6-sol", body_limit=165, require_review=True))
        if draft.review_mode != "reviewed" or not draft.body:
            raise HTTPException(422, "Текст не прошёл проверку по источнику.")
        event["body"] = draft.body
    return event


def still_available(event, offers, rule, post_at):
    at = datetime.fromisoformat(event["event_at"])
    return any(offer["id"] == event["offer_id"] and offer["title"] == event["title"] and
               offer["venue"] == event["venue"] and
               any(eligible_session(offer, session, at.date(), post_at, rule) == at
                   for session in offer["proposal"]["sessions"])
               for offer in offers)


def send(redis, key, row, config, rule):
    post_at = datetime.fromisoformat(row["post_at"])
    if not row.get("groups"):
        # Recheck against the live catalog before committing the first delivery.
        by_day = {}
        for event in row["events"]:
            day = date.fromisoformat(event["event_at"][:10])
            if day not in by_day:
                by_day[day] = catalog(day)
            if not still_available(event, by_day[day], rule, post_at):
                raise HTTPException(422, "Событие изменилось в афише. Публикация остановлена.")
        data = get_destinations()
        groups = {}
        for account in data["accounts"]:
            if account["id"] not in config.account_ids:
                continue
            if account["platform"] == "youtube" and not row["animated"]:
                continue
            video_platforms = {"instagram", "youtube", "threads", "vkontakte", "odnoklassniki", "telegram"}
            kind = "video" if row["animated"] and account["platform"] in video_platforms else "image"
            media_type = "video/mp4" if kind == "video" else "image/jpeg"
            detail = publication_details(account["platform"], account["id"], row["label"], row["text"],
                                         media_type, instagram_feed=True)
            groups.setdefault(kind, []).append(detail["account_id"])
        if not groups or not data["project"]:
            raise HTTPException(422, "Нет подключённых площадок для этого формата выпуска.")
        row.update(groups=groups, project=data["project"]["id"])
    for kind, accounts in row["groups"].items():
        if kind in row.get("receipts", {}):
            continue
        media = redis.get(PREFIX + key + ":" + kind)
        if not media:
            raise HTTPException(422, "У выпуска отсутствует готовая обложка.")
        current = config_for(redis)
        if not current.enabled:
            return
        if not set(accounts) <= set(current.account_ids):
            if not row.get("receipts"):
                row.pop("groups", None)
                return
            raise HTTPException(422, "Список площадок изменился после частичной отправки. Проверьте PostMyPost.")
        row.update(state="sending", delivery_intent={"kind": kind, "sha256": hashlib.sha256(media).hexdigest()})
        save(redis, key, row)
        try:
            receipt = publish(row["project"], accounts, row["label"], row["text"], media,
                              "video/mp4" if kind == "video" else "image/jpeg", post_at,
                              instagram_feed=True)
        except HTTPException as error:
            if error.status_code == 429:
                row.update(state="ready", delivery_intent=None, detail="PostMyPost ограничил частоту. Повторим позже.")
                row["retry_at"] = (datetime.now(MOSCOW) + timedelta(minutes=2)).isoformat()
            elif error.status_code in {403, 422}:
                row.update(state="failed", delivery_intent=None, detail=str(error.detail))
            else:
                row["detail"] = "PostMyPost не подтвердил отправку. Проверьте очередь сервиса."
            save(redis, key, row)
            return
        row.setdefault("receipts", {})[kind] = receipt
        row.update(delivery_intent=None, detail=None,
                   state="submitted" if row["receipts"].keys() == row["groups"].keys() else "ready")
        save(redis, key, row)


def advance(redis, day, key, row, config, rule, namespace):
    if row["state"] in {"select", "research"}:
        row.update(state="select")
        candidate = next_candidate(redis, day, row, rule, datetime.fromisoformat(row["post_at"]), namespace)
        if candidate:
            identity, offer, category, at = candidate
            row.update(state="research", detail=f"Проверяем источник: {offer['title']}")
            save(redis, key, row)
            try:
                event = research_candidate(offer, category, at, row["single"])
            except HTTPException as error:
                row["detail"] = str(error.detail)
                if error.status_code == 503 and "не настроен" in str(error.detail):
                    row["state"] = "failed"
                    return
            else:
                row["events"].append(event)
                row["detail"] = None
            row["attempted"].append(identity)
            if len(row["events"]) < rule[2]:
                row["state"] = "select"
                return
        if not row["events"]:
            row.update(state="skipped", detail="В каталоге не нашлось подходящих событий с подтверждённой программой.")
            return
        row["events"].sort(key=lambda event: event["event_at"])
        row.update(state="cover", text=make_caption(day, row["slot"], row["label"], row["events"]), detail=None)
    elif row["state"] == "cover":
        image, video = cover_media(row["label"], row["events"], animated=row["animated"])
        redis.set(PREFIX + key + ":image", image, ex=TTL)
        if video:
            redis.set(PREFIX + key + ":video", video, ex=TTL)
        row.update(state="draft" if namespace else "review" if config.approval else "ready",
                   detail=None, cover_ready=True)
    elif row["state"] == "ready" and not namespace:
        send(redis, key, row, config, rule)


def tick(redis, now):
    config = config_for(redis)
    if not config.enabled or now.time() < time(0, 1):
        return
    process_queue(redis, now, now.date(), config)


def tick_preview(redis, now):
    job = read(redis, "preview-run", {})
    if not job.get("running"):
        return False
    day = date.fromisoformat(job["day"])
    config = WeekSettings.model_validate(job["settings"])
    namespace = f"preview:{job['id']}:"
    advanced, done = process_queue(redis, now, day, config, namespace)
    if done:
        job["running"] = False
        save(redis, "preview-run", job)
    return advanced


def process_queue(redis, now, day, config, namespace=""):
    pending = False
    for index, rule in enumerate(PLAN[day.weekday()]):
        key = namespace + slot_key(day, index)
        try:
            with redis.lock(PREFIX + key + ":lock", timeout=900, blocking_timeout=0):
                row = read(redis, key)
                if not row:
                    existing = {item: read(redis, namespace + slot_key(day, item), {}) for item in range(3) if item != index}
                    stopped = {"skipped", "failed", "expired"}
                    wanted = config.animation_slot
                    designated_failed = wanted is not None and wanted < index and existing[wanted].get("state") in stopped
                    reserved = any(item.get("animated") and (item.get("cover_ready") or item["state"] not in stopped)
                                   for item in existing.values())
                    animated = (wanted == index or designated_failed) and not reserved
                    row = {"slot": index, "label": rule[0], "state": "select",
                           "post_at": post_time(day, config.times[index]).isoformat(), "attempted": [], "events": [],
                           "animated": animated, "single": rule[2] == 1}
                if row["state"] in {"submitted", "sending", "skipped", "expired", "failed", "draft"}:
                    continue
                if not namespace and now >= expiry(row):
                    row.update(state="expired", detail="Время передачи в PostMyPost прошло.")
                    save(redis, key, row)
                    continue
                if row["state"] == "review":
                    continue
                if row.get("retry_at") and now < datetime.fromisoformat(row["retry_at"]):
                    pending = True
                    continue
                save(redis, key, row)
                try:
                    advance(redis, day, key, row, config, rule, namespace)
                    if not row.get("detail"):
                        row.pop("retry_at", None)
                except (httpx.HTTPError, HTTPException) as error:
                    row["detail"] = str(error.detail) if isinstance(error, HTTPException) else "Каталог временно недоступен."
                    if isinstance(error, HTTPException) and error.status_code in {403, 422}:
                        row["state"] = "failed"
                    else:
                        row["retry_at"] = (now + timedelta(minutes=2)).isoformat()
                except (OSError, subprocess.SubprocessError):
                    row.update(state="failed", detail="Не удалось собрать обложку в FFmpeg.")
                    logger.exception("Editorial cover failed for %s", key)
                save(redis, key, row)
                return True, False
        except LockError:
            pending = True
    return False, not pending


def preview_heartbeat():
    while True:
        try:
            with research_connection() as redis:
                redis.set(PREFIX + "preview-worker", "1", ex=35)
        except RedisError:
            logger.warning("Weekly editorial preview heartbeat unavailable")
        sleep(10)


def run(*, preview_only=False):
    Thread(target=preview_heartbeat, daemon=True).start()
    while True:
        advanced_preview = False
        try:
            with research_connection() as redis:
                if not preview_only:
                    redis.set(PREFIX + "worker", "1", ex=1000)
                with redis.lock(VIDEO_PREFIX + "runner", timeout=900, blocking_timeout=0):
                    now = datetime.now(MOSCOW)
                    if not preview_only:
                        tick(redis, now)
                    advanced_preview = tick_preview(redis, now)
        except LockError:
            pass
        except Exception:
            logger.exception("Weekly editorial worker failed")
        sleep(1 if advanced_preview else 3 if preview_only else 20)


if __name__ == "__main__":
    parser = argparse.ArgumentParser()
    parser.add_argument("--preview-only", action="store_true")
    run(preview_only=parser.parse_args().preview_only)
