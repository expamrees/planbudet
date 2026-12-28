from datetime import datetime
from typing import Literal
from zoneinfo import ZoneInfo

from fastapi import APIRouter
from fastapi.responses import JSONResponse
from pydantic import BaseModel
from redis import Redis
from sqlalchemy import text

from app.config import settings
from app.db import engine

router = APIRouter(prefix="/health", tags=["health"])


class Health(BaseModel):
    status: Literal["ok", "unavailable"]
    timestamp: datetime
    checks: dict[str, bool]


def check_database() -> bool:
    with engine.connect() as connection:
        connection.execute(text("SELECT 1"))
    return True


def check_redis() -> bool:
    with Redis.from_url(settings.redis_url, socket_connect_timeout=2, socket_timeout=2) as client:
        return bool(client.ping())


@router.get("/live", response_model=Health)
def live() -> Health:
    return Health(status="ok", timestamp=datetime.now(ZoneInfo("Europe/Moscow")), checks={})


@router.get("/ready", response_model=Health, responses={503: {"model": Health}})
def ready():
    checks = {}
    for name, probe in (("postgres", check_database), ("redis", check_redis)):
        try:
            checks[name] = probe()
        except Exception:
            # Public responses must never expose credentials or connection errors.
            checks[name] = False
    result = Health(status="ok" if all(checks.values()) else "unavailable",
                    timestamp=datetime.now(ZoneInfo("Europe/Moscow")), checks=checks)
    return JSONResponse(status_code=200 if result.status == "ok" else 503,
                        content=result.model_dump(mode="json"))
