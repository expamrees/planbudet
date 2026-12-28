"""Publish finished editor content through the PostMyPost REST API."""
from datetime import datetime, timezone
import hashlib
import json
import re
import time
import unicodedata
from urllib.parse import urlsplit

import httpx
from fastapi import APIRouter, Depends, HTTPException, Request
from redis import Redis
from redis.exceptions import RedisError
from starlette.concurrency import run_in_threadpool
from starlette.datastructures import UploadFile

from app.config import settings
from app.editor import authenticate

router = APIRouter(prefix="/editor/postmypost", dependencies=[Depends(authenticate)])
BASE_URL = "https://api.postmypost.io/v4.1/"
MAX_MEDIA = 40 * 1024 * 1024
CHANNELS = {"threads": "Threads", "instagram": "Instagram Reels", "youtube": "YouTube Shorts", "vkontakte": "ВКонтакте",
            "odnoklassniki": "Одноклассники"}
RECEIPT_TTL = 7 * 24 * 3600


def api(client, method, path, **kwargs):
    try:
        response = client.request(method, BASE_URL + path, **kwargs)
    except httpx.HTTPError:
        raise HTTPException(502, "PostMyPost не ответил на запрос.") from None
    if response.status_code in (401, 403):
        stage = {
            "upload/init": "подготовка загрузки файла",
            "upload/complete": "подтверждение загрузки файла",
            "upload/status": "проверка загруженного файла",
            "publications": "создание публикации" if method == "POST" else "чтение публикаций",
        }.get(path, "чтение проекта и аккаунтов")
        try:
            payload = response.json()
            message = payload.get("message", "") if isinstance(payload, dict) else ""
        except ValueError:
            message = ""
        if isinstance(message, str):
            token = settings.postmypost_api_token
            secret = token.get_secret_value().strip() if token else ""
            if secret:
                message = message.replace(secret, "[скрыто]")
            message = " ".join(message.split())[:240]
        else:
            message = ""
        hint = f" Ответ PostMyPost: {message}" if message else ""
        raise HTTPException(403, f"PostMyPost отклонил доступ на этапе «{stage}» "
                                 f"(HTTP {response.status_code}). Проверьте права токена на это действие.{hint}")
    if response.status_code == 429:
        raise HTTPException(429, "PostMyPost просит подождать перед следующим запросом.")
    if 400 <= response.status_code < 500:
        raise HTTPException(422, f"PostMyPost отклонил запрос ({response.status_code}). Проверьте аккаунт и формат публикации.")
    if not response.is_success:
        raise HTTPException(502, "PostMyPost временно недоступен.")
    try:
        return response.json()
    except ValueError:
        raise HTTPException(502, "PostMyPost вернул ответ в неизвестном формате.") from None


def api_client():
    token = settings.postmypost_api_token
    if not token or not token.get_secret_value().strip():
        raise HTTPException(503, "Токен PostMyPost ещё не настроен.")
    return httpx.Client(timeout=14, trust_env=False, headers={
        "Authorization": "Bearer " + token.get_secret_value().strip(), "Accept": "application/json",
    })


def rows(client, path, **params):
    output = []
    for page in range(1, 6):
        data = api(client, "GET", path, params={**params, "page": page})
        if isinstance(data, list):
            return data
        if not isinstance(data, dict) or not isinstance(data.get("data"), list):
            raise HTTPException(502, "PostMyPost вернул неожиданный список.")
        output.extend(data["data"])
        pages = data.get("pages")
        if isinstance(pages, dict):
            pages = pages.get("page_count", pages.get("total_pages"))
        if not isinstance(pages, int) or page >= pages:
            break
    return output


def project_name(value):
    value = unicodedata.normalize("NFKC", value or "").casefold()
    return " ".join(re.findall(r"[а-яёa-z0-9]+", value))


def destinations(client):
    projects = rows(client, "projects")
    configured = settings.postmypost_project_id
    matches = [p for p in projects if (p.get("id") == configured if configured is not None
                                        else project_name(p.get("name")) == "план будет")]
    if len(matches) != 1:
        return {"project": None, "accounts": [], "reason": "Токену недоступен проект «План будет!»."}
    project = matches[0]
    # The API uses the spelling chanel_id in account records.
    platforms = {1: ("instagram", "Instagram Reels"), 17: ("threads", "Threads")}
    for channel in rows(client, "channels"):
        code = channel.get("code")
        if not isinstance(code, str) or not code:
            continue
        code = "odnoklassniki" if code in {"ok", "okru", "ok_ru"} else code
        label = CHANNELS.get(code) or channel.get("name") or channel.get("title") or code
        platforms[channel["id"]] = (code, label)
    accounts = []
    for account in rows(client, "accounts", project_id=project["id"]):
        channel = platforms.get(account.get("chanel_id", account.get("channel_id")))
        if channel and account.get("connection_status") == 1:
            platform, label = channel
            accounts.append({"id": account["id"], "name": account.get("name") or account.get("login") or label,
                             "platform": platform, "label": label})
    return {"project": {"id": project["id"], "name": project["name"]}, "accounts": accounts,
            "reason": None if accounts else "В проекте PostMyPost нет подключённых площадок."}


@router.get("/destinations")
def get_destinations():
    with api_client() as client:
        return destinations(client)


def upload_media(client, project_id, media, media_type):
    name = {"image/png": "plan-budet.png", "image/jpeg": "plan-budet.jpg", "video/mp4": "plan-budet.mp4"}[media_type]
    init = api(client, "POST", "upload/init", json={"project_id": project_id, "name": name, "size": len(media)})
    target = urlsplit(init.get("action", ""))
    host = target.hostname or ""
    if (target.scheme != "https" or target.username or target.password or target.port not in (None, 443)
            or not (host.endswith(".amazonaws.com") or host == "storage.yandexcloud.net"
                    or host.endswith(".storage.yandexcloud.net"))):
        raise HTTPException(502, "PostMyPost вернул неизвестный адрес загрузки.")
    fields = {field["key"]: field["value"] for field in init["fields"]}
    try:
        with httpx.Client(timeout=45, follow_redirects=False, trust_env=False) as storage:
            response = storage.post(target.geturl(), data=fields, files={"file": (name, media, media_type)})
    except httpx.HTTPError:
        raise HTTPException(502, "Не удалось загрузить файл в PostMyPost.") from None
    if response.status_code not in (200, 201, 204, 302, 303):
        raise HTTPException(502, "Хранилище PostMyPost отклонило файл.")
    upload_id = init["id"]
    api(client, "POST", "upload/complete", params={"id": upload_id})
    for attempt in range(9):
        status = api(client, "GET", "upload/status", params={"id": upload_id})
        if status.get("status") == 1 and isinstance(status.get("file_id"), int):
            return status["file_id"]
        if status.get("status") == 2:
            raise HTTPException(422, "PostMyPost не смог обработать медиафайл.")
        if attempt < 8:
            time.sleep(3)
    raise HTTPException(503, "PostMyPost ещё обрабатывает файл. Публикация пока не создана.")


def publication_details(platform, account_id, title, content, media_type, *, instagram_feed=False):
    if not content and not media_type:
        raise HTTPException(422, "Добавьте текст или готовый файл.")
    if platform == "threads" and len(content) > 500:
        raise HTTPException(422, "Для Threads текст должен быть не длиннее 500 знаков.")
    photo_post = instagram_feed and platform == "instagram" and media_type in {"image/png", "image/jpeg"}
    if platform in {"instagram", "youtube"} and media_type != "video/mp4" and not photo_post:
        raise HTTPException(422, "Для Reels и Shorts нужен готовый ролик MP4.")
    if platform == "youtube" and not title:
        raise HTTPException(422, "Для Shorts нужно название.")
    detail = {"account_id": account_id, "publication_type": 4 if platform in {"instagram", "youtube"} and not photo_post else 1, "content": content}
    if platform == "youtube":
        detail.update(title=title, youtube_privacy_status=1)
    return detail


def publish_now(receipt):
    path = f"publications/{receipt['id']}"
    with api_client() as client:
        current = api(client, "GET", path)
        if not isinstance(current, dict) or current.get("publication_status") != 5:
            raise HTTPException(409, "Публикация уже вышла или больше не ждёт выхода в PostMyPost.")
        try:
            scheduled = datetime.fromisoformat(current["post_at"])
            if scheduled <= datetime.now(timezone.utc):
                raise HTTPException(409, "PostMyPost уже обрабатывает этот пост.")
            original = receipt.get("update_payload")
            if original and scheduled == datetime.fromisoformat(original["post_at"]):
                payload = original.copy()
            else:
                fields = ("post_at", "account_ids", "publication_status", "details", "delete_at", "rubric_id")
                payload = {field: current[field] for field in fields if field in current}
            if not payload.get("account_ids") or not payload.get("details") or any(
                not isinstance(detail, dict) or not detail.get("file_ids") for detail in payload["details"]
            ):
                raise HTTPException(409, "PostMyPost не вернул данные вложения. Перенесите публикацию в PostMyPost.")
        except (KeyError, TypeError, ValueError):
            raise HTTPException(502, "PostMyPost не вернул расписание публикации.") from None
        payload.pop("project_id", None)
        now = datetime.now(timezone.utc).isoformat(timespec="seconds")
        payload["post_at"] = now
        result = api(client, "PUT", path, json=payload)
        if not isinstance(result, dict) or result.get("id") != receipt["id"]:
            raise HTTPException(502, "Проверьте новое время этой публикации в PostMyPost.")
        return {**receipt, "status": result.get("publication_status"), "scheduled_at": now}


def publish(project_id, account_ids, title, content, media, media_type, post_at=None, *, keep_payload=False, instagram_feed=False):
    if isinstance(account_ids, int):
        account_ids = [account_ids]
    account_ids = sorted(set(account_ids))
    with api_client() as client:
        allowed = destinations(client)
        if not allowed["project"] or allowed["project"]["id"] != project_id:
            raise HTTPException(403, "Выбранный проект афиши недоступен.")
        available = {account["id"]: account for account in allowed["accounts"]}
        if not account_ids or any(account_id not in available for account_id in account_ids):
            raise HTTPException(403, "Один из выбранных аккаунтов недоступен в проекте афиши.")
        accounts = [available[account_id] for account_id in account_ids]
        details = [publication_details(account["platform"], account["id"], title, content, media_type,
                                       instagram_feed=instagram_feed)
                   for account in accounts]
        if post_at is None and len(account_ids) == 1:
            identity_parts = [project_id, account_ids[0], title, content, media_type]
        else:
            identity_parts = [project_id, account_ids, title, content, media_type, post_at.isoformat() if post_at else None]
        identity = json.dumps(identity_parts, ensure_ascii=False).encode()
        digest = hashlib.sha256(identity + b"\x00" + media).hexdigest()
        key = "editor:postmypost:" + digest
        attempted = False
        try:
            with Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2) as redis:
                if not redis.set(key, "pending", nx=True, ex=RECEIPT_TTL):
                    receipt = redis.get(key)
                    if receipt and receipt != b"pending":
                        return json.loads(receipt)
                    raise HTTPException(409, "Запрос уже отправляется или его статус неизвестен. Проверьте очередь PostMyPost.")
                try:
                    if media:
                        file_id = upload_media(client, project_id, media, media_type)
                        for detail in details:
                            detail["file_ids"] = [file_id]
                    now = datetime.now(timezone.utc)
                    if post_at and post_at <= now:
                        raise HTTPException(422, "Время публикации уже прошло. Выберите новое время.")
                    attempted = True
                    payload = {
                        "project_id": project_id, "account_ids": account_ids,
                        "post_at": (post_at or now).isoformat(timespec="seconds"),
                        "publication_status": 5, "details": details,
                    }
                    result = api(client, "POST", "publications", json=payload)
                    if not isinstance(result, dict) or not isinstance(result.get("id"), int):
                        raise HTTPException(502, "PostMyPost не подтвердил статус. Проверьте очередь сервиса.")
                    receipt = {"id": result["id"], "status": result.get("publication_status"),
                               "account": ", ".join(account["name"] for account in accounts),
                               "scheduled_at": post_at.isoformat() if post_at else None}
                    if keep_payload:
                        receipt["update_payload"] = payload
                    redis.set(key, json.dumps(receipt, ensure_ascii=False), ex=RECEIPT_TTL)
                    return receipt
                except HTTPException as error:
                    if not attempted or error.status_code in (403, 422, 429):
                        redis.delete(key)
                    raise
                except (TypeError, ValueError, KeyError, AttributeError):
                    if not attempted:
                        redis.delete(key)
                    raise HTTPException(502, "PostMyPost вернул неожиданный ответ. Проверьте очередь сервиса.") from None
        except RedisError:
            raise HTTPException(503, "Не удалось сохранить состояние отправки. Проверьте очередь PostMyPost.") from None


@router.post("/publish")
async def publish_editor_content(request: Request):
    length = request.headers.get("content-length", "")
    if length.isdigit() and int(length) > MAX_MEDIA + 65536:
        raise HTTPException(413, "Файл превышает 40 МБ.")
    async with request.form(max_files=1, max_fields=32, max_part_size=16384) as form:
        try:
            project_id = int(form["project_id"])
            selected = form.getlist("account_ids") or form.getlist("account_id")
            account_ids = sorted({int(value) for value in selected})
            title = str(form.get("title", "")).strip()
            content = str(form.get("content", "")).strip()
        except (ValueError, TypeError, KeyError):
            raise HTTPException(422, "Выберите проект и аккаунт.") from None
        if len(title) > 100 or len(content) > 2000 or project_id <= 0 or not account_ids or account_ids[0] <= 0:
            raise HTTPException(422, "Проверьте название, текст и аккаунт.")
        post_at = None
        if value := form.get("post_at"):
            try:
                post_at = datetime.fromisoformat(str(value))
                if post_at.utcoffset() is None or post_at <= datetime.now(timezone.utc):
                    raise ValueError
                post_at = post_at.astimezone(timezone.utc)
            except ValueError:
                raise HTTPException(422, "Выберите будущие дату и время публикации.") from None
        file = form.get("media")
        media, media_type = b"", None
        if isinstance(file, UploadFile):
            media = await file.read(MAX_MEDIA + 1)
            if len(media) > MAX_MEDIA:
                raise HTTPException(413, "Файл превышает 40 МБ.")
            if media.startswith(b"\x89PNG\r\n\x1a\n"):
                media_type = "image/png"
            elif media.startswith(b"\xff\xd8\xff"):
                media_type = "image/jpeg"
            elif media[4:8] == b"ftyp":
                media_type = "video/mp4"
            else:
                raise HTTPException(422, "Поддерживаются PNG, JPEG и MP4.")
        return await run_in_threadpool(publish, project_id, account_ids, title, content, media, media_type, post_at)
