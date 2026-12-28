"""Publishing source listings without inventing missing session facts."""
from app.ingestion.policy import review_is_current
from datetime import date,datetime,timedelta,timezone
import json
from collections import defaultdict
from uuid import UUID
from zoneinfo import ZoneInfo
from typing import Annotated
from fastapi import APIRouter,HTTPException,Query,Response
from sqlalchemy import and_,select,func,text
from app.schemas import StrictModel
from app.models import (OfferPublication,Candidate,ValidationRun,NormalizationRun,RawSnapshot,
                        Source,SourcePolicyReview,IngestedItem,IngestionRun,ReviewDecision,AuditEntry)
from app.normalization.contracts import Proposal
from app.db import engine
from sqlalchemy.orm import Session
from app.catalog_presentation import Admission,admission_status,catalog_snapshot_details,has_adult_program,snapshot_scope_details
from app.catalog_filters import EventCategory,Period,categorize,is_gastronomy,date_window,matches_window,chronological_offers,deduplicate_offers
from app.ingestion.bdt_photos import bdt_photo
from app.event_covers import event_cover

SOFT_ISSUES={'missing_year','missing_start_date','missing_price','missing_city','missing_address','draft_schema_invalid',
             'unsupported_schedule','unsupported_price_or_conditions'}
router=APIRouter(tags=['catalog'])
EDITORIAL_VERSION = 'editorial-announcement-v1'


def offer_image(source_slug, item, url):
    cover = event_cover(url, item.title_text)
    if cover and (cover['status'] == 'approved' or
                  (cover.get('replaces_image') and cover['replaces_image'] == item.locators.get('image_url'))):
        return cover['image']
    return item.locators.get('image_url') or (cover['image'] if cover else None) or (bdt_photo(url) if source_slug == 'bdt' else None)


def ensure_current(proposal,observed,now,*,editorial=False):
    if observed>now+timedelta(minutes=5) or (not editorial and now-observed>timedelta(hours=48)):raise ValueError('stale_snapshot')
    today=now.astimezone(ZoneInfo('Europe/Moscow')).date()
    for session in proposal.sessions:
        if session.ends_on and session.ends_on<today:raise ValueError('event_in_past')
        if session.starts_on and (session.ends_on or session.starts_on)<today:raise ValueError('event_in_past')
        if session.starts_at and session.starts_at<now and (session.ends_at is None or session.ends_at<now):
            raise ValueError('session_started_or_ended')


def current_candidate_ids(db):
    seen=select(IngestionRun.snapshot_id,func.max(IngestionRun.finished_at).label('seen_at')).where(
        IngestionRun.status.in_(['success','unchanged'])).group_by(IngestionRun.snapshot_id).subquery()
    ranked=select(Candidate.id.label('id'),func.row_number().over(
        partition_by=[RawSnapshot.source_id,IngestedItem.source_key],order_by=[
            func.coalesce(seen.c.seen_at,RawSnapshot.fetched_at).desc(),IngestedItem.created_at.desc(),
            Candidate.created_at.desc(),Candidate.id.desc()]).label('position')).join(
            NormalizationRun,NormalizationRun.candidate_id==Candidate.id).join(
            IngestedItem,NormalizationRun.item_id==IngestedItem.id).join(
            RawSnapshot,Candidate.snapshot_id==RawSnapshot.id).outerjoin(seen,seen.c.snapshot_id==RawSnapshot.id).subquery()
    return select(ranked.c.id).where(ranked.c.position==1)


def publish_offer(db,candidate_id,*,actor='source-trust-policy',manual=False,reason='Trusted venue; no advertising signal',now=None):
    now=now or datetime.now(timezone.utc)
    candidate=db.get(Candidate,candidate_id)
    if candidate is None:raise ValueError('candidate_not_found')
    db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'),{'key':'editor:'+str(candidate_id)})
    if db.scalar(select(ReviewDecision.id).where(ReviewDecision.candidate_id==candidate_id,ReviewDecision.decision=='rejected')):
        raise ValueError('candidate_rejected')
    existing=db.scalar(select(OfferPublication).where(OfferPublication.candidate_id==candidate_id))
    if existing:return existing
    if candidate_id not in set(db.scalars(current_candidate_ids(db))):raise ValueError('candidate_superseded')
    run=db.scalar(select(NormalizationRun).where(NormalizationRun.candidate_id==candidate_id))
    validation=db.get(ValidationRun,run.validation_id)
    codes={i['code'] for i in validation.issues}
    ad={code for code in codes if code.startswith('advertising_')}
    if ad and not manual:raise ValueError('advertising_review_required')
    if codes-SOFT_ISSUES-ad:raise ValueError('unverified_or_invalid_facts')
    snapshot=db.get(RawSnapshot,candidate.snapshot_id)
    source=db.get(Source,snapshot.source_id)
    editorial=manual and candidate.extractor==EDITORIAL_VERSION and run.normalizer_version==EDITORIAL_VERSION and validation.passed
    if source.kind!='primary_candidate' or source.scope=='excluded':raise ValueError('source_not_primary')
    if source.scope=='mixed' and any(s.city!='Санкт-Петербург' for s in Proposal.model_validate(candidate.payload).sessions):
        raise ValueError('city_not_confirmed_spb')
    policy=db.scalar(select(SourcePolicyReview).where(SourcePolicyReview.source_id==source.id).order_by(SourcePolicyReview.created_at.desc()).limit(1))
    if not editorial and (not review_is_current(policy,now) or source.access_status!='reviewed'):raise ValueError('source_policy_expired')
    observed=db.scalar(select(func.max(IngestionRun.finished_at)).where(IngestionRun.snapshot_id==snapshot.id,
        IngestionRun.status.in_(['success','unchanged']))) or snapshot.fetched_at
    proposal=Proposal.model_validate(candidate.payload)
    ensure_current(proposal,observed,now,editorial=editorial)
    if not reason.strip():raise ValueError('reason_required')
    if manual:
        db.add(ReviewDecision(candidate_id=candidate_id,decision='approved',reviewer=actor,reason=reason.strip()))
    publication=OfferPublication(candidate_id=candidate_id,validation_id=validation.id,validation_passed=validation.passed,published_by=actor,
        mode='editor' if manual else 'automatic',reason=reason.strip(),created_at=now)
    db.add(publication);db.flush()
    db.add(AuditEntry(entity_type='offer_publication',entity_id=publication.id,action='published',actor=actor,
        details={'candidate_id':str(candidate_id),'mode':publication.mode,'reason':reason.strip(),'policy':'trusted-venues-v1'}))
    return publication


def publish_automatic(db,candidate_id):
    try:return publish_offer(db,candidate_id)
    except ValueError:return None


class PublicOffer(StrictModel):
    id:UUID
    title:str
    venue:str
    source_url:str
    image_url:str|None
    categories:list[EventCategory]
    admission:Admission='unknown'
    adult_only:bool=False
    location_key:str|None=None
    proposal:Proposal


@router.get('/events/favorites',response_model=list[PublicOffer])
def favorite_offers(id:list[UUID]=Query(max_length=100)):
    with Session(engine) as db:
        rows=db.execute(select(OfferPublication,Candidate,IngestedItem,Source,RawSnapshot)
            .join(Candidate,OfferPublication.candidate_id==Candidate.id)
            .join(NormalizationRun,NormalizationRun.candidate_id==Candidate.id)
            .join(IngestedItem,NormalizationRun.item_id==IngestedItem.id)
            .join(RawSnapshot,Candidate.snapshot_id==RawSnapshot.id)
            .join(Source,RawSnapshot.source_id==Source.id)
            .where(OfferPublication.id.in_(id),Source.scope!='excluded',
                ~select(ReviewDecision.id).where(ReviewDecision.candidate_id==Candidate.id,ReviewDecision.decision=='rejected').exists())).all()
        result=[]
        grouped=defaultdict(list)
        for _,candidate,item,_,_ in rows:
            grouped[candidate.snapshot_id].append((str(item.id),item.source_key,json.dumps(item.locators,sort_keys=True)))
        details={}
        for publication,candidate,item,source,snapshot in rows:
            proposal=Proposal.model_validate(candidate.payload)
            if snapshot.id not in details:
                details[snapshot.id]=snapshot_scope_details(source.slug,snapshot.body,tuple(sorted(grouped[snapshot.id])))
            description,evidence,location_key=details[snapshot.id][str(item.id)]
            url = item.detail_url or proposal.source_url
            result.append(PublicOffer(id=publication.id,title=proposal.title,venue=source.name,
                source_url=url,image_url=offer_image(source.slug,item,url),
                categories=categorize(proposal.title,description or '',hint=item.locators.get('category_hint'),
                                      source_slug=source.slug,source_url=item.detail_url or proposal.source_url,
                                      gastronomy=is_gastronomy(proposal.title,description or '',source.slug)),
                admission=admission_status(proposal,item.locators.get('editorial_admission',evidence)),
                adult_only=any(item.locators.get(key)=='18+' for key in ('editorial_age','age_rating')) or has_adult_program(description),
                location_key=location_key if len(proposal.sessions) == 1 else None, proposal=proposal))
        return result


@router.get('/events',response_model=list[PublicOffer])
def public_offers(when:Period='all',on:date|None=None,category:EventCategory|None=None,
                  limit:Annotated[int,Query(ge=1,le=1000)]=1000,
                  offset:Annotated[int,Query(ge=0)]=0,response:Response=None):
    now=datetime.now(timezone.utc)
    try:window=date_window(when,on,now)
    except ValueError:raise HTTPException(422,'Укажите дату')
    with Session(engine) as db:
        rows=db.execute(select(OfferPublication,Candidate,IngestedItem,Source).join(
            Candidate,OfferPublication.candidate_id==Candidate.id).join(NormalizationRun,NormalizationRun.candidate_id==Candidate.id).join(
            IngestedItem,NormalizationRun.item_id==IngestedItem.id).join(RawSnapshot,Candidate.snapshot_id==RawSnapshot.id).join(
            Source,RawSnapshot.source_id==Source.id).where(Candidate.id.in_(current_candidate_ids(db)),Source.scope!='excluded',
            ~select(ReviewDecision.id).where(ReviewDecision.candidate_id==Candidate.id,ReviewDecision.decision=='rejected').exists()
            ).order_by(OfferPublication.created_at.desc())).all()
        grouped=defaultdict(list)
        for pub,candidate,item,source in rows:
            grouped[candidate.snapshot_id].append((str(item.id),item.source_key,json.dumps(item.locators,sort_keys=True)))
        relevant=[]
        for pub,candidate,item,source in rows:
            proposal=Proposal.model_validate(candidate.payload)
            if matches_window(proposal.sessions,window):
                relevant.append((pub,candidate,item,source,proposal))
        snapshot_ids={candidate.snapshot_id for _,candidate,_,_,_ in relevant}
        if not snapshot_ids:return []
        observed=dict(db.execute(select(RawSnapshot.id,func.coalesce(func.max(IngestionRun.finished_at),RawSnapshot.fetched_at))
            .outerjoin(IngestionRun,and_(IngestionRun.snapshot_id==RawSnapshot.id,IngestionRun.status.in_(['success','unchanged'])))
            .where(RawSnapshot.id.in_(snapshot_ids)).group_by(RawSnapshot.id)).all())
        descriptions={}
        result=[]
        reviewed_business_sessions = set()
        automated_business_offers = {}
        for pub,candidate,item,source,proposal in relevant:
            snapshot_id=candidate.snapshot_id
            try:ensure_current(proposal,observed[snapshot_id],now,editorial=pub.mode=='editor' and candidate.extractor==EDITORIAL_VERSION)
            except ValueError:continue
            if snapshot_id not in descriptions:
                descriptions[snapshot_id]=catalog_snapshot_details(
                    snapshot_id,source.slug,tuple(sorted(grouped[snapshot_id])),
                    lambda: db.scalar(select(RawSnapshot.body).where(RawSnapshot.id==snapshot_id)))
            description,evidence,location_key=descriptions[snapshot_id][str(item.id)]
            # Recheck the current operator limit; cached text only comes from immutable snapshots/items.
            if source.slug=='pl-spb' and description is None:continue
            categories=categorize(proposal.title,description or '',hint=item.locators.get('category_hint'),
                                  source_slug=source.slug,source_url=item.detail_url or proposal.source_url,
                                  gastronomy=is_gastronomy(proposal.title,description or '',source.slug))
            url = item.detail_url or proposal.source_url
            if source.slug in {'b2b-community', 'raketa-networking'} and len(proposal.sessions) == 1:
                start = proposal.sessions[0].starts_at
                if start is not None:
                    key = (url, start)
                    if candidate.extractor == EDITORIAL_VERSION:
                        reviewed_business_sessions.add(key)
                    else:
                        automated_business_offers[pub.id] = key
            result.append(PublicOffer(id=pub.id,title=proposal.title,venue=source.name,source_url=url,
                image_url=offer_image(source.slug,item,url),categories=categories,
                admission=admission_status(proposal,item.locators.get('editorial_admission',evidence)),
                adult_only=any(item.locators.get(key)=='18+' for key in ('editorial_age','age_rating')) or has_adult_program(description),
                location_key=location_key if len(proposal.sessions) == 1 else None, proposal=proposal))
        result=deduplicate_offers([offer for offer in result
            if automated_business_offers.get(offer.id) not in reviewed_business_sessions])
        if category is not None:result=[offer for offer in result if category in offer.categories]
        if response is not None and offset+limit<len(result):
            response.headers['X-Next-Offset']=str(offset+limit)
        return chronological_offers(result,limit=limit,offset=offset)
