from __future__ import annotations

import asyncio
import contextlib
from contextlib import asynccontextmanager
from pathlib import Path

import httpx
from fastapi import FastAPI, Request
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import JSONResponse
from fastapi.staticfiles import StaticFiles

from agent_core.redaction import install_log_redaction
from backend.app.api import admin, agent, chat, owner, shop, voice
from backend.app.config import get_settings
from backend.app.db import create_pool
from backend.app.models.errors import ToolError
from backend.app.services.background import run_forever, summary_llm
from backend.app.services.commerce import run_forever as commerce_forever
from backend.app.services.limits import default_limiters


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.pool = await create_pool(settings.database_url) if settings.database_url else None
    client = httpx.AsyncClient()
    loop = None
    commerce_loop = None
    if app.state.pool is not None and settings.background_jobs:
        loop = asyncio.create_task(
            run_forever(app.state.pool.acquire, client, summary_llm(settings), settings)
        )
    if app.state.pool is not None and settings.commerce_jobs:
        commerce_loop = asyncio.create_task(
            commerce_forever(app.state.pool.acquire, client, settings)
        )
    yield
    if loop is not None:
        loop.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await loop
    if commerce_loop is not None:
        commerce_loop.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await commerce_loop
    await client.aclose()
    if app.state.pool is not None:
        await app.state.pool.close()


def create_app() -> FastAPI:
    install_log_redaction()  # S8: no phone, email or code reaches any log
    app = FastAPI(title="KothaBot backend", lifespan=lifespan)
    app.state.limiters = default_limiters(get_settings().rate_limits)

    @app.exception_handler(Exception)
    async def unexpected(_request: Request, _exc: Exception) -> JSONResponse:
        # Callers (the voice worker, the chat widget) always get the error shape they expect,
        # never an HTML page; details stay in the server log.
        err = ToolError("INTERNAL_ERROR")
        return JSONResponse(err.body().model_dump(), status_code=err.http_status)

    origins = [o.strip() for o in get_settings().cors_origins.split(",") if o.strip()]
    if origins:  # S14: only the shop's own pages may call us with the chat cookie
        app.add_middleware(
            CORSMiddleware,
            allow_origins=origins,
            allow_credentials=True,
            allow_methods=["GET", "POST", "PUT"],
            # Authorization carries a shop or staff Supabase token; the key makes checkout safe
            # to retry.
            allow_headers=["Content-Type", "Authorization", "Idempotency-Key"],
        )
    app.include_router(agent.router)
    app.include_router(chat.router)
    app.include_router(voice.router)
    app.include_router(admin.router)
    app.include_router(shop.router)
    app.include_router(owner.router)

    @app.get("/health")
    async def health(request: Request) -> JSONResponse:
        # The keep-alive ping (n8n cron) hits this; the query also keeps the free Supabase
        # project from pausing. A failure says only that, never why.
        pool = getattr(request.app.state, "pool", None)
        if pool is None:
            return JSONResponse({"status": "ok", "db": "not_configured"})
        try:
            async with pool.acquire() as conn:
                await conn.fetchval("select 1")
        except Exception:
            return JSONResponse({"status": "degraded", "db": "down"}, status_code=503)
        return JSONResponse({"status": "ok", "db": "ok"})

    # Developer test page for browser voice calls; the real customer page is built in M5.
    test_page = Path(__file__).resolve().parents[2] / "web" / "voice-test"
    if test_page.is_dir():
        app.mount("/voice-test", StaticFiles(directory=test_page, html=True), name="voice-test")

    return app


app = create_app()
