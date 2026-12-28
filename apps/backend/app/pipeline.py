"""Transactional outbox. Redis delivers notifications; PostgreSQL owns jobs."""
from datetime import datetime,timedelta,timezone
from uuid import UUID
from sqlalchemy import and_,or_,select
from sqlalchemy.orm import Session
from app.db import engine
from app.models import PipelineAttempt,PipelineJob
from app.normalization.service import normalize_snapshot

MAX_ATTEMPTS=5


def dispatch(send,limit=20,now=None):
    now=now or datetime.now(timezone.utc)
    identifiers=[]
    # Claims are committed before messaging. An interrupted dispatcher leaves an
    # expiring lease; another tick safely retries the same durable job.
    with Session(engine) as db,db.begin():
        rows=db.scalars(select(PipelineJob).where(or_(
            and_(PipelineJob.state=='pending',PipelineJob.available_at<=now),
            and_(PipelineJob.state=='queued',PipelineJob.lease_until<=now)))
            .order_by(PipelineJob.created_at).limit(limit).with_for_update(skip_locked=True))
        for job in rows:
            if job.attempts>=MAX_ATTEMPTS:
                job.state='failed';job.last_error='delivery_attempt_limit'
                db.add(PipelineAttempt(job_id=job.id,status='error',code=job.last_error,details={}))
                continue
            recovered=job.state=='queued'
            job.state='queued';job.attempts+=1;job.lease_until=now+timedelta(minutes=5)
            job.last_error=None;identifiers.append(job.id)
            db.add(PipelineAttempt(job_id=job.id,status='recovered' if recovered else 'queued',
                                   code='lease_expired' if recovered else 'dispatch',details={'attempt':job.attempts}))
    delivered=0
    for identifier in identifiers:
        try:send(str(identifier));delivered+=1
        except Exception:
            with Session(engine) as db,db.begin():
                job=db.get(PipelineJob,identifier,with_for_update=True)
                if job.state=='done':continue
                job.state='failed' if job.attempts>=MAX_ATTEMPTS else 'pending'
                job.available_at=now+timedelta(seconds=60);job.lease_until=None;job.last_error='broker_unavailable'
                db.add(PipelineAttempt(job_id=job.id,status='error',code=job.last_error,details={}))
    return {'claimed':len(identifiers),'delivered':delivered}


def process(identifier:UUID):
    with Session(engine) as db,db.begin():
        job=db.get(PipelineJob,identifier,with_for_update=True)
        if job is None:return {'state':'missing'}
        if job.state!='queued':return {'state':job.state}
        try:
            results=normalize_snapshot(job.snapshot_id)
        except Exception:
            job.state='failed' if job.attempts>=MAX_ATTEMPTS else 'pending'
            job.available_at=datetime.now(timezone.utc)+timedelta(seconds=min(900,60*2**max(job.attempts-1,0)))
            job.lease_until=None;job.last_error='normalization_error'
            db.add(PipelineAttempt(job_id=job.id,status='error',code=job.last_error,details={}))
            return {'state':job.state,'code':job.last_error}
        job.state='done';job.lease_until=None;job.last_error=None
        details={'processed':len(results),'passed':sum(r.passed for r in results),'reused':sum(r.reused for r in results)}
        db.add(PipelineAttempt(job_id=job.id,status='success',code='moderation_ready',details=details))
        return {'state':'done',**details}
