from __future__ import annotations

from contextlib import asynccontextmanager

from fastapi import FastAPI

from backend.app.api import agent, chat
from backend.app.config import get_settings
from backend.app.db import create_pool


@asynccontextmanager
async def lifespan(app: FastAPI):
    settings = get_settings()
    app.state.pool = await create_pool(settings.database_url) if settings.database_url else None
    yield
    if app.state.pool is not None:
        await app.state.pool.close()


def create_app() -> FastAPI:
    app = FastAPI(title="KothaBot backend", lifespan=lifespan)
    app.include_router(agent.router)
    app.include_router(chat.router)

    @app.get("/health")
    async def health() -> dict[str, str]:
        # M4 extends this with a small Supabase query so the keep-alive ping also wakes the
        # database.
        return {"status": "ok"}

    return app


app = create_app()
