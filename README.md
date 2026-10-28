# KothaBot

Bangla/English/Banglish voice + chat customer agent for a mock Bangladeshi online shop
("Deshi Bazar"). One shared brain (`agent_core`) serves browser voice calls (LiveKit) and a
website chat widget (FastAPI SSE). Spec: [`docs/PRD.md`](docs/PRD.md). Session rules: [`CLAUDE.md`](CLAUDE.md).

Status: **M0 (setup)**. Measured results, architecture notes and the demo video arrive in M6.

## Local setup

```bash
uv sync
cp .env.example .env              # then fill DATABASE_URL for your Supabase project
uv run python supabase/migrate.py # apply supabase/migrations/*.sql
uv run python supabase/seed/seed.py
uv run ruff check . && uv run pytest
```

Tests need no credentials: they start an embedded Postgres (with pgvector) and never touch
your Supabase project. Set `TEST_DATABASE_URL` to use your own empty database instead.

Set `SEED_DEMO_EMAIL=you@example.com` before seeding so OTP and summary emails (M4) reach your
inbox via plus-addressing.
