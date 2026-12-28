from uuid import UUID
from typing import Literal
from fastapi import APIRouter
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine
from app.models import Source
from app.schemas import StrictModel

router = APIRouter(prefix="/sources", tags=["sources"])


class SourceRead(StrictModel):
    id: UUID
    slug: str
    name: str
    submitted_url: str
    fetch_url: str
    kind: Literal["primary_candidate", "secondary", "social"]
    scope: Literal["spb_candidate", "mixed", "excluded"]
    access_status: Literal["pending", "readable", "unavailable", "captcha", "reviewed"]
    enabled: bool
    robots_status: Literal["pending", "allowed", "denied"]
    terms_status: Literal["pending", "allowed", "denied"]
    notes: str


@router.get("", response_model=list[SourceRead])
def list_sources() -> list[SourceRead]:
    with Session(engine) as session:
        return [SourceRead.model_validate(row, from_attributes=True)
                for row in session.scalars(select(Source).order_by(Source.slug))]
