from datetime import date, datetime
from typing import Literal
from uuid import UUID
from pydantic import Field
from app.schemas import Price, StrictModel


class Quote(StrictModel):
    selector: str = Field(min_length=1, max_length=1000)
    quote: str = Field(min_length=1, max_length=1000)


class Selection(StrictModel):
    # Required nullable fields are compatible with strict structured output.
    price: Quote | None
    city: Quote | None
    address: Quote | None


class PartialSession(StrictModel):
    source_session_key: str
    original_schedule: str | None
    starts_on: date | None = None
    ends_on: date | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    timezone: Literal["Europe/Moscow"] = "Europe/Moscow"
    city: str | None = None
    address: str | None = None
    price: Price = Field(default_factory=lambda:Price(kind="unknown"))


class Proposal(StrictModel):
    schema_version: Literal[2] = 2
    title: str
    source_url: str
    sessions: list[PartialSession] = Field(min_length=1)
    missing_reasons: dict[str,str] = Field(default_factory=dict)


class Issue(StrictModel):
    code: str
    field_path: str


class Fact(StrictModel):
    field_path: str
    locator: str
    excerpt: str


class NormalizationResult(StrictModel):
    run_id: UUID
    candidate_id: UUID
    validation_id: UUID
    passed: bool
    issues: list[Issue]
    reused: bool = False
