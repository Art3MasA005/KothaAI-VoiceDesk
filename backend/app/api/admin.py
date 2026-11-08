"""/admin/v1: actions the admin panel takes on staff's behalf (PRD F6, F8, S11, S13).

The panel reads through Supabase with the user's own session, so RLS decides what each role
sees; only changes come through here. The caller must send their Supabase access token.
"""

from __future__ import annotations

from typing import Any
from uuid import UUID

import asyncpg
from fastapi import APIRouter, Body, Depends, Header
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from backend.app.config import Settings, get_settings
from backend.app.db import get_conn
from backend.app.models.admin import ApprovalDecided, ApprovalDecisionRequest
from backend.app.models.commerce import Offer, OfferRequest
from backend.app.models.errors import ToolError
from backend.app.services import approvals, offers
from backend.app.services.staff_auth import TokenVerifier, supabase_verifier
from backend.app.services.tools import get_shop

router = APIRouter(prefix="/admin/v1", tags=["admin"])


def get_token_verifier(settings: Settings = Depends(get_settings)) -> TokenVerifier:
    return supabase_verifier(settings)


def _bearer(authorization: str | None) -> str | None:
    if authorization and authorization.lower().startswith("bearer "):
        return authorization[7:].strip()
    return None


def _error(code: str) -> JSONResponse:
    err = ToolError(code)
    return JSONResponse(err.body().model_dump(), status_code=err.http_status)


@router.get("/offers", response_model=list[Offer])
async def list_offers(
    authorization: str | None = Header(None),
    verify: TokenVerifier = Depends(get_token_verifier),
    conn: asyncpg.Connection = Depends(get_conn),
):
    staff = await verify(_bearer(authorization))
    if staff is None:
        return _error("STAFF_UNAUTHORIZED")
    if staff.role != "admin":
        return _error("STAFF_FORBIDDEN")
    return await offers.active_offers(conn)


@router.post("/offers", response_model=Offer)
async def add_offer(
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    verify: TokenVerifier = Depends(get_token_verifier),
    conn: asyncpg.Connection = Depends(get_conn),
):
    staff = await verify(_bearer(authorization))
    if staff is None:
        return _error("STAFF_UNAUTHORIZED")
    if staff.role != "admin":
        return _error("STAFF_FORBIDDEN")
    try:
        req = OfferRequest.model_validate(payload)
        return await offers.create_offer(conn, req, f"admin:{staff.id}")
    except ValidationError:
        return _error("INVALID_INPUT")
    except ToolError as err:
        return _error(err.code)


@router.post("/offers/{offer_id}/stop", response_model=Offer)
async def end_offer(
    offer_id: str,
    authorization: str | None = Header(None),
    verify: TokenVerifier = Depends(get_token_verifier),
    conn: asyncpg.Connection = Depends(get_conn),
):
    staff = await verify(_bearer(authorization))
    if staff is None:
        return _error("STAFF_UNAUTHORIZED")
    if staff.role != "admin":
        return _error("STAFF_FORBIDDEN")
    try:
        return await offers.stop_offer(conn, UUID(offer_id), f"admin:{staff.id}")
    except ValueError:
        return _error("INVALID_INPUT")
    except ToolError as err:
        return _error(err.code)


@router.post("/approvals/{request_id}/decision", response_model=ApprovalDecided)
async def decide_approval(
    request_id: str,
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    verify: TokenVerifier = Depends(get_token_verifier),
    conn: asyncpg.Connection = Depends(get_conn),
):
    # Who first, then what: an outsider learns nothing about which inputs would be accepted.
    staff = await verify(_bearer(authorization))
    if staff is None:
        return _error("STAFF_UNAUTHORIZED")
    if staff.role != "admin":
        return _error("STAFF_FORBIDDEN")
    try:
        rid = UUID(request_id)
        req = ApprovalDecisionRequest.model_validate(payload if payload is not None else {})
    except (ValueError, ValidationError):
        return _error("INVALID_INPUT")
    try:
        return await approvals.decide(conn, get_shop(conn), staff, rid, req)
    except ToolError as err:
        return _error(err.code)
