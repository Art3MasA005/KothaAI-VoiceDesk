"""Embed the knowledge-base documents (run after seed.py, and whenever documents change).

Usage: uv run python supabase/seed/embed_kb.py [--all]   (reads DATABASE_URL, EMBEDDING_MODEL)
Without --all only documents that have no embedding yet are embedded.
"""

from __future__ import annotations

import asyncio
import sys
from pathlib import Path

sys.path.insert(0, str(Path(__file__).resolve().parents[2]))  # repo root

import asyncpg  # noqa: E402

from backend.app.config import Settings  # noqa: E402
from backend.app.services.kb import _embedder, embed_documents  # noqa: E402


async def main() -> int:
    settings = Settings()
    embedder = _embedder(settings)
    if embedder is None or not settings.database_url:
        print("Set DATABASE_URL, OPENROUTER_* and EMBEDDING_MODEL in .env", file=sys.stderr)
        return 1
    try:
        conn = await asyncpg.connect(settings.database_url)
    except Exception as exc:  # the message can quote the connection string; never print it
        print(f"could not connect: {type(exc).__name__}", file=sys.stderr)
        return 1
    try:
        n = await embed_documents(conn, embedder, only_missing="--all" not in sys.argv)
    finally:
        await conn.close()
    print(f"embedded {n} document(s) with {settings.embedding_model}")
    return 0


if __name__ == "__main__":
    raise SystemExit(asyncio.run(main()))
