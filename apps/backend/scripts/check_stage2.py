"""Create an isolated test DB, exercise migrations/tests, always remove it.

Run inside backend image: python -m scripts.check_stage2
Never downgrade the actual application database.
"""
import os
import subprocess
import sys
from uuid import uuid4

from sqlalchemy import create_engine, text
from app.config import settings
from app.sources import load_registry


def main():
    registry_count=len(load_registry())
    database = "culture_test_" + uuid4().hex
    admin = create_engine(settings.database_url, isolation_level="AUTOCOMMIT")
    with admin.connect() as connection:
        connection.execute(text(f'CREATE DATABASE "{database}"'))
    url = admin.url.set(database=database)
    env = os.environ | {"DATABASE_URL":url.render_as_string(hide_password=False), "RUN_DATABASE_TESTS":"1"}
    def run(*args):
        subprocess.run(args, check=True, env=env)
    try:
        run("alembic", "upgrade", "head")
        run(sys.executable, "-m", "pytest", "-q", "-p", "no:cacheprovider")
        run("alembic", "check")
        run(sys.executable, "-m", "app.sources")
        run(sys.executable, "-m", "app.sources")
        run(sys.executable, "-c", "from fastapi.testclient import TestClient; from app.main import app; from app.sources import load_registry; r=TestClient(app).get('/sources'); assert r.status_code == 200; data=r.json(); assert len(data) == len(load_registry()); assert all(not s['enabled'] for s in data); print('Typed sources API: PASS')")
        test_engine = create_engine(url)
        with test_engine.connect() as connection:
            assert connection.scalar(text("SELECT count(*) FROM sources")) == registry_count
            assert connection.scalar(text("SELECT count(*) FROM sources WHERE enabled")) == 0
            assert connection.scalar(text("SELECT count(*) FROM events")) == 0
            assert connection.scalar(text("SELECT count(*) FROM publications")) == 0
            count = connection.scalar(text("SELECT count(*) FROM audit_entries"))
            assert count == 2*registry_count, count  # DB audit + explicit import audit per source, no duplicates on repeat.
        test_engine.dispose()
        if os.environ.get('CHECK_AI_CONCURRENCY')=='1':
            run(sys.executable,'-m','scripts.check_ai_concurrency')
        run("alembic", "downgrade", "0001")
        run("alembic", "upgrade", "head")
        run("alembic", "check")
        print("PostgreSQL checks through current migration head: PASS; no test events persisted")
    finally:
        with admin.connect() as connection:
            connection.execute(text(f'DROP DATABASE "{database}" WITH (FORCE)'))
        admin.dispose()


if __name__ == "__main__":
    main()
