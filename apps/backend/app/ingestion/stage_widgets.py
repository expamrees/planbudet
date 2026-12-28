"""Read the public ticket widget linked by the club, preserving both documents."""
import hashlib
import json
import re
from datetime import datetime, timedelta, timezone
from decimal import Decimal
from urllib.parse import parse_qs, urlsplit
from uuid import UUID
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from pydantic import BaseModel
from app.ingestion.adapters import Observation
from app.ingestion.policy import review_is_current
from app.normalization.contracts import Fact, Issue, PartialSession, Proposal
from app.normalization.offer_policy import assess_offer
from app.normalization.parsing import MONTH_PATTERN, MONTHS, clean
from app.schemas import Price

ENDPOINT = "https://ticketscloud.com/v1/services/widget"
VERSION = "stage-public-widget-v2-rooms"


class WidgetCard(BaseModel):
    event_id: str
    token: str
    href: str
    html: str


def widget_cards(html):
    cards = {}
    soup = BeautifulSoup(html, "html.parser")
    for card in soup.select(".t829__grid-item"):
        for link in card.select('a[href^="#ticketscloud:event="]'):
            href = link["href"]
            query = parse_qs(href.removeprefix("#ticketscloud:"))
            event_id = query.get("event", [""])[0]
            token = query.get("token", [""])[0]
            if re.fullmatch(r"[0-9a-f]{24}", event_id) and 1 < len(token) < 2000:
                cards.setdefault(event_id, WidgetCard(event_id=event_id, token=token, href=href, html=str(card)))
    return cards


def bundle_observation(body):
    bundle = json.loads(body)
    card = widget_cards(bundle["card_html"])[bundle["event_id"]]
    payload = json.loads(bundle["response_body"])
    event, venue = payload["event"], payload["venue"]
    if (event["id"] != card.event_id or not re.fullmatch(r"[0-9a-f]{24}", venue["id"])
            or not re.match(r"^Stage StandUp Club(?:\s*\||$)", venue.get("name", ""))):
        raise ValueError("widget_event_or_venue_mismatch")
    if payload["tz"] != "Europe/Moscow" or venue["city"]["name"]["en"] != "Saint Petersburg":
        raise ValueError("widget_location_mismatch")
    title = clean(event["title"]["text"])
    start = datetime.fromisoformat(event["lifetime"]["start"])
    if start.tzinfo is None:
        start = start.replace(tzinfo=timezone.utc)
    local = start.astimezone(ZoneInfo("Europe/Moscow"))
    # The widget timestamps use UTC. Cross-check against its human-readable title.
    clocks = re.findall(r"\b(\d{1,2}:\d{2})\b", title)
    if not clocks or clocks[-1] != local.strftime("%H:%M"):
        raise ValueError("widget_clock_not_confirmed")
    printed_day = re.search(rf"\b(\d{{1,2}}) ({MONTH_PATTERN})\b", title, re.I)
    if printed_day and (int(printed_day[1]), MONTHS[printed_day[2].lower()]) != (local.day, local.month):
        raise ValueError("widget_date_mismatch")
    cover = event.get("media", {}).get("cover")
    locators = {"category_hint": "humor", "title": "$.response_body.event.title.text",
                "schedule": "$.response_body.event.lifetime.start"}
    if cover and urlsplit(cover).scheme == "https" and urlsplit(cover).netloc == "ticketscloud.com":
        locators.update(image_url=cover, image="$.response_body.event.media.cover")
    return Observation(source_key="stage-widget:" + card.event_id, title_text=title,
                       schedule_text=local.isoformat(),
                       detail_url="https://stagestandup.ru/" + card.href, locators=locators), payload, local


def normalize_widget(item, snapshot, as_of, observed_at):
    proposal = Proposal(title=item.title_text, source_url="https://stagestandup.ru/",
                        sessions=[PartialSession(source_session_key=item.source_key, original_schedule=item.schedule_text)])
    try:
        checked, payload, start = bundle_observation(snapshot.body)
        if checked.model_dump() != Observation.model_validate({
            key: getattr(item, key) for key in Observation.model_fields
        }).model_dump():
            raise ValueError("widget_observation_mismatch")
    except (ValueError, KeyError, TypeError):
        return proposal, [Issue(code="core_evidence_mismatch", field_path="source")], []
    session = proposal.sessions[0]
    session.starts_on, session.starts_at = start.date(), start
    session.city = "Санкт-Петербург"
    session.address = payload["venue"].get("address") or None
    prices = [Decimal(price["nominal"]) for group in payload.get("sets", {}).values()
              for price in group.get("prices", []) if re.fullmatch(r"\d+(?:\.\d+)?", str(price.get("nominal", "")))]
    if prices:
        session.price = Price(kind="free" if max(prices) == 0 else "paid",
                              minimum=min(prices), maximum=max(prices), currency="RUB")
    issues = []
    if start < as_of:
        issues.append(Issue(code="session_started_or_ended", field_path="sessions.0.starts_at"))
    if observed_at > as_of + timedelta(minutes=5) or as_of - observed_at > timedelta(hours=48):
        issues.append(Issue(code="stale_or_future_snapshot", field_path="source"))
    offer = assess_offer(clean(payload["event"]["title"].get("desc", "")) + " " + item.title_text)
    if offer.outcome != "eligible":
        issues.append(Issue(code=offer.code, field_path="offer_policy"))
    facts = [Fact(field_path="title", locator=checked.locators["title"], excerpt=checked.title_text),
             Fact(field_path="sessions.0.starts_at", locator=checked.locators["schedule"], excerpt=checked.schedule_text),
             Fact(field_path="sessions.0.starts_on", locator=checked.locators["schedule"], excerpt=start.date().isoformat())]
    proposal.missing_reasons.update((issue.field_path, issue.code) for issue in issues)
    return proposal, issues, facts


def collect_widget(listing_id, event_id, task_id=None):
    """One short task per public card keeps the shared daily worker responsive."""
    import httpx
    from redis import Redis
    from redis.exceptions import RedisError
    from sqlalchemy import func, select
    from sqlalchemy.dialects.postgresql import insert
    from sqlalchemy.orm import Session
    from app.config import settings
    from app.db import engine
    from app.models import IngestedItem, IngestionRun, PipelineJob, RawSnapshot, Source, SourcePolicyReview
    from app.ingestion.collector import SafeFetcher, StopCollection
    from app.ingestion.robots import USER_AGENT, evaluate_robots

    now = datetime.now(timezone.utc)
    with Session(engine) as db:
        listing = db.get(RawSnapshot, UUID(listing_id))
        if listing is None:
            return {"code": "listing_missing"}
        source = db.get(Source, listing.source_id)
        policy = db.scalar(select(SourcePolicyReview).where(SourcePolicyReview.source_id == source.id)
                           .order_by(SourcePolicyReview.created_at.desc()).limit(1))
        if (source.slug != "stage-standup" or not source.enabled or source.access_status != "reviewed"
                or source.robots_status != "allowed" or source.terms_status != "allowed"
                or not review_is_current(policy, now) or ENDPOINT not in policy.allowed_urls):
            return {"code": "widget_policy_unverified"}
        observed = db.scalar(select(func.max(IngestionRun.finished_at)).where(
            IngestionRun.snapshot_id == listing.id, IngestionRun.status.in_(["success", "unchanged"])))
        if now - (observed or listing.fetched_at) > timedelta(hours=24):
            return {"code": "listing_stale"}
        card = widget_cards(listing.body).get(event_id)
        if card is None:
            return {"code": "widget_not_linked"}
    snapshot_id = None
    item = None
    status, code = "error", "network_error"
    retry_after = None
    try:
        with Redis.from_url(settings.redis_url, socket_timeout=3) as redis:
            with httpx.Client(timeout=15, trust_env=False, follow_redirects=False,
                              headers={"User-Agent": USER_AGENT}) as client:
                fetcher = SafeFetcher(client, redis, "https://ticketscloud.com", max_wait=0)
                cached = redis.get("culture:stage:robots")
                if cached is None:
                    robots, _, metadata = fetcher.get("https://ticketscloud.com/robots.txt",
                        limit=131072, html=False, allow_missing_robots=True)
                    robots = "" if metadata.get("robots_absent") else robots
                    redis.set("culture:stage:robots", robots, ex=3600)
                else:
                    robots = cached.decode("utf-8")
                decision = evaluate_robots(robots, ENDPOINT)
                if not decision.allowed:
                    raise StopCollection("robots_denied")
                if decision.delay > 30:
                    raise StopCollection("crawl_delay_requires_review")
                # Reserve the next request as a later task instead of sleeping in the worker.
                body, _, metadata = fetcher.get(ENDPOINT, limit=524288, html=False,
                    json_body={"event": event_id}, request_headers={"Authorization": "token " + card.token},
                    json_response=True, accepted_statuses=(400,), delay=decision.delay)
                payload = json.loads(body)
                bundle = json.dumps({"event_id": event_id, "card_html": card.html, "response_body": body},
                                    ensure_ascii=False)
                if len(bundle.encode("utf-8")) > 2097152:
                    raise StopCollection("response_too_large")
                if "event" in payload:
                    try:
                        item, _, _ = bundle_observation(bundle)
                        status, code = "success", "parsed"
                    except (ValueError, KeyError, TypeError):
                        status, code = "error", "widget_layout_changed"
                else:
                    # Sold out is not a publication veto. Some widgets omit all event
                    # metadata in this response, so there is nothing new to verify.
                    status, code = "blocked", "widget_metadata_unavailable"
                    if payload.get("error_core") != "tickets_sold_out":
                        code = "widget_response_invalid"
                digest = hashlib.sha256(bundle.encode()).hexdigest()
                with Session(engine) as db, db.begin():
                    snapshot_id = db.scalar(insert(RawSnapshot).values(source_id=source.id,
                        requested_url=ENDPOINT, final_url=ENDPOINT, fetched_at=now,
                        http_status=metadata["http_status"], content_type="application/json",
                        body=bundle, sha256=digest, response_metadata={**metadata,
                            "listing_snapshot_id": str(listing.id), "event_id": event_id})
                        .on_conflict_do_nothing(constraint="uq_snapshot_content").returning(RawSnapshot.id))
                    if snapshot_id is None:
                        snapshot_id = db.scalar(select(RawSnapshot.id).where(
                            RawSnapshot.source_id == source.id, RawSnapshot.final_url == ENDPOINT,
                            RawSnapshot.sha256 == digest))
                    if item:
                        db.execute(insert(IngestedItem).values(snapshot_id=snapshot_id,
                            adapter_version=VERSION, **item.model_dump())
                            .on_conflict_do_nothing(constraint="uq_ingested_item"))
    except StopCollection as error:
        if error.code in {"rate_limit", "http_429"}:
            return {"code": error.code, "retry_after": error.retry_after or 30}
        status, code, retry_after = error.status, error.code, error.retry_after
        if error.disable or error.code == "robots_denied":
            with Session(engine) as db, db.begin():
                current = db.get(Source, source.id)
                current.enabled = False
                current.access_status = "unavailable"
    except (httpx.HTTPError, RedisError, ValueError, KeyError, TypeError):
        pass
    with Session(engine) as db, db.begin():
        run = IngestionRun(source_id=source.id, snapshot_id=snapshot_id, policy_review_id=policy.id,
            started_at=now, finished_at=datetime.now(timezone.utc), status=status,
            code=code, task_id=task_id, item_count=int(item is not None))
        db.add(run)
        db.flush()
        if item:
            db.add(PipelineJob(ingestion_run_id=run.id, snapshot_id=snapshot_id, state="pending", attempts=0))
    return {"code": code, "item_count": int(item is not None), "retry_after": retry_after}
