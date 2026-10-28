"""Database fixtures: a throwaway Postgres with the Supabase pieces the migrations rely on.

TEST_DATABASE_URL points at an empty database; if unset, an embedded server (pgserver, which
ships pgvector) is started in a temp dir. No test ever touches the real Supabase project.
"""

from __future__ import annotations

import os
from datetime import UTC, datetime
from pathlib import Path

import psycopg
import pytest
from migrate import apply_migrations
from seed import load_seed
from seed_data import build_seed

ROOT = Path(__file__).resolve().parents[2]
BOOTSTRAP = ROOT / "supabase" / "ci" / "bootstrap.sql"


@pytest.fixture(scope="session")
def db_url(tmp_path_factory):
    url = os.environ.get("TEST_DATABASE_URL")
    if url:
        yield url
        return
    import pgserver

    server = pgserver.get_server(tmp_path_factory.mktemp("pgdata"), cleanup_mode="stop")
    yield server.get_uri()
    server.cleanup()


@pytest.fixture(scope="session")
def migrated_db(db_url):
    """Bootstrap + migrations + seed, applied once per test session."""
    with psycopg.connect(db_url, autocommit=True) as conn:
        conn.execute(BOOTSTRAP.read_text(encoding="utf-8"))
    with psycopg.connect(db_url) as conn:
        apply_migrations(conn)
        load_seed(conn, build_seed(datetime.now(UTC)))
    return db_url


@pytest.fixture
def conn(migrated_db):
    """A connection whose work is rolled back at the end of each test."""
    with psycopg.connect(migrated_db) as c:
        yield c
        c.rollback()
