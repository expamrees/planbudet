"""Persist the daily editorial queue and submit only complete videos."""
import json
import re
import subprocess
import math
import wave
from array import array
from datetime import datetime, timedelta
from pathlib import Path
from tempfile import TemporaryDirectory
from time import sleep
from urllib.parse import urlencode
from zoneinfo import ZoneInfo

import httpx
from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import Field
from redis.exceptions import LockError
from typing import Literal

from app.content_media import MediaRequest, PreparedReel, content_media_status, create_content_media
from app.editor import authenticate
from app.event_research import ResearchRequest, read_research, research_connection, research_public_event
from app.postmypost import get_destinations, publish, publish_now
from app.reel_chain import fetch_clip, ffmpeg
from app.reel_titles import STYLE_KEY, VideoStyle, read_style, render_layers
from playwright.sync_api import Error as BrowserError
from app.schemas import StrictModel
from app.threads_copy import ThreadsEvent, story_fragments, threads_copy

MOSCOW = ZoneInfo("Europe/Moscow")
SITE = "https://spb.planbudet.ru"
PREFIX = "content:auto:"
router = APIRouter(prefix="/editor/content-auto", dependencies=[Depends(authenticate)])


@router.get("/video-style")
def video_style():
    with research_connection() as redis:
        return read_style(redis)


@router.post("/video-style")
def save_video_style(style: VideoStyle):
    with research_connection() as redis:
        redis.set(STYLE_KEY, style.model_dump_json())
    return style


class AutoSettings(StrictModel):
    enabled: bool = False
    approval: bool = False
    account_ids: list[int] = Field(default_factory=list, max_length=20)
    today: tuple[str, str] = ("10:30", "12:00")
    tomorrow: tuple[str, str, str] = ("16:30", "18:00", "21:00")
    preparation_hours: int = Field(default=4, ge=1, le=12)
    preparation_mode: Literal["advance", "immediate"] = "advance"
    model: Literal["gpt-5-6-sol", "gemini-3-6-flash-openai", "gemini-3-8-flash-openai"] = "gpt-5-6-sol"
    chained: bool = False


class EditDraft(StrictModel):
    text: str = Field(min_length=1, max_length=500)
    approve: bool = False
    day: str


class PublishNow(StrictModel):
    day: str
    receipt_id: int = Field(gt=0)


@router.post("/slots/{slot}/publish-now")
def expedite(slot: int, request: PublishNow):
    day = datetime.now(MOSCOW).date().isoformat()
    if request.day != day or not 0 <= slot < 5:
        raise HTTPException(409, "День очереди изменился. Обновите страницу.")
    try:
        with research_connection() as redis:
            key = f"{day}:{slot_keys(redis, day)[slot]}"
            with redis.lock(PREFIX + key + ":lock", timeout=120, blocking_timeout=0):
                row = load(redis, key) or {}
                receipt = row.get("receipt") or {}
                if row.get("state") != "submitted" or row.get("expedited") or receipt.get("id") != request.receipt_id:
                    raise HTTPException(409, "В этой карточке больше нет публикации, которую можно перенести.")
                row["receipt"] = publish_now(receipt)
                row["expedited"] = True
                save(redis, key, row, temporary=True)
                return row
    except LockError:
        raise HTTPException(409, "Карточка уже обновляется.") from None


def load(redis, key, default=None):
    raw = redis.get(PREFIX + key)
    return json.loads(raw) if raw else default


def save(redis, key, value, *, temporary=False):
    redis.set(PREFIX + key, json.dumps(value, ensure_ascii=False), ex=14 * 86400 if temporary else None)


TODAY_SLOTS = 2


def slot_keys(redis, day):
    legacy = load(redis, f"{day}:5") or {}
    original = load(redis, f"{day}:2") or {}
    committed = {"video", "video_submitting", "sending", "submitted"}
    preserve_legacy = original.get("state") not in committed and (
        legacy.get("task") or legacy.get("state") in committed
    )
    return (0, 1, 5 if preserve_legacy else 2, 3, 4)


def slot_rows(redis, day):
    return [load(redis, f"{day}:{slot}") for slot in slot_keys(redis, day)]


def settings_for(redis):
    saved = load(redis, "settings", {})
    saved.pop("today_lead_hours", None)
    previous_default = saved.get("today") == ["12:00", "16:00"] and saved.get("tomorrow") == ["11:00", "15:00", "19:00"]
    previous_quota = len(saved.get("today", [])) == 3 and len(saved.get("tomorrow", [])) == 2
    if previous_default or previous_quota:
        defaults = AutoSettings()
        saved.update(today=defaults.today, tomorrow=defaults.tomorrow)
    return AutoSettings.model_validate(saved)


@router.get("")
def overview():
    with research_connection() as redis:
        day = datetime.now(MOSCOW).date().isoformat()
        return {"day": day, "settings": settings_for(redis).model_dump(),
                "slots": slot_rows(redis, day), "preparing": bool(redis.exists(PREFIX + "manual")),
                "worker_online": bool(redis.exists(PREFIX + "worker")),
                "venue_issues": sorted((json.loads(raw) for raw in redis.hvals(PREFIX + "venue-issues")),
                                       key=lambda item: (not item["blocked"], item["venue"].casefold()))}


class RestoreVenue(StrictModel):
    key: str = Field(min_length=1, max_length=400)


@router.post("/restore-venue")
def restore_venue(request: RestoreVenue):
    with research_connection() as redis, redis.lock(PREFIX + "venue-issues-lock", timeout=10, blocking_timeout=2):
        redis.hdel(PREFIX + "venue-issues", request.key)
    return {"ok": True}


def venue_key(offer):
    return " ".join(offer["venue"].casefold().replace("ё", "е").split())


def record_venue_failure(redis, offer, detail):
    with redis.lock(PREFIX + "venue-issues-lock", timeout=10, blocking_timeout=2):
        key = venue_key(offer)
        raw = redis.hget(PREFIX + "venue-issues", key)
        record = json.loads(raw) if raw else {"key": key, "venue": offer["venue"], "events": {}}
        title = " ".join(offer["title"].casefold().replace("ё", "е").split())
        record["events"][title] = {"title": offer["title"], "reason": detail,
                                   "at": datetime.now(MOSCOW).isoformat(timespec="seconds")}
        record["blocked"] = len(record["events"]) >= 3
        redis.hset(PREFIX + "venue-issues", key, json.dumps(record, ensure_ascii=False))


def preparation_opens(config, post_at):
    if config.preparation_mode == "immediate":
        return post_at.replace(hour=0, minute=1, second=0, microsecond=0)
    return post_at - timedelta(hours=config.preparation_hours)


@router.post("/prepare")
def prepare_now(background: BackgroundTasks):
    with research_connection() as redis:
        if any(item and item["state"] in ("video", "video_submitting")
               for item in slot_rows(redis, datetime.now(MOSCOW).date())):
            raise HTTPException(409, "Сейчас готовится видео. После него обработчик возьмёт следующий пост.")
        if not redis.set(PREFIX + "manual", "1", nx=True, ex=3600):
            raise HTTPException(409, "Подготовка уже запущена.")
    background.add_task(prepare_batch)
    return {"preparing": True}


def prepare_batch():
    try:
        with research_connection() as redis:
            with redis.lock(PREFIX + "runner", timeout=3600, blocking_timeout=180) as runner:
                day = datetime.now(MOSCOW).date()
                exhausted = set()
                while True:
                    runner.reacquire()
                    redis.expire(PREFIX + "manual", 3600)
                    now = datetime.now(MOSCOW)
                    if now.date() != day or not tick(redis, now, manual=True, exhausted=exhausted):
                        break
    finally:
        with research_connection() as redis:
            redis.delete(PREFIX + "manual")


@router.post("")
def configure(config: AutoSettings):
    times = (*config.today, *config.tomorrow)
    if any(not re.fullmatch(r"(?:[01]\d|2[0-3]):[0-5]\d", item) for item in times):
        raise HTTPException(422, "Укажите время в формате ЧЧ:ММ.")
    if len(set(times)) != 5:
        raise HTTPException(422, "Укажите пять разных времён публикации.")
    if config.enabled:
        destinations = get_destinations()
        if not config.account_ids or not set(config.account_ids) <= {a["id"] for a in destinations["accounts"]}:
            raise HTTPException(422, "Выберите подключённые площадки PostMyPost.")
    with research_connection() as redis:
        save(redis, "settings", config.model_dump())
    return config


@router.post("/slots/{slot}")
def edit_slot(slot: int, edit: EditDraft):
    day = datetime.now(MOSCOW).date().isoformat()
    if edit.day != day or not 0 <= slot < 5:
        raise HTTPException(409, "День очереди изменился. Обновите страницу.")
    try:
        with research_connection() as redis:
            key = f"{day}:{slot_keys(redis, day)[slot]}"
            with redis.lock(PREFIX + key + ":lock", timeout=600, blocking_timeout=0):
                return save_editor_draft(redis, key, edit)
    except LockError:
        raise HTTPException(409, "Черновик обновляется. Повторите сохранение.") from None


def save_editor_draft(redis, key, edit):
    row = load(redis, key)
    if not row or row["state"] != "review":
        raise HTTPException(409, "Этот черновик уже вышел из этапа согласования.")
    if edit.approve and datetime.now(MOSCOW) >= datetime.fromisoformat(row["post_at"]) - timedelta(minutes=3):
        raise HTTPException(409, "Время публикации прошло. Черновик доступен для проверки и копирования.")
    row.update(text=edit.text.strip(), state="approved" if edit.approve else "review")
    if not row["text"]:
        raise HTTPException(422, "Текст пуст.")
    save(redis, key, row, temporary=True)
    return row


def catalog(day):
    response = httpx.get(f"{SITE}/api/events", params={"when": "date", "on": str(day)}, timeout=20)
    response.raise_for_status()
    return response.json()


def session_available(row):
    event_at = datetime.fromisoformat(row["event_at"])
    return any(offer["id"] == row["offer_id"] and offer["title"] == row["title"]
        and offer["venue"] == row["venue"] and not offer.get("adult_only") and any(
        session.get("starts_at") and datetime.fromisoformat(session["starts_at"]) == event_at
        for session in offer["proposal"]["sessions"])
        for offer in catalog(event_at.astimezone(MOSCOW).date()))


def candidates(day, earliest, used_ids, used_categories, rejected, blocked_venues=()):
    for offer in catalog(day):
        if offer["id"] in used_ids or offer["id"] in rejected or offer.get("adult_only") or (
            blocked_venues and venue_key(offer) in blocked_venues
        ):
            continue
        category = next(iter(offer.get("categories", [])), "")
        if not category or category in used_categories:
            continue
        starts = [datetime.fromisoformat(s["starts_at"]) for s in offer["proposal"]["sessions"] if s.get("starts_at")]
        eligible = [at for at in starts if at.astimezone(MOSCOW).date() == day and at > earliest]
        if eligible:
            yield offer, category, min(eligible)


class ResearchUnavailable(HTTPException):
    pass


def make_draft(offer, at, config, *, stage=lambda value: None):
    try:
        research = research_public_event(ResearchRequest(offer_id=offer["id"], starts_at=at))
    except HTTPException as error:
        if error.status_code == 503 and str(error.detail).startswith("Не удалось завершить исследование карточки"):
            raise ResearchUnavailable(error.status_code, error.detail) from error
        raise
    context, source = read_research(offer["id"], research["research_id"])
    fragments = story_fragments(context["excerpt"], offer["title"])
    if not fragments or sum(len(part) for part in fragments.values()) < 100:
        raise HTTPException(422, "В источнике мало подтверждённых деталей программы.")
    day = at.astimezone(MOSCOW)
    count_response = httpx.get(f"{SITE}/api/events", params={"when": "all", "view": "home"}, timeout=12)
    count_response.raise_for_status()
    count = count_response.json().get("count")
    introduction = f"В афише {count} событий." if type(count) is int and count >= 0 else "Найдите повод выйти из дома."
    query = urlencode({"utm_source": "crosspost", "utm_medium": "social", "utm_campaign": day.strftime("%d%m%y"),
                       "on": day.date(), "event": offer["id"], "at": at.isoformat()})
    schedule = day.strftime("%d.%m · %H:%M")
    suffix = f'«{offer["title"]}»\n{schedule} · {offer["venue"]}\n\n«План будет!» {introduction}\n{SITE}/afisha?{query}#{offer["id"]}'
    budget = 500 - len(suffix) - 2
    if budget < 80:
        raise HTTPException(422, "Данные события и ссылка занимают слишком много места.")
    stage("text")
    draft = threads_copy(ThreadsEvent(offer_id=offer["id"], research_id=research["research_id"],
                                     kie_model=config.model, body_limit=budget, require_review=True))
    if draft.review_mode != "reviewed" or not draft.body or len(draft.body) > budget:
        raise HTTPException(422, "Авторский текст не прошёл проверку по источнику.")
    return {"offer_id": offer["id"], "research_id": str(research["research_id"]),
            "title": offer["title"], "venue": offer["venue"], "schedule": schedule,
            "source": source, "excerpt": context["excerpt"], "event_at": at.isoformat(),
            "text": f"{draft.body}\n\n{suffix}"}


def finished_video(redis, row, status):
    with TemporaryDirectory() as directory:
        root = Path(directory)
        original, final, score = root / "original.mp4", root / "final.mp4", root / "score.wav"
        task = row["task"]
        if task.startswith("chain-"):
            original.write_bytes(redis.get(f"content:chain:{task}:mp4") or b"")
        else:
            fetch_clip(status["url"], original)
        layers = render_layers(root, row, read_style(redis))
        inputs = [arg for layer in layers for arg in ("-i", layer)]
        filters = ["[0:v]scale=720:1280:force_original_aspect_ratio=increase,crop=720:1280,setsar=1,fps=30[base]",
                   "[base][2:v]overlay[layer0]"]
        start = 0
        for index, seconds in enumerate(row["reel"]["seconds"]):
            end = start + seconds
            filters.append(f"[layer{index}][{index+3}:v]overlay=x=0:y='max(0,24*(1-(t-{start})/0.3))':"
                           f"enable='gte(t,{start})*lt(t,{end})'[layer{index+1}]")
            start = end
        write_score(score, row["reel"])
        ffmpeg("-threads", "1", "-i", original, "-i", score, *inputs, "-filter_complex_threads", "1",
               "-filter_complex", ";".join(filters), "-map", f"[layer{len(layers)-1}]", "-map", "1:a:0",
               "-c:v", "libx264", "-threads", "1", "-preset", "fast", "-pix_fmt", "yuv420p",
               "-c:a", "aac", "-shortest", "-movflags", "+faststart", final)
        if not 0 < final.stat().st_size <= 40 * 1024 * 1024:
            raise ValueError("Invalid video size")
        return final.read_bytes()


def write_score(path, reel):
    rate = 16000
    beat = 60 / reel["bpm"]
    duration = sum(reel["seconds"])
    notes = {"curious": (48, 51, 55, 58), "warm": (48, 52, 55, 59),
             "energetic": (45, 48, 52, 55)}[reel["music_mood"]]
    samples = array("h")
    for frame in range(duration * rate):
        instant = frame / rate
        step = int(instant / beat)
        elapsed = instant - step * beat
        note = notes[step % len(notes)]
        envelope = min(elapsed / 0.035, 1) * (1 - elapsed / beat) ** 2
        pitch = 440 * 2 ** ((note - 69) / 12)
        samples.append(int(4200 * envelope * (
            0.7 * math.sin(math.tau * pitch * elapsed) + 0.3 * math.sin(math.tau * pitch * elapsed * 2))))
    with wave.open(str(path), "wb") as audio:
        audio.setparams((1, 2, rate, 0, "NONE", "not compressed"))
        audio.writeframes(samples.tobytes())


def work_order(rows, clocks, *, manual=False):
    def priority(index):
        row = rows[index] or {}
        state = row.get("state")
        phase = 0 if state == "video" else 1 if state in ("approved", "review") else 2
        return phase, (row.get("post_at") or "")[11:16] or clocks[index]

    rendering = [index for index, row in enumerate(rows) if row and row["state"] == "video"]
    if rendering:
        return [] if manual else sorted(rendering, key=priority)
    return sorted(range(len(clocks)), key=priority)


def tick(redis, now, *, manual=False, exhausted=None):
    config = settings_for(redis)
    if not config.enabled and not manual:
        return
    day = now.date()
    rows = slot_rows(redis, day)
    keys = slot_keys(redis, day)
    legacy = load(redis, f"{day}:{2 if keys[2] == 5 else 5}")
    active = {"approved", "video", "review", "video_submitting", "sending", "submitted", "failed", "expired"}
    clocks = (*config.today, *config.tomorrow)
    for index in work_order(rows, clocks, manual=manual):
        if exhausted is not None and index in exhausted:
            continue
        clock = clocks[index]
        key = f"{day}:{keys[index]}"
        with redis.lock(PREFIX + key + ":lock", timeout=600, blocking_timeout=0):
            row = load(redis, key, {"state": "select", "rejected": {}, "slot": index})
            if manual and row["state"] not in ("select", "expired"):
                continue
            post_at = datetime.fromisoformat(row["post_at"]) if row.get("post_at") else datetime.fromisoformat(f"{day}T{clock}:00+03:00")
            if row["state"] in ("submitted", "failed", "sending") or (row["state"] == "expired" and not manual):
                continue
            if not manual and now >= post_at - timedelta(minutes=3):
                save(redis, key, {**row, "state": "expired"}, temporary=True)
                continue
            if not manual and (
                row["state"] == "video_submitting"
                or (row["state"] == "review" and config.approval)
                or (row["state"] == "select" and now < preparation_opens(config, post_at))
            ):
                continue
            def update(**changes):
                row.update(changes)
                save(redis, key, row, temporary=True)
            try:
                if row["state"] == "review":
                    update(state="approved", phase="text")
                elif row["state"] == "select" or manual:
                    used = [item for item in rows if item and item["state"] in active]
                    yesterday = day - timedelta(days=1)
                    previous = [*slot_rows(redis, yesterday), load(redis, f"{yesterday}:2"), load(redis, f"{yesterday}:5")]
                    if legacy and legacy["state"] in active:
                        used.append(legacy)
                    screened = {item["offer_id"] for item in previous if item and "offer_id" in item and item["state"] == "submitted"}
                    screened.update(item["offer_id"] for item in used if "offer_id" in item)
                    earliest = max(now, post_at)
                    target = day + timedelta(days=index >= TODAY_SLOTS)
                    rejected = {offer_id for item in [*rows, legacy] if item for offer_id in item.get("rejected", {})}
                    blocked = {item["key"] for raw in redis.hvals(PREFIX + "venue-issues")
                               if (item := json.loads(raw))["blocked"]}
                    offered = next(candidates(target, earliest, screened, {item.get("category") for item in used},
                                              rejected, blocked), None)
                    if offered is None:
                        update(phase="search", error="Доступные кандидаты проверены. Подходящего события пока нет.")
                        if exhausted is not None:
                            exhausted.add(index)
                            continue
                        return
                    offer, category, at = offered
                    update(phase="research", candidate=offer["title"], error=None)
                    try:
                        draft = make_draft(offer, at, config, stage=lambda phase: update(phase=phase))
                    except (HTTPException, httpx.HTTPError) as error:
                        source_failed = isinstance(error, HTTPException) and str(error.detail).startswith(
                            "Не удалось загрузить карточку события")
                        if not (source_failed or isinstance(error, ResearchUnavailable)
                                or isinstance(error, HTTPException) and error.status_code in (409, 422)):
                            raise
                        row["rejected"][offer["id"]] = str(getattr(error, "detail", "Источник временно недоступен."))[:240]
                        update(phase="search", candidate=None, error=row["rejected"][offer["id"]])
                        if source_failed and "(source_busy)" not in str(error.detail):
                            record_venue_failure(redis, offer, row["rejected"][offer["id"]])
                        return manual
                    row.pop("error", None)
                    update(**draft, category=category, candidate=None, phase="text", post_at=post_at.isoformat(),
                           state="review" if config.approval or not config.enabled else "approved")
                elif row["state"] == "approved":
                    if not settings_for(redis).enabled:
                        return
                    get_destinations_result = get_destinations()
                    if not set(config.account_ids).intersection(a["id"] for a in get_destinations_result["accounts"]):
                        update(error="Нет доступных выбранных площадок PostMyPost. Проверьте подключения.")
                        return
                    if not session_available(row):
                        update(state="failed", error="Сеанс исчез из афиши или изменилось время.")
                        return
                    update(state="video_submitting", phase="script", error=None)
                    request = MediaRequest(offer_id=row["offer_id"], research_id=row["research_id"],
                        model="kling-3.0/video", scripted=True, chained=config.chained, category=row["category"],
                        post_text=row["text"], schedule_label=row["schedule"], venue_label=row["venue"])
                    script = create_content_media(request.model_copy(update={"prompts_only": True}))
                    prepared = PreparedReel.model_validate(script["reel"])
                    if not settings_for(redis).enabled or datetime.now(MOSCOW) >= post_at - timedelta(minutes=3):
                        update(state="approved")
                        return
                    update(phase="video")
                    video = create_content_media(request.model_copy(update={"prepared_reel": prepared}))
                    update(state="video", task=video["task_id"], reel=video["reel"])
                elif row["state"] == "video":
                    status = content_media_status(row["task"])
                    if status["state"] in ("fail", "stopped"):
                        update(state="failed", error=status.get("error", "Видео не готово."))
                    elif status["state"] == "success":
                        update(phase="check")
                        if not session_available(row):
                            update(state="failed", error="Сеанс исчез из афиши или изменилось время.")
                            return
                        current = settings_for(redis)
                        if not current.enabled or datetime.now(MOSCOW) >= post_at - timedelta(minutes=3):
                            return
                        destinations = get_destinations()
                        project = destinations["project"]
                        account_ids = sorted(set(current.account_ids).intersection(a["id"] for a in destinations["accounts"]))
                        if not project or not account_ids:
                            update(error="Нет доступных выбранных площадок PostMyPost. Проверьте подключения.")
                            return
                        video = finished_video(redis, row, status)
                        current = settings_for(redis)
                        account_ids = sorted(set(current.account_ids).intersection(account_ids))
                        if not current.enabled or not account_ids or datetime.now(MOSCOW) >= post_at - timedelta(minutes=3):
                            return
                        update(state="sending", phase="send", error="Проверьте очередь PostMyPost, если отправка прервалась.")
                        receipt = publish(project["id"], account_ids, row["title"][:100],
                                          row["text"], video, "video/mp4", post_at, keep_payload=True)
                        update(state="submitted", receipt=receipt, error=None)
                return manual
            except (HTTPException, httpx.HTTPError, ValueError, KeyError, OSError, subprocess.SubprocessError, BrowserError) as error:
                if row["state"] != "sending":
                    update(state="failed" if row["state"] != "select" else "select",
                           error=str(getattr(error, "detail", type(error).__name__))[:300])
                if exhausted is not None:
                    exhausted.add(index)
                    continue
                return


def run():
    from redis.exceptions import RedisError
    while True:
        try:
            with research_connection() as redis:
                redis.set(PREFIX + "worker", "1", ex=660)
                with redis.lock(PREFIX + "runner", timeout=600, blocking_timeout=0):
                    tick(redis, datetime.now(MOSCOW))
        except (RedisError, httpx.HTTPError) as error:
            print(f"Content automation: {type(error).__name__}", flush=True)
        sleep(25)


if __name__ == "__main__":
    run()
