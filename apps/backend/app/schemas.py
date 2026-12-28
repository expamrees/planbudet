"""Strict normalized candidates; these schemas do not authorize publication."""
from datetime import date, datetime
from decimal import Decimal
from typing import Literal
from zoneinfo import ZoneInfo

from pydantic import BaseModel, ConfigDict, Field, HttpUrl, field_validator, model_validator


class StrictModel(BaseModel):
    model_config = ConfigDict(extra="forbid")


class Price(StrictModel):
    kind: Literal["unknown", "free", "paid"]
    minimum: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    maximum: Decimal | None = Field(default=None, ge=0, max_digits=12, decimal_places=2)
    currency: Literal["RUB"] | None = None
    conditions: str | None = None

    @model_validator(mode="after")
    def check_price(self):
        if self.kind == "unknown":
            if any(v is not None for v in (self.minimum, self.maximum, self.currency)):
                raise ValueError("Unknown price must not imply free admission")
        elif self.kind == "free":
            if (self.minimum, self.maximum, self.currency) != (Decimal(0), Decimal(0), "RUB"):
                raise ValueError("Free requires explicit zero price and RUB")
        elif self.minimum is None or self.minimum <= 0 or self.currency != "RUB" or (self.maximum is not None and self.maximum < self.minimum):
            raise ValueError("Paid price requires a positive minimum and ordered range in RUB")
        return self


class SessionDraft(StrictModel):
    source_session_key: str = Field(min_length=1, max_length=200)
    starts_on: date
    ends_on: date | None = None
    starts_at: datetime | None = None
    ends_at: datetime | None = None
    timezone: Literal["Europe/Moscow"] = "Europe/Moscow"
    original_schedule: str = Field(min_length=1)
    city: str | None = None
    address: str | None = None
    price: Price

    @field_validator("starts_at", "ends_at")
    @classmethod
    def aware_times(cls, value):
        if value is not None and (value.tzinfo is None or value.utcoffset() is None):
            raise ValueError("Timestamp must include timezone")
        return value

    @model_validator(mode="after")
    def check_schedule(self):
        if self.ends_on and self.ends_on < self.starts_on:
            raise ValueError("Reversed date interval")
        zone = ZoneInfo(self.timezone)
        if self.starts_at and self.starts_at.astimezone(zone).date() != self.starts_on:
            raise ValueError("Start date differs in Moscow timezone")
        if self.ends_at:
            if not self.starts_at or self.ends_at < self.starts_at:
                raise ValueError("End requires a start and an ordered time interval")
            if self.ends_at.astimezone(zone).date() != (self.ends_on or self.starts_on):
                raise ValueError("End date differs in Moscow timezone")
        return self


class EventDraft(StrictModel):
    schema_version: Literal[1] = 1
    title: str = Field(min_length=1, max_length=500)
    description: str | None = None
    source_url: HttpUrl
    sessions: list[SessionDraft] = Field(min_length=1)
    missing_reasons: dict[str, str] = Field(default_factory=dict)

    @field_validator("title")
    @classmethod
    def meaningful_title(cls, value):
        if not value.strip():
            raise ValueError("Empty title")
        return value

    @model_validator(mode="after")
    def distinct_sessions(self):
        keys = [item.source_session_key for item in self.sessions]
        if len(set(keys)) != len(keys):
            raise ValueError("Duplicate session keys; do not merge sessions automatically")
        for index, session in enumerate(self.sessions):
            for name in ("city", "address"):
                if not getattr(session, name) and not self.missing_reasons.get(f"sessions.{index}.{name}", "").strip():
                    raise ValueError(f"Missing reason for sessions.{index}.{name}")
            if session.price.kind == "unknown" and not self.missing_reasons.get(f"sessions.{index}.price", "").strip():
                raise ValueError(f"Missing reason for sessions.{index}.price")
        return self
