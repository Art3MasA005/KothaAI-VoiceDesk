"""Real independent transactions: retries serialize and the last unit cannot be oversold.

These tests commit, unlike most endpoint tests, so use their own throwaway database.
"""

import asyncio
import uuid
from datetime import UTC, datetime

import asyncpg
import psycopg
import pytest
from migrate import apply_migrations
from seed import load_seed
from seed_data import build_seed

from backend.app.adapters.mock import MockShopAdapter
from backend.app.db import init_connection
from backend.app.models.errors import ToolError
from backend.app.models.shop import CheckoutRequest, ProfileRequest, ShopUser
from backend.app.services.shop import place_order, save_profile


@pytest.fixture(scope="module")
def shop_db(tmp_path_factory):
    import pgserver
    from conftest import BOOTSTRAP

    server = pgserver.get_server(tmp_path_factory.mktemp("shop-races"), cleanup_mode="stop")
    try:
        with psycopg.connect(server.get_uri(), autocommit=True) as conn:
            conn.execute(BOOTSTRAP.read_text(encoding="utf-8"))
        with psycopg.connect(server.get_uri()) as conn:
            apply_migrations(conn)
            load_seed(conn, build_seed(datetime.now(UTC)))
        yield server.get_uri()
    finally:
        server.cleanup()


@pytest.fixture
async def pool(shop_db):
    pool = await asyncpg.create_pool(shop_db, min_size=2, max_size=4, init=init_connection)
    yield pool
    await pool.close()


async def customer(pool, phone):
    user = ShopUser(id=uuid.uuid4(), email="race@example.test")
    async with pool.acquire() as conn:
        await save_profile(
            conn, user, ProfileRequest(name="Test Customer", phone=phone, city="Dhaka")
        )
    return user


async def place(pool, user, pid, key):
    async with pool.acquire() as conn:
        return await place_order(
            conn,
            MockShopAdapter(conn),
            user,
            CheckoutRequest(
                items=[{"product_id": pid, "qty": 1}],
                address="House 1, Road 2, Dhaka",
                payment_method="cod",
            ),
            key,
        )


async def test_concurrent_retry_returns_the_same_order(pool):
    user = await customer(pool, "01911111111")
    async with pool.acquire() as conn:
        before = await conn.fetchval("select stock from products where id = 1")
    key = str(uuid.uuid4())
    first, second = await asyncio.gather(place(pool, user, 1, key), place(pool, user, 1, key))
    assert first.order.id == second.order.id
    assert sorted([first.already_placed, second.already_placed]) == [False, True]
    async with pool.acquire() as conn:
        assert await conn.fetchval("select stock from products where id = 1") == before - 1


async def test_two_customers_cannot_buy_the_last_unit(pool):
    alice = await customer(pool, "01911111112")
    bob = await customer(pool, "01911111113")
    async with pool.acquire() as conn:
        await conn.execute("update products set stock = 1 where id = 2")
    results = await asyncio.gather(
        place(pool, alice, 2, str(uuid.uuid4())),
        place(pool, bob, 2, str(uuid.uuid4())),
        return_exceptions=True,
    )
    errors = [r for r in results if isinstance(r, Exception)]
    assert len(errors) == 1 and isinstance(errors[0], ToolError)
    assert errors[0].code == "OUT_OF_STOCK"
    async with pool.acquire() as conn:
        assert await conn.fetchval("select stock from products where id = 2") == 0


async def test_two_accounts_cannot_claim_the_same_phone(pool):
    async def claim():
        async with pool.acquire() as conn:
            return await save_profile(
                conn,
                ShopUser(id=uuid.uuid4(), email="race@example.test"),
                ProfileRequest(name="Test Customer", phone="01911111114", city="Dhaka"),
            )

    results = await asyncio.gather(claim(), claim(), return_exceptions=True)
    errors = [r for r in results if isinstance(r, Exception)]
    assert len(errors) == 1 and isinstance(errors[0], ToolError)
    assert errors[0].code == "PHONE_IN_USE"
