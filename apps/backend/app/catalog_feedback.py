"""Visitor feedback and read-only collection monitoring."""
from datetime import datetime, timedelta, timezone
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query
from pydantic import Field, field_validator, model_validator
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select, true
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.db import engine
from app.editor import Principal, authenticate
from app.models import IngestionRun, Source, VisitorFeedback
from app.schemas import StrictModel

router = APIRouter()
FeedbackKind = Literal["free_place", "free_search"]
MonitorStatus = Literal["ok", "error", "blocked", "deferred", "stale", "disabled", "never"]


class FeedbackInput(StrictModel):
    id: UUID
    kind: FeedbackKind
    venue: str | None = Field(default=None, max_length=160)
    message: str = Field(default="", max_length=800)

    @field_validator("venue", "message", mode="before")
    @classmethod
    def strip_whitespace(cls, value):
        return value.strip() if isinstance(value, str) else value

    @model_validator(mode="after")
    def check_content(self):
        if self.kind == "free_place" and not self.venue:
            raise ValueError("Укажите площадку или организатора")
        if self.kind == "free_search" and (self.venue is not None or not self.message):
            raise ValueError("Напишите, чего не хватило в выдаче")
        return self


class FeedbackReceipt(StrictModel):
    accepted: Literal[True] = True


class FeedbackRead(StrictModel):
    id: UUID
    kind: FeedbackKind
    venue: str | None
    message: str
    created_at: datetime


class SourceMonitor(StrictModel):
    slug: str
    name: str
    status: MonitorStatus
    enabled: bool
    last_attempt: datetime | None
    last_success: datetime | None
    last_result: Literal["success", "unchanged", "error", "blocked", "deferred"] | None
    code: str | None


@router.post("/feedback", status_code=201, response_model=FeedbackReceipt)
def submit_feedback(feedback: FeedbackInput):
    try:
        bucket = int(datetime.now(timezone.utc).timestamp()) // 60
        key = f"visitor-feedback:{bucket}"
        with Redis.from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1) as client, client.pipeline() as pipe:
            count, _ = pipe.incr(key).expire(key, 120).execute()
    except RedisError as error:
        raise HTTPException(503, "Приём сообщений временно недоступен") from error
    if count > 60:
        raise HTTPException(429, "Слишком много сообщений. Попробуйте через минуту")
    with Session(engine) as db, db.begin():
        db.execute(insert(VisitorFeedback).values(**feedback.model_dump()).on_conflict_do_nothing(index_elements=["id"]))
    return FeedbackReceipt()


@router.get("/editor/feedback", response_model=list[FeedbackRead])
def list_feedback(offset: int = Query(0, ge=0), principal: Principal = Depends(authenticate)):
    with Session(engine) as db:
        records = db.scalars(select(VisitorFeedback).order_by(
            VisitorFeedback.created_at.desc(), VisitorFeedback.id.desc()).offset(offset).limit(50))
        return [FeedbackRead.model_validate(record, from_attributes=True) for record in records]


def collection_status(enabled: bool, result: str | None, finished: datetime | None, now: datetime) -> MonitorStatus:
    if not enabled:
        return "disabled"
    if result is None:
        return "never"
    if result in ("error", "blocked", "deferred"):
        return result
    return "stale" if finished and now - finished > timedelta(hours=36) else "ok"


@router.get("/editor/source-monitor", response_model=list[SourceMonitor])
def source_monitor(principal: Principal = Depends(authenticate)):
    latest = (select(IngestionRun.finished_at, IngestionRun.status, IngestionRun.code)
              .where(IngestionRun.source_id == Source.id).order_by(IngestionRun.finished_at.desc(), IngestionRun.id.desc())
              .limit(1).correlate(Source).lateral("latest"))
    success = (select(IngestionRun.finished_at)
               .where(IngestionRun.source_id == Source.id, IngestionRun.status.in_(("success", "unchanged")))
               .order_by(IngestionRun.finished_at.desc()).limit(1).correlate(Source).lateral("last_success"))
    query = select(Source.slug, Source.name, Source.enabled, latest.c.finished_at, latest.c.status, latest.c.code,
                   success.c.finished_at).select_from(Source).outerjoin(latest, true()).outerjoin(success, true())
    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        return [SourceMonitor(slug=slug, name=name, enabled=enabled, status=collection_status(enabled, result, attempt, now),
                              last_attempt=attempt, last_success=last_success, last_result=result, code=code)
                for slug, name, enabled, attempt, result, code, last_success in db.execute(query)]
