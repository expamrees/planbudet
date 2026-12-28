import os
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost/test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")

import pytest
from fastapi.testclient import TestClient
from app.main import app
from app import health

client = TestClient(app)


def test_live_is_independent_of_dependencies():
    response = client.get("/health/live")
    assert response.status_code == 200
    assert response.json()["timestamp"].endswith("+03:00")


@pytest.mark.parametrize("database,redis,code", [(True, True, 200), (False, True, 503), (True, False, 503), (False, False, 503)])
def test_readiness(monkeypatch, database, redis, code):
    def database_probe():
        if not database:
            raise RuntimeError("secret-password")
        return True
    monkeypatch.setattr(health, "check_database", database_probe)
    monkeypatch.setattr(health, "check_redis", lambda: redis)
    response = client.get("/health/ready")
    assert response.status_code == code
    assert response.json()["checks"] == {"postgres": database, "redis": redis}
    assert "secret-password" not in response.text
