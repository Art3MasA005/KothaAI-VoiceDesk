"""Real-model acceptance for a multi-item checkout and one-item edit (M5).

Spends OpenRouter credit. Uses a throwaway database, mock customer authentication, and
the real chat model/tools. Never calls production checkout or sends email/notifications.
Usage: python -X utf8 eval/storefront_smoke.py
"""

from __future__ import annotations

import asyncio
import json
import sys
import tempfile
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
for extra in (ROOT, ROOT / "supabase", ROOT / "supabase" / "seed"):
    sys.path.insert(0, str(extra))

import httpx  # noqa: E402
import pgserver  # noqa: E402
import psycopg  # noqa: E402
from migrate import apply_migrations  # noqa: E402
from seed import load_seed  # noqa: E402
from seed_data import build_seed  # noqa: E402

from agent_core.prompts import PROMPT_VERSION  # noqa: E402
from backend.app.api.shop import get_shop_verifier  # noqa: E402
from backend.app.config import get_settings  # noqa: E402
from backend.app.db import create_pool  # noqa: E402
from backend.app.main import create_app  # noqa: E402
from backend.app.models.shop import ShopUser  # noqa: E402


def events(response: httpx.Response) -> list[tuple[str, dict]]:
    assert response.status_code == 200, response.text
    out = []
    for block in response.text.split("\n\n"):
        name, data = "", ""
        for line in block.splitlines():
            if line.startswith("event: "):
                name = line[7:]
            elif line.startswith("data: "):
                data = line[6:]
        if data:
            out.append((name, json.loads(data)))
    return out


async def run(url: str) -> list[str]:
    app = create_app()
    app.state.pool = await create_pool(url)
    user = ShopUser(id=uuid.uuid4(), email="smoke@example.test")

    async def verify(token):
        return user if token == "isolated-smoke" else None

    app.dependency_overrides[get_shop_verifier] = lambda: verify
    headers = {"Authorization": "Bearer isolated-smoke"}
    notes = []
    try:
        async with httpx.AsyncClient(
            transport=httpx.ASGITransport(app=app), base_url="https://test", timeout=120
        ) as client:
            profile = await client.put(
                "/shop/v1/profile",
                headers=headers,
                json={
                    "name": "Smoke Customer",
                    "phone": "01911222333",
                    "city": "Dhaka",
                },
            )
            assert profile.status_code == 200, profile.text
            placed = await client.post(
                "/shop/v1/orders",
                headers={
                    **headers,
                    "Idempotency-Key": str(uuid.uuid4()),
                },
                json={
                    "items": [{"product_id": 3, "qty": 2}, {"product_id": 10, "qty": 1}],
                    "address": "Test house, Dhaka",
                    "payment_method": "cod",
                },
            )
            assert placed.status_code == 200, placed.text
            order = placed.json()["order"]
            await client.post("/chat/sessions")
            messages = [
                f"আমার অর্ডার {order['id']}, ফোনের শেষ চার সংখ্যা 2333। "
                "এই অর্ডারে টি-শার্ট দুইটার বদলে একটা চাই। ইয়ারবাড যেমন আছে তেমনই থাকবে।",
                "জি, ফোনের শেষ চার সংখ্যা 2333। শুধু টি-শার্টের পরিমাণ একটা করে নতুন মোট বলুন।",
                "পরিমাণ বদলানোর প্রস্তাব তৈরি করুন, আগে নতুন মোটটা মিলিয়ে নিতে চাই।",
            ]
            card = None
            for message in messages:
                stream = events(await client.post("/chat/messages", json={"text": message}))
                notes.extend(str(data["text"]) for event, data in stream if event == "done")
                cards = [data for event, data in stream if event == "confirm"]
                if cards:
                    card = cards[-1]
                    break
            assert card, "Model did not prepare a quantity change within three turns"
            async with app.state.pool.acquire() as conn:
                before = await conn.fetchrow(
                    "select items, total_bdt from orders where id=$1", order["id"]
                )
                assert before["items"] == order["items"], (
                    "Model changed the order before confirmation"
                )
                action = await conn.fetchrow(
                    "select action_type, payload from pending_actions where id=$1",
                    uuid.UUID(card["action_id"]),
                )
                assert action["action_type"] == "change_item_quantity"
                assert action["payload"]["params"] == {"product_id": 3, "qty": 1}
            result = await client.post(f"/chat/actions/{card['action_id']}/confirm")
            assert result.status_code == 200, result.text
            retry = await client.post(f"/chat/actions/{card['action_id']}/confirm")
            assert retry.status_code == 200 and retry.json()["replayed"]
            async with app.state.pool.acquire() as conn:
                after = await conn.fetchrow(
                    "select items, total_bdt from orders where id=$1", order["id"]
                )
                assert after["items"][0]["qty"] == 1
                assert after["items"][1] == order["items"][1]
                assert (
                    after["total_bdt"] == order["total_bdt"] - order["items"][0]["unit_price_bdt"]
                )
            notes.append(
                "PASS: real model selected product 3; prepare changed nothing; "
                "confirm updated only the T-shirt; replay changed nothing."
            )
            return notes
    finally:
        await app.state.pool.close()


def main() -> None:
    settings = get_settings()
    if not settings.openrouter_api_key or not settings.llm_model:
        raise SystemExit("Set OPENROUTER_API_KEY and LLM_MODEL first")
    server = pgserver.get_server(
        Path(tempfile.mkdtemp(prefix="kothabot-smoke-")), cleanup_mode="stop"
    )
    try:
        with psycopg.connect(server.get_uri(), autocommit=True) as conn:
            conn.execute((ROOT / "supabase/ci/bootstrap.sql").read_text(encoding="utf-8"))
        with psycopg.connect(server.get_uri()) as conn:
            apply_migrations(conn)
            load_seed(conn, build_seed(datetime.now(UTC)))
        notes = asyncio.run(run(server.get_uri()))
        day = (datetime.now(UTC) + timedelta(hours=6)).date().isoformat()
        path = ROOT / "eval/results" / f"{day}-storefront-smoke.md"
        path.write_text(
            f"# Storefront real-model smoke — {day}\n\nModel: `{settings.llm_model}`. "
            f"Prompt: `{PROMPT_VERSION}`. Isolated database; no production orders or emails.\n\n"
            + "\n\n".join(notes)
            + "\n",
            encoding="utf-8",
        )
        print(notes[-1])
        print(f"Report: {path.relative_to(ROOT)}")
    finally:
        server.cleanup()


if __name__ == "__main__":
    main()
