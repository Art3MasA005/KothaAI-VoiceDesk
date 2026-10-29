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
from agent_helpers import TEST_SECRET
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


@pytest.fixture
async def aconn(migrated_db):
    """An asyncpg connection inside a transaction that is rolled back after the test.

    Services open their own transactions; on this connection those become savepoints.
    """
    import asyncpg

    from backend.app.db import init_connection

    connection = await asyncpg.connect(migrated_db)
    await init_connection(connection)
    tx = connection.transaction()
    await tx.start()
    yield connection
    await tx.rollback()
    await connection.close()


@pytest.fixture
def factory(aconn):
    """A connection factory that hands out the rolled-back test connection, like the app's pool."""
    from contextlib import asynccontextmanager

    @asynccontextmanager
    async def same():
        yield aconn

    return same


class OtpOutbox:
    """Records codes the backend 'sends', instead of emailing anyone."""

    def __init__(self):
        self.sent: list[dict] = []
        self.fail = False

    async def send(self, *, email, order_id, code):
        from backend.app.services.otp_delivery import OtpDeliveryError

        if self.fail:
            raise OtpDeliveryError("test failure")
        self.sent.append({"email": email, "order_id": order_id, "code": code})


@pytest.fixture(autouse=True)
def otp_outbox(monkeypatch):
    from backend.app.config import Settings
    from backend.app.services import otp

    outbox = OtpOutbox()
    settings = Settings(_env_file=None, otp_secret="test-otp-secret", otp_delivery="test")
    monkeypatch.setattr(otp, "_settings", lambda: settings)
    monkeypatch.setattr(otp, "_sender", lambda _settings: outbox)
    outbox.settings = settings
    return outbox


class TrigramEmbedder:
    """Deterministic, offline: hashed character trigrams. Similar wording -> similar vectors."""

    async def embed(self, texts):
        import hashlib
        import math

        out = []
        for text in texts:
            vec = [0.0] * 1024
            t = f"  {text.lower()}  "
            for i in range(len(t) - 2):
                h = int(hashlib.md5(t[i : i + 3].encode()).hexdigest(), 16)
                vec[h % 1024] += 1.0
            norm = math.sqrt(sum(x * x for x in vec)) or 1.0
            out.append([x / norm for x in vec])
        return out


@pytest.fixture(autouse=True)
def kb_embedder(monkeypatch):
    from backend.app.config import Settings
    from backend.app.services import kb

    embedder = TrigramEmbedder()
    settings = Settings(_env_file=None, kb_min_score=0.3)
    monkeypatch.setattr(kb, "_settings", lambda: settings)
    monkeypatch.setattr(kb, "_embedder", lambda _s: embedder)
    return embedder


@pytest.fixture
def llm():
    """The scripted LLM the chat endpoint uses in tests; set `llm.rounds` per test."""
    from fakes import ScriptedLLM

    return ScriptedLLM()


@pytest.fixture
async def client(aconn, llm):
    """The real app, wired to the rolled-back test connection and test-only settings."""
    from contextlib import asynccontextmanager

    import httpx

    from backend.app.api.chat import get_llm
    from backend.app.config import Settings, get_settings
    from backend.app.db import get_conn, get_conn_factory
    from backend.app.main import create_app
    from backend.app.services.limits import default_limiters

    app = create_app()
    app.state.limiters = default_limiters()  # production limits, whatever .env says

    async def _conn():
        yield aconn

    @asynccontextmanager
    async def _same_conn():
        yield aconn

    app.dependency_overrides[get_conn] = _conn
    app.dependency_overrides[get_conn_factory] = lambda: _same_conn
    app.dependency_overrides[get_llm] = lambda: llm
    # _env_file=None: tests never read the developer's .env.
    app.dependency_overrides[get_settings] = lambda: Settings(
        _env_file=None, agent_shared_secret=TEST_SECRET
    )
    transport = httpx.ASGITransport(app=app)
    # https: the chat cookie is Secure, so a plain-http client would never send it back.
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as c:
        c.app = app  # lets a test override one more dependency
        yield c
