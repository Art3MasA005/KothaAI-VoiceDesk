"""Signed n8n -> backend command ingress; owner identity is checked independently of HMAC."""

import json

import asyncpg
from fastapi import APIRouter, Depends, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from backend.app.config import Settings, get_settings
from backend.app.db import get_conn
from backend.app.models.commerce import OwnerUpdate
from backend.app.models.errors import ToolError
from backend.app.services import events, owner_commands

router = APIRouter(prefix="/integrations/v1", tags=["owner"])


def error(code):
    e = ToolError(code)
    return JSONResponse(e.body().model_dump(), status_code=e.http_status)


@router.post("/telegram")
async def telegram_command(
    request: Request,
    settings: Settings = Depends(get_settings),
    conn: asyncpg.Connection = Depends(get_conn),
):
    raw = await request.body()
    if len(raw) > 8192:
        return error("INVALID_INPUT")
    try:
        timestamp = int(request.headers.get("X-KothaBot-Timestamp", ""))
        signed = bool(settings.n8n_webhook_secret) and events.verify(
            settings.n8n_webhook_secret,
            timestamp,
            raw.decode(),
            request.headers.get("X-KothaBot-Signature", ""),
        )
    except (ValueError, UnicodeDecodeError):
        signed = False
    if not signed:
        return error("STAFF_UNAUTHORIZED")
    try:
        update = OwnerUpdate.model_validate(json.loads(raw))
    except (ValueError, ValidationError):
        return error("INVALID_INPUT")
    try:
        return await owner_commands.handle_update(conn, settings, update)
    except ToolError as exc:
        return error(exc.code)
