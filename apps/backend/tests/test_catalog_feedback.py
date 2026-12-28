from datetime import datetime, timedelta, timezone
from uuid import uuid4

import pytest
from pydantic import ValidationError

from app.catalog_feedback import FeedbackInput, collection_status


def test_feedback_requires_a_place_or_an_explanation():
    identifier = uuid4()
    assert FeedbackInput(id=identifier, kind="free_place", venue="  Библиотека  ").venue == "Библиотека"
    assert FeedbackInput(id=identifier, kind="free_search", message="Мало лекций").venue is None
    with pytest.raises(ValidationError):
        FeedbackInput(id=identifier, kind="free_place", venue="  ")
    with pytest.raises(ValidationError):
        FeedbackInput(id=identifier, kind="free_search", message="  ")
    with pytest.raises(ValidationError):
        FeedbackInput(id=identifier, kind="free_search", message="а" * 801)


@pytest.mark.parametrize(("enabled", "result", "hours", "expected"), [
    (True, "unchanged", 24, "ok"),
    (True, "success", 40, "stale"),
    (True, "error", 2, "error"),
    (True, "blocked", 2, "blocked"),
    (True, "deferred", 1, "deferred"),
    (False, "blocked", 1, "disabled"),
    (True, None, None, "never"),
])
def test_monitor_status_tracks_the_latest_attempt(enabled, result, hours, expected):
    now = datetime(2026, 11, 11, tzinfo=timezone.utc)
    finished = now - timedelta(hours=hours) if hours is not None else None
    assert collection_status(enabled, result, finished, now) == expected
