"""Postgres access. DATABASE_URL, e.g. postgresql://app:…@db:5432/app."""

import logging
import os
from contextlib import contextmanager
from pathlib import Path

import psycopg
from pgvector.psycopg import register_vector
from psycopg.rows import dict_row
from psycopg_pool import ConnectionPool

log = logging.getLogger(__name__)

URL = os.environ.get("DATABASE_URL", "postgresql:///usneseni")
MIGRATIONS = Path(__file__).resolve().parents[2] / "migrations"

_pool: ConnectionPool | None = None


def _configure(conn: psycopg.Connection) -> None:
    """Vectors, and the portal's time zone: a timestamptz is read as local time and its day is the
    day people know, although the database server runs in UTC (docker-compose)."""
    from .spolecne import cas
    register_vector(conn)
    with conn.transaction():             # committed, so a later rollback doesn't undo it
        conn.execute("SELECT set_config('TimeZone', %s, false)", (cas.pasmo().key,))


MIGRATE_LOCK = 7230041         # any fixed number: the portal's own among the database's advisory locks


def migrate() -> None:
    """Bring the schema up to date. The web, `bootstrap` and every job call it, so two processes can
    meet here after an update: the second waits on the lock and then finds everything done."""
    with psycopg.connect(URL, autocommit=True) as conn:
        conn.add_notice_handler(lambda d: log.warning("migrace: %s", d.message_primary) if d.severity_nonlocalized == "WARNING" else None)
        conn.execute("SELECT pg_advisory_lock(%s)", (MIGRATE_LOCK,))        # goes with the connection
        conn.execute("CREATE EXTENSION IF NOT EXISTS vector")
        conn.execute("CREATE TABLE IF NOT EXISTS schema_migrations (name text PRIMARY KEY)")
        done = {r[0] for r in conn.execute("SELECT name FROM schema_migrations")}
        for f in sorted(MIGRATIONS.glob("*.sql")):
            if f.name not in done:
                with conn.transaction():
                    conn.execute(f.read_text())
                    conn.execute("INSERT INTO schema_migrations VALUES (%s)", (f.name,))


def pool() -> ConnectionPool:
    global _pool
    if _pool is None:
        # a page waits 5 s for the database, not 30 (petka.web.app then says 503), and a connection the
        # database has closed meanwhile is replaced before it is used; without giving up a lost one soon
        # the pool would try again only after minutes when the database is back
        _pool = ConnectionPool(URL, min_size=1, max_size=8, configure=_configure, timeout=5, reconnect_timeout=15,
                               check=ConnectionPool.check_connection,
                               kwargs={"row_factory": dict_row, "connect_timeout": 3}, open=True)
    return _pool


def close() -> None:
    """At the web's end: an open pool would hold the process for another 20 s."""
    global _pool
    if _pool is not None:
        _pool.close()
        _pool = None


@contextmanager
def connect(**kw):
    """A single connection outside the pool (jobs)."""
    with psycopg.connect(URL, row_factory=dict_row, **kw) as conn:
        _configure(conn)
        yield conn
