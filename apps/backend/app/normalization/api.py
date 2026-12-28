from datetime import datetime
from uuid import UUID
from typing import Literal
from fastapi import APIRouter,Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db import engine
from app.models import Candidate,NormalizationRun,ValidationRun
from app.schemas import StrictModel
from app.normalization.contracts import Issue,Proposal

router=APIRouter(prefix='/normalization',tags=['normalization'])


class CandidateRead(StrictModel):
    run_id:UUID
    candidate_id:UUID
    item_id:UUID
    created_at:datetime
    passed:bool
    issues:list[Issue]
    proposal:Proposal
    publication_state:Literal['unpublished']='unpublished'


@router.get('/candidates',response_model=list[CandidateRead])
def candidates(limit:int=Query(default=20,ge=1,le=100))->list[CandidateRead]:
    with Session(engine) as db:
        rows=db.execute(select(NormalizationRun,Candidate,ValidationRun)
            .join(Candidate,NormalizationRun.candidate_id==Candidate.id)
            .join(ValidationRun,NormalizationRun.validation_id==ValidationRun.id)
            .order_by(NormalizationRun.created_at.desc()).limit(limit))
        return [CandidateRead(run_id=run.id,candidate_id=candidate.id,item_id=run.item_id,
                              created_at=run.created_at,passed=validation.passed,
                              issues=validation.issues,proposal=candidate.payload) for run,candidate,validation in rows]
