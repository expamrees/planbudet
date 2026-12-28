import os
from urllib.parse import urlsplit

# Unit tests never require secrets or live dependencies.
os.environ.setdefault("DATABASE_URL", "postgresql+psycopg://test:test@localhost/test")
os.environ.setdefault("REDIS_URL", "redis://localhost:6379/15")
if os.environ.get("RUN_DATABASE_TESTS") == "1":
    database = urlsplit(os.environ["DATABASE_URL"]).path.lstrip("/")
    if not database.startswith("culture_test_"):
        raise RuntimeError("Database integration tests require an isolated culture_test_* database")
