import os
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from pydantic import SecretStr

from app import analytics, editor
from app.main import app


@pytest.mark.skipif(os.environ.get("RUN_DATABASE_TESTS") != "1", reason="Requires isolated PostgreSQL")
def test_analytics_is_private_deduplicates_and_attributes_the_first_view(monkeypatch):
    monkeypatch.setattr(editor.settings, "editor_access_token", SecretStr("e" * 40))
    monkeypatch.setattr(analytics, "enforce_rate_limit", lambda _: None)
    client = TestClient(app)
    endpoint = "/editor/analytics?days=1"
    headers = {"Authorization": "Bearer " + "e" * 40}
    assert client.get(endpoint).status_code == 401
    action = {
        "id": str(uuid4()), "visit_id": str(uuid4()), "kind": "view", "area": "home",
        "device": "mobile", "source": "vk", "medium": "social", "campaign": "test", "page": "/",
    }
    assert client.post("/analytics/actions", json=action).status_code == 204
    assert client.post("/analytics/actions", json=action).status_code == 204
    second = {**action, "id": str(uuid4()), "source": "telegram", "page": "/afisha", "area": "collection"}
    assert client.post("/analytics/actions", json=second).status_code == 204
    assert client.post("/analytics/actions", json={**action, "page": "/?secret=test"}).status_code == 422
    response = client.get(endpoint, headers=headers)
    assert response.status_code == 200, response.text
    result = response.json()
    assert (result["visits"], result["views"], result["clicks"]) == (1, 2, 0)
    assert result["acquisition"] == [{"label": "vk / social / test", "count": 1}]
    assert {row["label"] for row in result["pages"]} == {"/", "/afisha"}
