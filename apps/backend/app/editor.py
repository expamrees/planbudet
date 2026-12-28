"""Local administrative API. No publication or arbitrary fact editing yet."""
from app.ingestion.policy import review_is_current
import hmac
from datetime import datetime
from typing import Literal
from uuid import UUID
from fastapi import APIRouter,Depends,HTTPException,Query
from fastapi.security import HTTPAuthorizationCredentials,HTTPBearer
from pydantic import Field
from sqlalchemy import select,text,func,case
from sqlalchemy.orm import Session
from app.config import settings
from app.db import engine
from app.models import (AuditEntry,Candidate,Evidence,IngestedItem,IngestionRun,NormalizationRun,
                        PipelineAttempt,PipelineJob,RawSnapshot,ReviewDecision,Source,SourcePolicyReview,ValidationRun)
from datetime import timezone
from app.normalization.contracts import Proposal,Issue,NormalizationResult
from app.normalization.service import normalize_item
from app.schemas import StrictModel

router=APIRouter(prefix='/editor',tags=['editor'])
bearer=HTTPBearer(auto_error=False)


class Principal(StrictModel):
    actor:str
    role:Literal['editor','publisher']


def authenticate(credentials:HTTPAuthorizationCredentials|None=Depends(bearer))->Principal:
    configured=[(settings.publisher_access_token,'publisher'),(settings.editor_access_token,'editor')]
    available=[(secret.get_secret_value(),role) for secret,role in configured if secret and len(secret.get_secret_value())>=32]
    test_token=settings.local_test_editor_token
    if test_token and test_token.get_secret_value():
        available.append((test_token.get_secret_value(),'editor'))
    if not available:raise HTTPException(503,'Editor access is not configured')
    supplied=credentials.credentials if credentials else ''
    for token,role in available:
        if hmac.compare_digest(supplied.encode(),token.encode()):return Principal(actor='local-'+role,role=role)
    raise HTTPException(401,'Authentication required',headers={'WWW-Authenticate':'Bearer'})


class EvidenceRead(StrictModel):
    field_path:str
    locator:str
    excerpt:str
    source_url:str


class DecisionRead(StrictModel):
    decision:Literal['approved','rejected']
    reviewer:str
    reason:str
    created_at:datetime


class ReviewRead(StrictModel):
    candidate_id:UUID
    proposal:Proposal
    passed:bool
    issues:list[Issue]
    evidence:list[EvidenceRead]
    decisions:list[DecisionRead]
    queue_state:Literal['blocked','ready','rejected']


class RejectInput(StrictModel):
    reason:str=Field(min_length=3,max_length=2000)


@router.get('/me',response_model=Principal)
def me(principal:Principal=Depends(authenticate))->Principal:return principal


@router.get('/candidates',response_model=list[ReviewRead])
def candidates(history:bool=False,moderation_only:bool=True,principal:Principal=Depends(authenticate))->list[ReviewRead]:
    with Session(engine) as db:
        seen=select(IngestionRun.snapshot_id,func.max(IngestionRun.finished_at).label('seen_at')).where(
            IngestionRun.status.in_(['success','unchanged'])).group_by(IngestionRun.snapshot_id).subquery()
        ranked=select(Candidate.id.label('candidate_id'),func.row_number().over(
            partition_by=[RawSnapshot.source_id,IngestedItem.source_key],
            order_by=[func.coalesce(seen.c.seen_at,RawSnapshot.fetched_at).desc(),IngestedItem.created_at.desc(),Candidate.created_at.desc(),Candidate.id.desc()]).label('position'))
        ranked=ranked.join(NormalizationRun,NormalizationRun.candidate_id==Candidate.id).join(
            IngestedItem,NormalizationRun.item_id==IngestedItem.id).join(RawSnapshot,Candidate.snapshot_id==RawSnapshot.id).outerjoin(seen,seen.c.snapshot_id==RawSnapshot.id).subquery()
        query=select(Candidate,ValidationRun).join(NormalizationRun,NormalizationRun.candidate_id==Candidate.id)
        query=query.join(ranked,ranked.c.candidate_id==Candidate.id)
        if not history:query=query.where(ranked.c.position==1)
        query=query.join(ValidationRun,NormalizationRun.validation_id==ValidationRun.id)
        if moderation_only and not history:
            from app.models import OfferPublication
            query=query.where(text("jsonb_path_exists(validation_runs.issues, '$[*] ? (@.code like_regex \"^advertising_\")')"),
                ~select(OfferPublication.id).where(OfferPublication.candidate_id==Candidate.id).exists(),
                ~select(ReviewDecision.id).where(ReviewDecision.candidate_id==Candidate.id,ReviewDecision.decision=='rejected').exists())
        rows=db.execute(query.order_by(Candidate.created_at.desc()).limit(100))
        result=[]
        for candidate,validation in rows:
            evidence=[EvidenceRead(field_path=e.field_path,locator=e.locator,excerpt=e.excerpt,source_url=s.final_url)
                for e,s in db.execute(select(Evidence,RawSnapshot).join(RawSnapshot,Evidence.snapshot_id==RawSnapshot.id).where(Evidence.candidate_id==candidate.id))]
            decisions=[DecisionRead.model_validate(row,from_attributes=True) for row in db.scalars(
                select(ReviewDecision).where(ReviewDecision.candidate_id==candidate.id).order_by(ReviewDecision.created_at))]
            result.append(ReviewRead(candidate_id=candidate.id,proposal=candidate.payload,passed=validation.passed,
                                     issues=validation.issues,evidence=evidence,decisions=decisions,
                                     queue_state='rejected' if decisions and decisions[-1].decision=='rejected' else 'ready' if validation.passed else 'blocked'))
        return result


class PublishRead(StrictModel):
    publication_id:UUID
    candidate_id:UUID


@router.post('/candidates/{identifier}/publish',response_model=PublishRead)
def publish(identifier:UUID,body:RejectInput,principal:Principal=Depends(authenticate))->PublishRead:
    from app.offers import publish_offer
    with Session(engine) as db,db.begin():
        try:publication=publish_offer(db,identifier,actor=principal.actor,manual=True,reason=body.reason)
        except ValueError as error:raise HTTPException(409,str(error))
        return PublishRead(publication_id=publication.id,candidate_id=identifier)


@router.post('/candidates/{identifier}/reject',response_model=DecisionRead)
def reject(identifier:UUID,body:RejectInput,principal:Principal=Depends(authenticate))->DecisionRead:
    if not body.reason.strip():raise HTTPException(422,'Reason must not be blank')
    with Session(engine) as db,db.begin():
        db.execute(text('SELECT pg_advisory_xact_lock(hashtext(:key))'),{'key':'editor:'+str(identifier)})
        if db.get(Candidate,identifier) is None:raise HTTPException(404,'Candidate not found')
        decision=ReviewDecision(candidate_id=identifier,decision='rejected',reviewer=principal.actor,reason=body.reason.strip())
        db.add(decision);db.flush()
        db.add(AuditEntry(entity_type='candidate',entity_id=identifier,action='editor_rejected',actor=principal.actor,
                          details={'review_id':str(decision.id),'reason':decision.reason}))
        return DecisionRead.model_validate(decision,from_attributes=True)


@router.post('/candidates/{identifier}/recheck',response_model=NormalizationResult)
def recheck(identifier:UUID,principal:Principal=Depends(authenticate))->NormalizationResult:
    with Session(engine) as db:
        row=db.scalar(select(NormalizationRun).where(NormalizationRun.candidate_id==identifier))
        if row is None:raise HTTPException(404,'Candidate not found')
        item_id=row.item_id
    # No external AI or arbitrary override is allowed through this endpoint.
    result=normalize_item(item_id)
    with Session(engine) as db,db.begin():
        db.add(AuditEntry(entity_type='candidate',entity_id=identifier,action='editor_rechecked',actor=principal.actor,
                          details={'result_candidate_id':str(result.candidate_id),'passed':result.passed}))
    return result


class JobRead(StrictModel):
    id:UUID
    state:Literal['pending','queued','done','failed']
    attempts:int
    last_error:str|None
    created_at:datetime


class PipelineRead(StrictModel):
    counts:dict[str,int]
    enabled_sources:int
    eligible_sources:int
    jobs:list[JobRead]
    source_reviews:list['SourceReviewRead']
    collection_issues:list['CollectionIssueRead']


class SourceReviewRead(StrictModel):
    slug:str
    enabled:bool
    expires_at:datetime|None
    access_status:str


class CollectionIssueRead(StrictModel):
    source_slug:str
    status:str
    code:str
    occurred_at:datetime


@router.get('/pipeline',response_model=PipelineRead)
def pipeline_status(principal:Principal=Depends(authenticate))->PipelineRead:
    now=datetime.now(timezone.utc)
    with Session(engine) as db:
        counts=dict(db.execute(select(PipelineJob.state,func.count()).group_by(PipelineJob.state)).all())
        sources=list(db.scalars(select(Source).where(Source.enabled.is_(True))))
        eligible=0
        for source in sources:
            policy=db.scalar(select(SourcePolicyReview).where(SourcePolicyReview.source_id==source.id).order_by(SourcePolicyReview.created_at.desc()).limit(1))
            eligible+=bool(review_is_current(policy,now) and source.access_status=='reviewed')
        priority=case((PipelineJob.state=='failed',0),(PipelineJob.state=='pending',1),(PipelineJob.state=='queued',2),else_=3)
        jobs=[JobRead.model_validate(job,from_attributes=True) for job in db.scalars(select(PipelineJob).order_by(priority,PipelineJob.created_at.desc()).limit(20))]
        reviews=[]
        for source in db.scalars(select(Source).order_by(Source.slug)):
            policy=db.scalar(select(SourcePolicyReview).where(SourcePolicyReview.source_id==source.id).order_by(SourcePolicyReview.created_at.desc()).limit(1))
            if source.enabled or policy is not None:
                reviews.append(SourceReviewRead(slug=source.slug,enabled=source.enabled,expires_at=policy.expires_at if policy else None,access_status=source.access_status))
        problems=[CollectionIssueRead(source_slug=slug,status=run.status,code=run.code,occurred_at=run.finished_at)
            for run,slug in db.execute(select(IngestionRun,Source.slug).join(Source,Source.id==IngestionRun.source_id)
                .where(IngestionRun.status.in_(['error','blocked','deferred'])).order_by(IngestionRun.finished_at.desc()).limit(10))]
        return PipelineRead(counts=counts,enabled_sources=len(sources),eligible_sources=eligible,jobs=jobs,source_reviews=reviews,collection_issues=problems)


@router.post('/pipeline/{identifier}/retry',response_model=JobRead)
def retry_job(identifier:UUID,body:RejectInput,principal:Principal=Depends(authenticate))->JobRead:
    if not body.reason.strip():raise HTTPException(422,'Reason must not be blank')
    with Session(engine) as db,db.begin():
        job=db.get(PipelineJob,identifier,with_for_update=True)
        if job is None:raise HTTPException(404,'Job not found')
        if job.state!='failed':raise HTTPException(409,'Only failed jobs can be retried')
        previous=job.attempts;job.state='pending';job.attempts=0;job.available_at=datetime.now(timezone.utc);job.lease_until=None;job.last_error=None
        db.add(PipelineAttempt(job_id=job.id,status='retried',code='editor_retry',details={'actor':principal.actor,'reason':body.reason.strip(),'previous_attempts':previous}))
        db.add(AuditEntry(entity_type='pipeline_job',entity_id=job.id,action='retried',actor=principal.actor,details={'reason':body.reason.strip()}))
        return JobRead.model_validate(job,from_attributes=True)
