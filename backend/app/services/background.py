"""The background loop (M4): everything that happens after a conversation, off the live path.

One loop does three small jobs in order: close idle sessions, write summaries for finished ones,
deliver queued events to n8n. Each job is guarded on its own, so a failing LLM never stops event
delivery and an n8n outage never stops summaries. Work is claimed in the database, so running
this on two instances (or restarting mid-job) is safe.
"""

from __future__ import annotations

import asyncio
import logging
from datetime import timedelta

import httpx

from agent_core.llm import LLM, LLMConfig, OpenRouterLLM
from backend.app.config import Settings
from backend.app.db import ConnFactory
from backend.app.services.events import PATHS, deliver_due
from backend.app.services.postprocess import (
    close_idle_sessions,
    enrich_for_delivery,
    process_pending,
)

logger = logging.getLogger("kothabot.background")

TICK_SECONDS = 5.0


def summary_llm(settings: Settings) -> LLM | None:
    if not (settings.openrouter_base_url and settings.openrouter_api_key and settings.llm_model):
        return None
    return OpenRouterLLM(
        LLMConfig(
            base_url=settings.openrouter_base_url,
            api_key=settings.openrouter_api_key,
            model=settings.llm_model,
            temperature=0.0,
            max_tokens=400,
            reasoning=settings.llm_reasoning,
        )
    )


async def run_once(
    conn_factory: ConnFactory, client: httpx.AsyncClient, llm: LLM | None, settings: Settings
) -> None:
    async def close_idle() -> None:
        async with conn_factory() as conn:
            await close_idle_sessions(conn, timedelta(minutes=settings.session_idle_minutes))

    jobs = [close_idle()]
    if llm is not None:
        jobs.append(process_pending(conn_factory, llm, settings))
    event_types = tuple(
        event
        for event in PATHS
        if settings.commerce_jobs or event not in ("order.placed", "owner.reply", "order.decided")
    )
    jobs.append(
        deliver_due(
            conn_factory, client, settings, enrich=enrich_for_delivery, event_types=event_types
        )
    )
    for job in jobs:
        try:
            await job
        except Exception:
            logger.exception("background job failed")


async def run_forever(
    conn_factory: ConnFactory, client: httpx.AsyncClient, llm: LLM | None, settings: Settings
) -> None:
    while True:
        await run_once(conn_factory, client, llm, settings)
        await asyncio.sleep(TICK_SECONDS)
