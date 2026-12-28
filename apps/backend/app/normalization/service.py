from app.ingestion.policy import review_is_current
import hashlib
import json
from datetime import datetime, timezone
from uuid import UUID
from zoneinfo import ZoneInfo

from bs4 import BeautifulSoup
from sqlalchemy import func,select,text
from sqlalchemy.orm import Session
from app.config import settings
from app.db import engine
from app.models import (AiReservation,AuditEntry,Candidate,Evidence,IngestedItem,IngestionRun,
                        NormalizationRun,RawSnapshot,Source,SourcePolicyReview,ValidationRun)
from app.normalization.ai import AiBlocked,select_quotes
from app.normalization.contracts import Issue,NormalizationResult
from app.normalization.engine import VERSION,ai_input,normalize,scope_for
from app.ingestion.business_adapters import BUSINESS_ADAPTERS


def normalize_item(item_id:UUID, *, use_ai=False, revision='default', as_of=None) -> NormalizationResult:
    as_of=as_of or datetime.now(timezone.utc)
    if as_of.tzinfo is None:raise ValueError('as_of requires timezone')
    with Session(engine) as db,db.begin():
        item=db.get(IngestedItem,item_id)
        if item is None:raise ValueError('Unknown ingested item')
        snapshot=db.get(RawSnapshot,item.snapshot_id);source=db.get(Source,snapshot.source_id)
        observed=db.scalar(select(func.max(IngestionRun.finished_at)).where(IngestionRun.snapshot_id==snapshot.id,
                           IngestionRun.status.in_(['success','unchanged']))) or snapshot.fetched_at
        policy=db.scalar(select(SourcePolicyReview).where(SourcePolicyReview.source_id==source.id)
                         .order_by(SourcePolicyReview.created_at.desc()).limit(1))
        context={'as_of_day':as_of.astimezone(ZoneInfo('Europe/Moscow')).date().isoformat(),
                 'observed_at':observed.isoformat(),'policy_id':str(policy.id) if policy else None,
                 'mode':'openai' if use_ai else 'rules','model':settings.openai_model if use_ai else None,
                 'revision':revision,'schedule_year_policy':{'default_year':2026,'explicit_year_preserved':True,'authority':'operator'},'source_access':source.access_status,'source_enabled':source.enabled,
                 'policy_expired':not review_is_current(policy,as_of)}
        # Time-sensitive classifications must be re-evaluated before using a
        # cached result, including a session starting later on the same day.
        _,baseline_issues,_=normalize(item,snapshot,source.slug,as_of,observed)
        context['baseline_issues']=[issue.model_dump() for issue in baseline_issues]
        if use_ai:
            context['ai_config']={'enabled':settings.openai_enabled,'key_present':bool(settings.openai_api_key and settings.openai_api_key.get_secret_value()),
                'daily_budget':str(settings.openai_daily_budget_usd),'input_rate':str(settings.openai_input_usd_per_million),
                'output_rate':str(settings.openai_output_usd_per_million),'max_input_bytes':settings.openai_max_input_bytes,
                'max_output_tokens':settings.openai_max_output_tokens,'max_attempts':settings.openai_max_attempts}
        fingerprint=hashlib.sha256(json.dumps({'context':context,'version':VERSION,'snapshot':snapshot.sha256,
                                             'adapter':item.adapter_version},sort_keys=True).encode()).hexdigest()
        db.execute(text("SELECT pg_advisory_xact_lock(hashtext(:key))"),{'key':'normalize:'+str(item.id)})
        existing=db.scalar(select(NormalizationRun).where(NormalizationRun.item_id==item.id,NormalizationRun.fingerprint==fingerprint))
        if existing:
            validation=db.get(ValidationRun,existing.validation_id)
            from app.offers import publish_automatic
            publish_automatic(db,existing.candidate_id)
            return NormalizationResult(run_id=existing.id,candidate_id=existing.candidate_id,validation_id=validation.id,
                                       passed=validation.passed,issues=[Issue.model_validate(i) for i in validation.issues],reused=True)
        selection=None;ai_issue=None
        if use_ai:
            scope=scope_for(BeautifulSoup(snapshot.body,'html.parser'),item,source.slug)
            if scope:
                try:selection=select_quotes(item.id,ai_input(scope))
                except AiBlocked as error:ai_issue=Issue(code=str(error),field_path='ai')
            else:ai_issue=Issue(code='event_scope_not_unique',field_path='ai')
        proposal,issues,facts=normalize(item,snapshot,source.slug,as_of,observed,selection)
        if ai_issue:issues.append(ai_issue)
        if source.kind!='primary_candidate' or source.scope=='excluded':issues.append(Issue(code='source_not_primary_spb',field_path='source'))
        if (not review_is_current(policy,as_of) or source.access_status!='reviewed'
                or source.robots_status!='allowed' or source.terms_status!='allowed'):
            issues.append(Issue(code='source_policy_unverified_or_expired',field_path='source'))
        previous=db.scalar(select(NormalizationRun.candidate_id).where(NormalizationRun.item_id==item.id)
                           .order_by(NormalizationRun.created_at.desc()).limit(1))
        # PostgreSQL now() is constant for a transaction; rapid revisions must
        # retain their actual creation order instead of falling back to UUIDs.
        candidate=Candidate(snapshot_id=snapshot.id,previous_id=previous,schema_version=2,created_at=datetime.now(timezone.utc),
                             extractor=VERSION+(':ai' if use_ai else ':rules'),payload=proposal.model_dump(mode='json'))
        db.add(candidate);db.flush()
        for fact in facts:
            db.add(Evidence(candidate_id=candidate.id,snapshot_id=snapshot.id,**fact.model_dump()))
        validation=ValidationRun(candidate_id=candidate.id,validator_version=VERSION,
                                 passed=not issues,issues=[issue.model_dump() for issue in issues])
        db.add(validation);db.flush()
        context['as_of']=as_of.isoformat()
        context['ai_reservations']=[str(x) for x in db.scalars(select(AiReservation.id).where(AiReservation.item_id==item.id))] if use_ai else []
        run=NormalizationRun(item_id=item.id,candidate_id=candidate.id,validation_id=validation.id,
                              fingerprint=fingerprint,normalizer_version=VERSION,context=context)
        db.add(run);db.flush()
        db.add(AuditEntry(entity_type='candidate',entity_id=candidate.id,action='normalized',actor='normalizer',
                          details={'item_id':str(item.id),'run_id':str(run.id),'passed':validation.passed,'mode':context['mode']}))
        from app.offers import publish_automatic
        publish_automatic(db,candidate.id)
        return NormalizationResult(run_id=run.id,candidate_id=candidate.id,validation_id=validation.id,
                                   passed=validation.passed,issues=issues)


def normalize_snapshot(snapshot_id:UUID):
    with Session(engine) as db:
        query=select(IngestedItem.id).where(IngestedItem.snapshot_id==snapshot_id)
        snapshot=db.get(RawSnapshot,snapshot_id)
        source=db.get(Source,snapshot.source_id) if snapshot else None
        if source and (source.slug in {'pl-spb', 'new-holland', 'vokzal1853'} or source.slug in BUSINESS_ADAPTERS):
            from app.ingestion.adapters import ADAPTERS
            # Old immutable observations remain audit history, not daily work.
            query=query.where(IngestedItem.adapter_version==ADAPTERS[source.slug].version)
        identifiers=list(db.scalars(query.distinct(IngestedItem.source_key).order_by(
            IngestedItem.source_key,IngestedItem.created_at.desc(),IngestedItem.id.desc())))
    return [normalize_item(identifier) for identifier in identifiers]
