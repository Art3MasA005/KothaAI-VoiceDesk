"""asyncpg pool and the per-request connection dependency."""

from __future__ import annotations

import json
from collections.abc import AsyncIterator, Callable
from contextlib import AbstractAsyncContextManager

import asyncpg
from fastapi import Request

# Opens a short-lived connection. Streaming responses use this instead of get_conn, so a chat
# holds a connection only while it touches the database, not while the LLM is talking.
ConnFactory = Callable[[], AbstractAsyncContextManager[asyncpg.Connection]]


async def init_connection(conn: asyncpg.Connection) -> None:
    for pg_type in ("json", "jsonb"):
        await conn.set_type_codec(
            pg_type, encoder=json.dumps, decoder=json.loads, schema="pg_catalog"
        )


async def create_pool(dsn: str) -> asyncpg.Pool:
    return await asyncpg.create_pool(dsn, min_size=1, max_size=5, init=init_connection)


async def get_conn(request: Request) -> AsyncIterator[asyncpg.Connection]:
    async with request.app.state.pool.acquire() as conn:
        yield conn


def get_conn_factory(request: Request) -> ConnFactory:
    return request.app.state.pool.acquire
