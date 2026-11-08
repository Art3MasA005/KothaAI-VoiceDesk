"""/shop/v1: the storefront's account and checkout endpoints (decisions.md, scope added).

The catalog is read straight from Supabase (public RLS policy); everything a customer writes
comes through here with their Supabase access token.
"""

from __future__ import annotations

import re
from typing import Any

import asyncpg
from fastapi import APIRouter, Body, Depends, Header, Request
from fastapi.responses import JSONResponse
from pydantic import ValidationError

from backend.app.config import Settings, get_settings
from backend.app.db import get_conn
from backend.app.models.commerce import CatalogProduct
from backend.app.models.errors import ToolError
from backend.app.models.shop import (
    CheckoutRequest,
    OrderPlaced,
    Profile,
    ProfileRequest,
    ShopOrder,
    ShopUser,
)
from backend.app.services import offers, shop
from backend.app.services.staff_auth import ShopVerifier, shop_verifier
from backend.app.services.tools import get_shop

router = APIRouter(prefix="/shop/v1", tags=["shop"])

CHECKOUT_KEY = re.compile(r"[A-Za-z0-9-]{8,64}")


@router.get("/catalog", response_model=list[CatalogProduct])
async def public_catalog(conn: asyncpg.Connection = Depends(get_conn)):
    return await offers.catalog(conn)


def get_shop_verifier(settings: Settings = Depends(get_settings)) -> ShopVerifier:
    return shop_verifier(settings)


def _error(code: str) -> JSONResponse:
    err = ToolError(code)
    return JSONResponse(err.body().model_dump(), status_code=err.http_status)


async def _user(authorization: str | None, verify: ShopVerifier) -> ShopUser | None:
    token = None
    if authorization and authorization.lower().startswith("bearer "):
        token = authorization[7:].strip()
    return await verify(token)


@router.get("/profile", response_model=Profile)
async def read_profile(
    authorization: str | None = Header(None),
    verify: ShopVerifier = Depends(get_shop_verifier),
    conn: asyncpg.Connection = Depends(get_conn),
):
    user = await _user(authorization, verify)
    if user is None:
        return _error("SIGN_IN_REQUIRED")
    profile = await shop.get_profile(conn, user)
    return profile if profile is not None else _error("PROFILE_REQUIRED")


@router.put("/profile", response_model=Profile)
async def write_profile(
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    verify: ShopVerifier = Depends(get_shop_verifier),
    conn: asyncpg.Connection = Depends(get_conn),
):
    user = await _user(authorization, verify)
    if user is None:
        return _error("SIGN_IN_REQUIRED")
    try:
        req = ProfileRequest.model_validate(payload if payload is not None else {})
    except ValidationError:
        return _error("INVALID_INPUT")
    try:
        return await shop.save_profile(conn, user, req)
    except ToolError as err:
        return _error(err.code)


@router.post("/orders", response_model=OrderPlaced)
async def checkout(
    request: Request,
    payload: Any = Body(None),
    authorization: str | None = Header(None),
    idempotency_key: str | None = Header(None),
    verify: ShopVerifier = Depends(get_shop_verifier),
    conn: asyncpg.Connection = Depends(get_conn),
):
    user = await _user(authorization, verify)
    if user is None:
        return _error("SIGN_IN_REQUIRED")
    if not request.app.state.limiters["checkout"].allow(str(user.id)):
        return _error("RATE_LIMITED")
    try:
        req = CheckoutRequest.model_validate(payload if payload is not None else {})
    except ValidationError:
        return _error("INVALID_INPUT")
    if idempotency_key is not None and not CHECKOUT_KEY.fullmatch(idempotency_key):
        return _error("INVALID_INPUT")
    try:
        return await shop.place_order(conn, get_shop(conn), user, req, idempotency_key)
    except ToolError as err:
        return _error(err.code)


@router.get("/orders", response_model=list[ShopOrder])
async def list_orders(
    authorization: str | None = Header(None),
    verify: ShopVerifier = Depends(get_shop_verifier),
    conn: asyncpg.Connection = Depends(get_conn),
):
    user = await _user(authorization, verify)
    if user is None:
        return _error("SIGN_IN_REQUIRED")
    return await shop.my_orders(conn, user)
