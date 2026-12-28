"""Explicit, idempotent registry import. No network or ingestion side effects."""
import json
from pathlib import Path
from typing import Literal
from urllib.parse import urldefrag,urlsplit
from uuid import NAMESPACE_URL, uuid5

from pydantic import Field, HttpUrl, model_validator
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.db import engine
from app.models import AuditEntry, Source
from app.schemas import StrictModel


class SourceSpec(StrictModel):
    slug: str = Field(pattern=r"^[a-z0-9-]+$", max_length=80)
    name: str = Field(min_length=1)
    submitted_url: HttpUrl
    fetch_url: HttpUrl
    kind: Literal["primary_candidate", "secondary", "social"]
    scope: Literal["spb_candidate", "mixed", "excluded"]
    access_status: Literal["pending", "readable", "unavailable", "captcha"]
    notes: str
    reviewed_fetch_reason: str | None = Field(default=None,min_length=20)

    @model_validator(mode="after")
    def preserve_submitted_location(self):
        if urldefrag(str(self.submitted_url))[0] != str(self.fetch_url):
            original,target=urlsplit(str(self.submitted_url)),urlsplit(str(self.fetch_url))
            if (not self.reviewed_fetch_reason or target.scheme!='https' or target.query or target.fragment
                    or target.username or target.password or target.port not in {None,443}
                    or target.hostname.removeprefix('www.')!=original.hostname.removeprefix('www.')):
                raise ValueError("Alternate fetch URL requires explicit same-site review")
        return self


def load_registry() -> list[SourceSpec]:
    data = json.loads(Path(__file__).with_name("data").joinpath("sources.json").read_text(encoding="utf-8"))
    specs = [SourceSpec.model_validate(row) for row in data]
    for field in ("slug", "submitted_url"):
        if len({str(getattr(row, field)) for row in specs}) != len(specs):
            raise ValueError(f"Duplicate registry {field}")
    return specs


def import_registry() -> int:
    inserted = 0
    with Session(engine) as session, session.begin():
        for spec in load_registry():
            identifier = uuid5(NAMESPACE_URL, str(spec.submitted_url))
            if session.get(Source, identifier) is not None or session.scalar(select(Source.id).where(Source.slug == spec.slug)):
                continue  # Never override an operator's policy review or enable a source.
            values = spec.model_dump(mode="json")
            review_reason=values.pop('reviewed_fetch_reason',None)
            session.add(Source(id=identifier, **values, enabled=False,
                               robots_status="pending", terms_status="pending"))
            session.add(AuditEntry(entity_type="source", entity_id=identifier,
                                   action="registry_import", actor="registry-cli",
                                   details={"definition": values,"reviewed_fetch_reason":review_reason}))
            inserted += 1
    return inserted


if __name__ == "__main__":
    print(f"Imported {import_registry()} sources; collection remains disabled")
