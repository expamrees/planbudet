from datetime import datetime, timedelta, timezone
from typing import Annotated, Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Response
from pydantic import Field, model_validator
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import delete, distinct, func, select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.catalog_filters import EventCategory
from app.db import engine
from app.editor import Principal, authenticate
from app.models import AnalyticsEvent, Candidate, OfferPublication, RawSnapshot, Source
from app.schemas import StrictModel

router = APIRouter(tags=["analytics"])
Kind = Literal["view", "outbound", "venue_outbound", "category", "day", "time", "admission",
               "favorite", "unfavorite", "save_filters", "reset_filters", "open_section", "search",
               "exclude_venue", "restore_venue"]
Area = Literal["home", "catalog", "favorites", "venues", "venue_page", "collection"]
Device = Literal["mobile", "desktop"]
Token = Annotated[str, Field(min_length=1, max_length=60, pattern=r"^[a-z0-9][a-z0-9_.-]*$")]
Details = {
    "category": {category.value for category in EventCategory},
    "day": {"all", "today", "tomorrow", "friday", "weekend", "date"},
    "time": {"all", "morning", "day", "evening"},
    "admission": {"all", "free", "paid"},
    "open_section": {"favorites", "venues", "all"},
}


class Action(StrictModel):
    id: UUID
    visit_id: UUID
    kind: Kind
    area: Area
    device: Device
    detail: Annotated[str, Field(max_length=40)] | None = None
    offer_id: UUID | None = None
    venue: Annotated[str, Field(min_length=1, max_length=180)] | None = None
    source: Token | None = None
    medium: Token | None = None
    campaign: Token | None = None
    page: Annotated[str, Field(max_length=120, pattern=r"^/(?:$|(?:afisha|ploshchadki)(?:/[a-z0-9-]+)?$)")] | None = None

    @model_validator(mode="after")
    def validate_action(self):
        if self.kind in Details and self.detail not in Details[self.kind] or self.kind not in Details and self.detail is not None:
            raise ValueError("Unexpected action detail")
        if bool(self.offer_id) != (self.kind in {"outbound", "favorite", "unfavorite"}):
            raise ValueError("Unexpected event identifier")
        if bool(self.venue) != (self.kind in {"venue_outbound", "exclude_venue", "restore_venue"}):
            raise ValueError("Unexpected venue")
        if self.kind != "view" and any((self.source, self.medium, self.campaign, self.page)):
            raise ValueError("Attribution is collected on page views")
        return self


def enforce_rate_limit(visit_id: UUID):
    minute = int(datetime.now(timezone.utc).timestamp()) // 60
    keys = (f"analytics:global:{minute}", f"analytics:visit:{visit_id}:{minute}")
    try:
        with Redis.from_url(settings.redis_url, socket_connect_timeout=1, socket_timeout=1) as redis, redis.pipeline() as pipe:
            for key in keys:
                pipe.incr(key).expire(key, 120)
            total, _, per_visit, _ = pipe.execute()
    except RedisError as error:
        raise HTTPException(503, "Analytics is temporarily unavailable") from error
    if total > 1200 or per_visit > 90:
        raise HTTPException(429, "Analytics rate limit")


@router.post("/analytics/actions", status_code=204, response_class=Response)
def record_action(action: Action):
    enforce_rate_limit(action.visit_id)
    values = action.model_dump()
    with Session(engine) as db, db.begin():
        if action.offer_id:
            row = db.execute(select(Source.name, Candidate.payload["title"].astext)
                .select_from(OfferPublication).join(Candidate, Candidate.id == OfferPublication.candidate_id)
                .join(RawSnapshot, RawSnapshot.id == Candidate.snapshot_id).join(Source, Source.id == RawSnapshot.source_id)
                .where(OfferPublication.id == action.offer_id)).first()
            if row is None:
                raise HTTPException(404, "Event not found")
            values["venue"], values["event_title"] = row
        elif action.venue:
            venue = db.scalar(select(Source.name).where(Source.name == action.venue, Source.scope != "excluded").limit(1))
            if venue is None:
                raise HTTPException(404, "Venue not found")
            values["venue"] = venue
        db.execute(insert(AnalyticsEvent).values(**values).on_conflict_do_nothing(index_elements=["id"]))
    return Response(status_code=204)


class Count(StrictModel):
    label: str
    count: int


class Activity(StrictModel):
    visit_id: UUID
    kind: Kind
    area: Area
    device: Device
    detail: str | None
    venue: str | None
    event_title: str | None
    page: str | None
    created_at: datetime


class SocialPostActivity(StrictModel):
    campaign: str
    visits: int
    clicks: int
    favorites: int
    searches: int
    filters: int


class AnalyticsReport(StrictModel):
    days: int
    visits: int
    views: int
    clicks: int
    clicking_visits: int
    venues: list[Count]
    events: list[Count]
    actions: list[Count]
    devices: list[Count]
    areas: list[Count]
    daily_clicks: list[Count]
    pages: list[Count]
    acquisition: list[Count]
    social_posts: list[SocialPostActivity]
    recent: list[Activity]


@router.get("/editor/analytics", response_model=AnalyticsReport)
def report(days: Annotated[int, Query(ge=1, le=30)] = 7, principal: Principal = Depends(authenticate)):
    event = AnalyticsEvent
    since = datetime.now(timezone.utc) - timedelta(days=days)
    click = event.kind.in_(["outbound", "venue_outbound"])
    with Session(engine) as db:
        def counts(label, *conditions, distinct_visits=False):
            count = func.count(distinct(event.visit_id)) if distinct_visits else func.count()
            rows = db.execute(select(label, count).where(event.created_at >= since, *conditions)
                              .group_by(label).order_by(count.desc(), label).limit(100))
            return [Count(label=name, count=total) for name, total in rows]

        visits, views, clicks, clicking_visits = db.execute(select(
            func.count(distinct(event.visit_id)), func.count().filter(event.kind == "view"),
            func.count().filter(click), func.count(distinct(event.visit_id)).filter(click),
        ).where(event.created_at >= since)).one()
        recent = db.scalars(select(event).where(event.created_at >= since)
                            .order_by(event.created_at.desc(), event.id.desc()).limit(100))
        entry = select(event.visit_id, event.source, event.medium, event.campaign).where(
            event.kind == "view", event.created_at >= since,
        ).distinct(event.visit_id).order_by(event.visit_id, event.created_at, event.id).subquery()
        channel = func.concat_ws(" / ", func.coalesce(entry.c.source, "direct"), entry.c.medium, entry.c.campaign)
        acquisition = db.execute(select(channel, func.count()).group_by(channel).order_by(func.count().desc()).limit(100))
        social_posts = db.execute(
            select(entry.c.campaign, func.count(distinct(event.visit_id)), func.count().filter(click),
                   func.count().filter(event.kind == "favorite"), func.count().filter(event.kind == "search"),
                   func.count().filter(event.kind.in_(["category", "day", "time", "admission", "save_filters"])))
            .select_from(entry.join(event, event.visit_id == entry.c.visit_id))
            .where(entry.c.source == "threads", entry.c.campaign.startswith("afisha_", autoescape=True),
                   event.created_at >= since)
            .group_by(entry.c.campaign).order_by(func.count(distinct(event.visit_id)).desc(), entry.c.campaign)
            .limit(100)
        )
        return AnalyticsReport(
            days=days, visits=visits, views=views, clicks=clicks, clicking_visits=clicking_visits,
            venues=counts(event.venue, click, event.venue.is_not(None)),
            events=counts(func.concat(event.event_title, " · ", event.venue), event.kind == "outbound"),
            actions=counts(func.concat_ws(":", event.kind, event.detail)),
            devices=counts(event.device, distinct_visits=True),
            areas=counts(event.area, click),
            daily_clicks=counts(func.to_char(func.timezone("Europe/Moscow", event.created_at), "YYYY-MM-DD"), click),
            pages=counts(event.page, event.kind == "view", event.page.is_not(None)),
            acquisition=[Count(label=name, count=total) for name, total in acquisition],
            social_posts=[SocialPostActivity(campaign=campaign, visits=visits, clicks=clicks, favorites=favorites,
                                             searches=searches, filters=filters)
                          for campaign, visits, clicks, favorites, searches, filters in social_posts],
            recent=[Activity.model_validate(row, from_attributes=True) for row in recent],
        )


def prune_analytics():
    with Session(engine) as db, db.begin():
        db.execute(delete(AnalyticsEvent).where(AnalyticsEvent.created_at < datetime.now(timezone.utc) - timedelta(days=30)))
