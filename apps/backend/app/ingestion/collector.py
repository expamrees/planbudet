from app.ingestion.policy import review_is_current
import hashlib
import math
import re
import time
from datetime import datetime, timezone
from email.utils import parsedate_to_datetime
from urllib.parse import urlsplit
from uuid import UUID
from typing import Literal

import httpx
from redis import Redis
from redis.exceptions import RedisError
from sqlalchemy import select
from sqlalchemy.dialects.postgresql import insert
from sqlalchemy.orm import Session

from app.config import settings
from app.db import engine
from app.models import IngestedItem, IngestionRun, PipelineJob, RawSnapshot, Source, SourcePolicyReview
from app.schemas import StrictModel
from app.ingestion.adapters import ADAPTERS, LayoutChanged, PosterOnlySchedule
from app.ingestion.robots import USER_AGENT, evaluate_robots


class CollectResult(StrictModel):
    run_id: UUID
    status: Literal["success","unchanged","blocked","deferred","error"]
    code: str
    item_count: int
    retry_after: int | None = None


class StopCollection(Exception):
    def __init__(self, code: str, status="blocked", retry_after=None, disable=False):
        self.code, self.status, self.retry_after, self.disable = code, status, retry_after, disable


class SafeFetcher:
    def __init__(self, client, redis, origin, max_wait=30):
        self.client,self.redis,self.origin=client,redis,origin
        self.gate="culture:request:"+urlsplit(origin).netloc
        self.last_request=None
        self.max_wait=max_wait

    def get(self, url, *, limit, html, xml=False, delay=10, public_cards_selector=None, allow_missing_robots=False,
            json_body=None, request_headers=None, json_response=False, accepted_statuses=(),
            allow_mislabeled_robots=False):
        if urlsplit(url).scheme!="https" or urlsplit(url).netloc!=urlsplit(self.origin).netloc:
            raise StopCollection("outside_origin")
        ttl=self.redis.ttl(self.gate)
        wait=max(0,ttl+1 if ttl>=0 else 0,
                 delay-(time.monotonic()-self.last_request) if self.last_request is not None else 0)
        if wait>self.max_wait:raise StopCollection("rate_limit", "deferred",math.ceil(wait))
        if wait>0:time.sleep(wait+.05)
        self.redis.set(self.gate,"1",ex=max(10,math.ceil(delay)))
        self.last_request=time.monotonic()
        request = {"json": json_body, "headers": request_headers} if json_body is not None else {}
        with self.client.stream("POST" if json_body is not None else "GET",url,**request) as response:
            if response.status_code in {401,403}:
                raise StopCollection("http_access_denied",disable=True)
            if response.status_code==429:
                wait=retry_after_seconds(response.headers.get("retry-after"))
                self.redis.set(self.gate,"1",ex=wait)
                raise StopCollection("http_429","deferred",wait)
            if response.is_redirect:raise StopCollection("redirect_requires_review")
            if response.status_code>=500:raise StopCollection("http_server_error","error",60)
            missing_robots=(allow_missing_robots and not html and url==self.origin+'/robots.txt'
                            and response.status_code in {404,410})
            if response.status_code!=200 and not missing_robots and response.status_code not in accepted_statuses:raise StopCollection("http_status_"+str(response.status_code))
            content_type=response.headers.get("content-type","").split(";",1)[0].strip().lower()
            expected_types = {"application/json"} if json_response else {"application/xml", "text/xml"} if xml else (
                {"text/html", "application/xhtml+xml"} if html else {"text/plain"}
            )
            mislabeled_robots = (allow_mislabeled_robots and not html and content_type == 'text/html'
                                 and url == self.origin + '/robots.txt' and response.status_code == 200)
            if not missing_robots and not mislabeled_robots and content_type not in expected_types:
                raise StopCollection("unexpected_content_type")
            parts=[]; size=0
            for part in response.iter_bytes():
                size+=len(part)
                if size>limit:raise StopCollection("response_too_large")
                parts.append(part)
            raw=b"".join(parts)
            encoding=response.charset_encoding
            if not encoding and html:
                declared=re.search(rb'<meta\s+[^>]*charset\s*=\s*["\']?([a-zA-Z0-9_-]+)',raw[:4096],re.I)
                if declared:encoding=declared[1].decode('ascii')
            encoding=(encoding or 'utf-8').lower()
            if encoding not in {'utf-8','utf8','windows-1251','cp1251'}:
                raise StopCollection('unsupported_encoding')
            try:
                body=raw.decode(encoding,errors="strict")
            except UnicodeDecodeError:
                if html or url != self.origin + '/robots.txt':
                    raise
                # Robots comments can be discarded without changing any access rule.
                directives = b'\n'.join(line.split(b'#', 1)[0] for line in raw.splitlines())
                body = directives.decode(encoding, errors='strict')
            if mislabeled_robots:
                directives = [line.split('#', 1)[0].strip() for line in body.splitlines()]
                directives = [line for line in directives if line]
                if not any(re.fullmatch(r'user-agent\s*:\s*\S+', line, re.I) for line in directives) or any(
                    not re.fullmatch(r'(?:user-agent|allow|disallow|host|sitemap|crawl-delay|request-rate)\s*:[^<>]*',
                                     line, re.I) for line in directives):
                    raise StopCollection('unexpected_content_type')
            if len(body.encode("utf-8"))>limit:raise StopCollection("response_too_large")
            # Detect common challenge pages; never submit forms or attempt a bypass.
            low=body.lower()
            strong_challenge=any(marker in low for marker in ('<title>captcha','cf-chl-','id="captcha"'))
            widget_marker=any(marker in low for marker in ('g-recaptcha','hcaptcha.com/1/api.js'))
            public_listing=False
            if widget_marker and public_cards_selector and not strong_challenge:
                from bs4 import BeautifulSoup
                soup=BeautifulSoup(body,'html.parser')
                # A global login SDK is not an access challenge. Only permit the
                # reviewed public layout, with no actual captcha widgets present.
                public_listing=bool(soup.select(public_cards_selector)) and not soup.select('.g-recaptcha,.h-captcha,[data-sitekey]')
            if strong_challenge or (widget_marker and not public_listing):
                raise StopCollection("captcha",disable=True)
            metadata={key:response.headers[key] for key in ("etag","last-modified","content-language") if key in response.headers}
            metadata['source_encoding']=encoding
            metadata['response_bytes_sha256']=hashlib.sha256(raw).hexdigest()
            metadata['http_status']=response.status_code
            if missing_robots:metadata['robots_absent']=True
            return body,content_type,metadata


def retry_after_seconds(value: str | None) -> int:
    if value:
        try:return max(60,int(value))
        except ValueError:
            try:
                instant=parsedate_to_datetime(value)
                if instant.tzinfo is None:instant=instant.replace(tzinfo=timezone.utc)
                return max(60,math.ceil((instant-datetime.now(timezone.utc)).total_seconds()))
            except (ValueError,TypeError,OverflowError):pass
    return 3600


def collect(slug: str, task_id: str | None = None) -> CollectResult:
    started=datetime.now(timezone.utc)
    with Session(engine) as db:
        source=db.scalar(select(Source).where(Source.slug==slug))
        if source is None:raise ValueError("Unknown source")
        policy=db.scalar(select(SourcePolicyReview).where(SourcePolicyReview.source_id==source.id)
                         .order_by(SourcePolicyReview.created_at.desc()).limit(1))
    snapshot_id=None
    def record(status,code,count=0,retry_after=None,disable=False,queue=True):
        with Session(engine) as db,db.begin():
            if disable:
                current=db.get(Source,source.id)
                current.enabled=False
                current.access_status=("captcha" if code=="captcha" else
                                       "pending" if code=="policy_expired_or_missing" else "unavailable")
                if code=="robots_denied":current.robots_status="denied"
            run=IngestionRun(source_id=source.id, snapshot_id=snapshot_id,
                             policy_review_id=policy.id if policy else None,
                             started_at=started,finished_at=datetime.now(timezone.utc),
                             status=status,code=code,task_id=task_id,item_count=count)
            db.add(run);db.flush()
            if queue and not getattr(adapter,'discovery_only',False) and status in {'success','unchanged'} and snapshot_id is not None:
                db.add(PipelineJob(ingestion_run_id=run.id,snapshot_id=snapshot_id,state='pending',attempts=0))
            return CollectResult(run_id=run.id,status=status,code=code,item_count=count,retry_after=retry_after)
    adapter=ADAPTERS.get(slug)
    if not source.enabled:return record("blocked","source_disabled")
    allowed_kind=source.kind=="primary_candidate" or (
        source.kind=="secondary" and getattr(adapter,"discovery_only",False))
    if (not allowed_kind or source.scope=="excluded" or source.robots_status!="allowed"
            or source.terms_status!="allowed" or source.access_status!="reviewed"):
        return record("blocked","source_policy_incomplete")
    if (adapter is None or source.fetch_url!=adapter.url or not review_is_current(policy,started) or adapter.url not in policy.allowed_urls):
        return record("blocked","policy_expired_or_missing",disable=True)
    if slug == 'stage-standup':
        from app.ingestion.stage_widgets import ENDPOINT
        if ENDPOINT not in policy.allowed_urls:
            return record("blocked", "widget_policy_unverified")
    origin="https://"+urlsplit(adapter.url).netloc
    try:
        with Redis.from_url(settings.redis_url,socket_connect_timeout=3,socket_timeout=3) as redis:
            lock=redis.lock("culture:collect-lock:"+urlsplit(origin).netloc,timeout=900,blocking=False)
            if not lock.acquire():return record("deferred","already_running",retry_after=60)
            try:
                # Identical honest UA, verified TLS, no proxy inheritance, no automatic redirects.
                with httpx.Client(timeout=httpx.Timeout(15),headers={"User-Agent":USER_AGENT},
                                  follow_redirects=False,trust_env=False) as client:
                    max_delay=getattr(adapter,'max_crawl_delay',30)
                    fetcher=SafeFetcher(client,redis,origin,max_wait=max_delay)
                    robots,_,robots_metadata=fetcher.get(origin+"/robots.txt",limit=131072,html=False,
                        allow_missing_robots=getattr(adapter,'allow_missing_robots',False),
                        allow_mislabeled_robots=getattr(adapter,'allow_mislabeled_robots',False))
                    decision=evaluate_robots('' if robots_metadata.get('robots_absent') else robots,adapter.url)
                    if not decision.allowed:raise StopCollection("robots_denied",disable=True)
                    if decision.delay>max_delay:raise StopCollection("crawl_delay_requires_review")
                    xml_index = getattr(adapter, 'xml_index', False)
                    html_limit = 5242880 if source.slug == 'lets-dance' and adapter.url == 'https://letsdancestudios.ru/' else 2097152
                    body,content_type,metadata=fetcher.get(adapter.url,limit=131072 if xml_index else html_limit,
                        html=not xml_index,xml=xml_index,delay=decision.delay,
                        public_cards_selector=getattr(adapter,"public_cards_selector",None))
                    pages=[adapter.url]
                    if source.slug == 'a2':
                        if not all(url in policy.allowed_urls for url in adapter.additional_allowed_urls):
                            raise StopCollection('page_not_reviewed')

                        def fetch_archive(url):
                            if not adapter.archive_number(url):
                                raise StopCollection('page_plan_invalid')
                            rule = evaluate_robots(robots, url)
                            if not rule.allowed:
                                raise StopCollection('robots_denied')
                            if rule.delay > max_delay:
                                raise StopCollection('crawl_delay_requires_review')
                            return fetcher.get(url, limit=2097152, html=True, delay=rule.delay)[0]

                        from zoneinfo import ZoneInfo
                        upcoming = list(adapter.planned_pages(body, fetch_archive, started.astimezone(ZoneInfo('Europe/Moscow')).date()))
                        if len(upcoming) > 60:
                            raise StopCollection('page_plan_invalid')
                        for url in upcoming:
                            rule = evaluate_robots(robots, url)
                            if not rule.allowed:
                                raise StopCollection('robots_denied')
                            if rule.delay > max_delay:
                                raise StopCollection('crawl_delay_requires_review')
                        pages.extend(upcoming)
                    if hasattr(adapter,'extra_urls') and (not getattr(adapter, 'optional_detail_pages', False) or
                            all(url in policy.allowed_urls for url in adapter.additional_allowed_urls)):
                        extra=adapter.extra_urls(body)
                        if len(extra)>10 or len(set(extra))!=len(extra):raise StopCollection('page_plan_invalid')
                        for url in extra:
                            if not any(url==allowed or (allowed.endswith('/') and url.startswith(allowed))
                                       for allowed in policy.allowed_urls if allowed!=adapter.url or
                                       allowed in getattr(adapter,'additional_allowed_urls',())):
                                raise StopCollection('page_not_reviewed')
                            d=evaluate_robots('' if robots_metadata.get('robots_absent') else robots,url)
                            if not d.allowed:raise StopCollection('robots_denied')
                            if d.delay>max_delay:raise StopCollection('crawl_delay_requires_review')
                        pages.extend(extra)
                    total=0;results=[]
                    for page_url in pages:
                        if page_url!=adapter.url:
                            d=evaluate_robots('' if robots_metadata.get('robots_absent') else robots,page_url)
                            body,content_type,metadata=fetcher.get(page_url,limit=2097152,html=True,delay=d.delay)
                        digest=hashlib.sha256(body.encode('utf-8')).hexdigest()
                        with Session(engine) as db,db.begin():
                            values=dict(source_id=source.id,requested_url=page_url,final_url=page_url,
                                fetched_at=datetime.now(timezone.utc),http_status=200,
                                content_type=content_type,body=body,sha256=digest,
                                response_metadata=metadata | {'robots_sha256':hashlib.sha256(robots.encode()).hexdigest(),
                                    'robots_http_status':robots_metadata.get('http_status',200)})
                            snapshot_id=db.scalar(insert(RawSnapshot).values(**values)
                                .on_conflict_do_nothing(constraint='uq_snapshot_content').returning(RawSnapshot.id))
                            if snapshot_id is None:
                                snapshot_id=db.scalar(select(RawSnapshot.id).where(RawSnapshot.source_id==source.id,
                                    RawSnapshot.final_url==page_url,RawSnapshot.sha256==digest))
                        if slug == 'stage-standup':
                            from app.ingestion.stage_widgets import widget_cards
                            cards = widget_cards(body)
                            if not cards:
                                raise LayoutChanged("No linked public ticket cards")
                            return record('success', 'widget_listing', len(cards), queue=False)
                        observations=(adapter.extract_page(body,page_url) if hasattr(adapter,'extract_page') else adapter.extract(body))
                        inserted=0
                        with Session(engine) as db,db.begin():
                            for item in observations:
                                identifier=db.scalar(insert(IngestedItem).values(snapshot_id=snapshot_id,
                                    adapter_version=adapter.version,**item.model_dump()).on_conflict_do_nothing(
                                    constraint='uq_ingested_item').returning(IngestedItem.id))
                                inserted+=identifier is not None
                        total+=inserted
                        empty_code=('no_supported_schedule' if source.slug=='botsad' and page_url!=adapter.url
                                    else 'listing_index' if source.slug=='botsad' else 'no_dated_events')
                        results.append(record('success' if inserted else 'unchanged',
                            'parsed' if observations else empty_code,inserted,queue=bool(observations)))
                    if len(pages)==1:return results[0]
                    snapshot_id=None
                    return record('success' if total else 'unchanged','parsed_pages',total,queue=False)
            finally:
                lock.release()
    except StopCollection as error:
        return record(error.status,error.code,retry_after=error.retry_after,disable=error.disable)
    except PosterOnlySchedule:return record("blocked","poster_only_schedule")
    except LayoutChanged:return record("error","layout_changed")
    except UnicodeDecodeError:return record("error","invalid_utf8")
    except httpx.HTTPError:return record("error","network_error",retry_after=60)
    except RedisError:return record("error","redis_unavailable")
