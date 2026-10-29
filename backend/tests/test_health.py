from contextlib import asynccontextmanager

import httpx

from backend.app.main import create_app


async def get_health(pool):
    app = create_app()
    if pool is not None:
        app.state.pool = pool
    transport = httpx.ASGITransport(app=app)
    async with httpx.AsyncClient(transport=transport, base_url="https://test") as c:
        return await c.get("/health")


class Pool:
    def __init__(self, conn):
        self.conn = conn

    @asynccontextmanager
    async def acquire(self):
        yield self.conn


class DeadConn:
    async def fetchval(self, _sql):
        raise ConnectionError("db password is hunter2")


async def test_health_without_a_database():
    r = await get_health(None)
    assert (r.status_code, r.json()) == (200, {"status": "ok", "db": "not_configured"})


async def test_health_queries_the_database(aconn):
    r = await get_health(Pool(aconn))
    assert (r.status_code, r.json()) == (200, {"status": "ok", "db": "ok"})


async def test_health_reports_a_dead_database_without_details():
    r = await get_health(Pool(DeadConn()))
    assert r.status_code == 503
    assert r.json() == {"status": "degraded", "db": "down"}
    assert "hunter2" not in r.text
