"""The tests' database is their own: the schema `petka_test` of the local database (or
TEST_DATABASE_URL), emptied and migrated once per run, so tests never touch the data a dev server
shows. An empty database with pgvector available is enough. Without a database the pool fails at once instead of waiting 30 s per query, so the
pages that fall back don't make the suite take minutes; tests that need the database skip
themselves ("no local database"). A TEST_DATABASE_URL that doesn't answer is an error, so CI can't
pass with those tests silently skipped."""

import os
from pathlib import Path
from urllib.parse import quote

# the suite checks the original portal's behaviour: its configuration, whatever config/portal.yaml says
os.environ["PETKA_CONFIG"] = str(Path(__file__).resolve().parents[1] / "config" / "priklady" / "pardubice-mo5.yaml")

# and its reviewed data, read in place
os.environ["DATA_DIR"] = str(Path(__file__).resolve().parents[1] / "priklady" / "pardubice")

SCHEMA = "petka_test"
_base = os.environ.get("TEST_DATABASE_URL") or os.environ.get("DATABASE_URL", "postgresql:///usneseni")
# every connection of the run (pool, jobs, migrations) reads petka.db.URL: set before importing it
os.environ["DATABASE_URL"] = _base + ("&" if "?" in _base else "?") + "options=" + quote(f"-csearch_path={SCHEMA},public")

import psycopg  # noqa: E402
import pytest  # noqa: E402

from petka import db  # noqa: E402


@pytest.fixture(autouse=True)
def _behy_stranou(tmp_path, monkeypatch):
    """Logs and progress of the tasks the tests run, and backups, never into the reviewed data."""
    from petka import zaloha
    from petka.beh import zivot
    monkeypatch.setattr(zivot, "SLOZKA", tmp_path / "behy")
    monkeypatch.setattr(zaloha, "SLOZKA", tmp_path / "zalohy")


def _reachable() -> bool:
    try:
        psycopg.connect(_base, connect_timeout=2).close()
        return True
    except Exception:
        return False


@pytest.fixture(autouse=True, scope="session")
def _own_database():
    if _reachable():
        with psycopg.connect(_base, autocommit=True) as conn:
            # in public, as in production: the migrations would put them into the tests' schema, but
            # f_unaccent (001_init.sql) names public.unaccent
            conn.execute(f"DROP SCHEMA IF EXISTS {SCHEMA} CASCADE")
            for ext in ("vector", "unaccent", "pg_trgm"):
                conn.execute(f"CREATE EXTENSION IF NOT EXISTS {ext} SCHEMA public")
            conn.execute(f"CREATE SCHEMA {SCHEMA}")
        db.migrate()
        yield
        if db._pool is not None:
            db._pool.close()          # or the interpreter waits 20 s for its threads at exit
        return
    if os.environ.get("TEST_DATABASE_URL"):
        pytest.exit("TEST_DATABASE_URL is set but the database doesn't answer", returncode=1)

    def unavailable():
        raise psycopg.OperationalError("no database (tests)")
    original, db.pool = db.pool, unavailable
    yield
    db.pool = original
