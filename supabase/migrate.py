"""Apply supabase/migrations/*.sql in order, once each.

Usage: uv run python supabase/migrate.py   (reads DATABASE_URL)

Applied files are tracked in kothabot_meta.schema_migrations, so re-running is safe. This exists
so migrations can run without the Supabase CLI; both read the same files.
"""

from __future__ import annotations

import os
import sys
from pathlib import Path

import psycopg
from dotenv import load_dotenv

MIGRATIONS_DIR = Path(__file__).parent / "migrations"


def apply_migrations(conn: psycopg.Connection, directory: Path = MIGRATIONS_DIR) -> list[str]:
    """Apply pending migrations; returns the file names applied in this call."""
    conn.execute("create schema if not exists kothabot_meta")
    conn.execute(
        "create table if not exists kothabot_meta.schema_migrations "
        "(name text primary key, applied_at timestamptz not null default now())"
    )
    conn.commit()

    done = {r[0] for r in conn.execute("select name from kothabot_meta.schema_migrations")}
    applied: list[str] = []
    for path in sorted(directory.glob("*.sql")):
        if path.name in done:
            continue
        with conn.transaction():
            conn.execute(path.read_text(encoding="utf-8"))
            conn.execute(
                "insert into kothabot_meta.schema_migrations (name) values (%s)", (path.name,)
            )
        applied.append(path.name)
    return applied


def main() -> int:
    load_dotenv()
    url = os.environ.get("DATABASE_URL")
    if not url:
        print("DATABASE_URL is not set", file=sys.stderr)
        return 1
    try:
        conn = psycopg.connect(url)
    except psycopg.Error as exc:
        # The raw message can quote the connection string, password included, so never print it.
        print(f"could not connect: {type(exc).__name__} (check DATABASE_URL)", file=sys.stderr)
        return 1
    with conn:
        applied = apply_migrations(conn)
    print("applied:", ", ".join(applied) if applied else "nothing to do")
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
