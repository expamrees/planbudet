from datetime import datetime
from typing import Literal
from uuid import UUID
from fastapi import APIRouter, Query
from sqlalchemy import select
from sqlalchemy.orm import Session
from app.db import engine
from app.models import IngestionRun
from app.schemas import StrictModel

router=APIRouter(prefix='/ingestion',tags=['ingestion'])


class RunRead(StrictModel):
    id: UUID
    source_id: UUID
    snapshot_id: UUID | None
    started_at: datetime
    finished_at: datetime
    status: Literal['success','unchanged','blocked','deferred','error']
    code: str
    item_count: int
    task_id: str | None


@router.get('/runs',response_model=list[RunRead])
def runs(limit:int=Query(default=20,ge=1,le=100))->list[RunRead]:
    with Session(engine) as db:
        return [RunRead.model_validate(row,from_attributes=True) for row in db.scalars(
            select(IngestionRun).order_by(IngestionRun.created_at.desc()).limit(limit))]
