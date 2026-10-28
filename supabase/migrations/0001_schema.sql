-- 0001_schema: extensions, enums and the 13 tables from PRD Section 8.
-- RLS and grants live in 0002; every table here is locked down there.

create extension if not exists vector;

create type order_status as enum
  ('pending_cod', 'confirmed', 'packed', 'shipped', 'delivered', 'cancelled');
create type actor_type as enum ('admin', 'agent', 'system');
create type channel_type as enum ('voice', 'chat');
create type verification_level as enum ('none', 'basic', 'otp');

create function set_updated_at() returns trigger language plpgsql as $$
begin
  new.updated_at = now();
  return new;
end $$;

-- Append-only guard. Revoked grants cover service_role; this trigger also covers the table owner,
-- which is what a backend connected as `postgres` through DATABASE_URL would be.
create function forbid_mutation() returns trigger language plpgsql as $$
begin
  raise exception 'table % is append-only', tg_table_name using errcode = '42501';
end $$;

create table customers (
  id         uuid primary key default gen_random_uuid(),
  name       text not null,
  phone      text not null unique check (phone ~ '^01[0-9]{9}$'),
  email      text not null,
  city       text not null,
  created_at timestamptz not null default now()
);

create table products (
  id        int primary key,
  category  text not null check (category in ('clothing', 'electronics', 'grocery')),
  name_bn   text not null,
  name_en   text not null,
  price_bdt int not null check (price_bdt > 0),
  stock     int not null check (stock >= 0)
);

create table orders (
  id             text primary key check (id ~ '^DB-[0-9]{5}$'),
  customer_id    uuid not null references customers (id),
  items          jsonb not null,
  total_bdt      int not null check (total_bdt >= 0),
  payment_method text not null check (payment_method in ('cod', 'bkash', 'nagad', 'card')),
  status         order_status not null,
  address        text not null,
  courier_status text,
  locked_until   timestamptz,
  updated_by     actor_type,
  created_at     timestamptz not null default now(),
  updated_at     timestamptz not null default now()
);
create index orders_customer_idx on orders (customer_id);
create index orders_status_idx on orders (status);
create trigger orders_updated_at before update on orders
  for each row execute function set_updated_at();

create table call_sessions (
  id                  uuid primary key default gen_random_uuid(),
  channel             channel_type not null,
  livekit_room        text,
  direction           text not null default 'inbound' check (direction in ('inbound', 'outbound')),
  started_at          timestamptz not null default now(),
  ended_at            timestamptz,
  verified_order_id   text references orders (id),
  verification_level  verification_level not null default 'none',
  verify_attempts     int not null default 0,
  token_hash          text,
  language            text check (language in ('bn', 'en', 'banglish')),
  status              text not null default 'active' check (status in ('active', 'ended', 'abandoned'))
);
create index call_sessions_started_idx on call_sessions (started_at desc);

create table order_events (
  id         bigint generated always as identity primary key,
  order_id   text not null references orders (id),
  actor_type actor_type not null,
  actor_id   text,
  session_id uuid references call_sessions (id),
  event      text not null,
  before     jsonb,
  after      jsonb,
  created_at timestamptz not null default now()
);
create index order_events_order_idx on order_events (order_id, created_at);
create trigger order_events_append_only before update or delete on order_events
  for each row execute function forbid_mutation();

create table approval_requests (
  id          uuid primary key default gen_random_uuid(),
  order_id    text not null references orders (id),
  session_id  uuid references call_sessions (id),
  type        text not null check (type in ('refund', 'partial_refund', 'discount')),
  amount_bdt  int check (amount_bdt is null or amount_bdt >= 0),
  reason      text not null,
  status      text not null default 'pending' check (status in ('pending', 'approved', 'rejected')),
  decided_by  uuid,
  decided_at  timestamptz,
  created_at  timestamptz not null default now()
);
create index approval_requests_status_idx on approval_requests (status);

-- 1024 dimensions: matches multilingual-e5-large / bge-m3, and OpenAI text-embedding-3-small
-- when requested with dimensions=1024. Changing EMBEDDING_MODEL to another size needs a migration.
create table kb_documents (
  id         uuid primary key default gen_random_uuid(),
  title      text not null unique,
  content    text not null,
  embedding  vector(1024),
  updated_at timestamptz not null default now()
);
create index kb_documents_embedding_idx on kb_documents using hnsw (embedding vector_cosine_ops);

create table pending_actions (
  id              uuid primary key default gen_random_uuid(),
  session_id      uuid not null references call_sessions (id),
  order_id        text not null references orders (id),
  action_type     text not null check (action_type in ('confirm_cod', 'cancel_order', 'change_address')),
  payload         jsonb not null default '{}'::jsonb,
  summary         text not null,
  expires_at      timestamptz not null,
  committed_at    timestamptz,
  idempotency_key text unique,
  result          jsonb,
  created_at      timestamptz not null default now()
);
create index pending_actions_session_idx on pending_actions (session_id);

create table otp_challenges (
  id          uuid primary key default gen_random_uuid(),
  session_id  uuid not null references call_sessions (id),
  order_id    text not null references orders (id),
  code_hash   text not null,
  expires_at  timestamptz not null,
  attempts    int not null default 0,
  verified_at timestamptz,
  created_at  timestamptz not null default now()
);
create index otp_challenges_session_idx on otp_challenges (session_id, created_at desc);

-- Audit log (S9). Append-only.
create table tool_calls (
  id                 bigint generated always as identity primary key,
  session_id         uuid references call_sessions (id),
  tool               text not null,
  args_redacted      jsonb not null default '{}'::jsonb,
  result_status      text not null,
  verification_level verification_level,
  latency_ms         int check (latency_ms is null or latency_ms >= 0),
  created_at         timestamptz not null default now()
);
create index tool_calls_session_idx on tool_calls (session_id, created_at);
create trigger tool_calls_append_only before update or delete on tool_calls
  for each row execute function forbid_mutation();

create table transcripts (
  id            bigint generated always as identity primary key,
  session_id    uuid not null references call_sessions (id),
  turn_index    int not null,
  speaker       text not null check (speaker in ('customer', 'agent')),
  text_redacted text not null,
  stt_ms        int,
  llm_ttft_ms   int,
  tts_ttfb_ms   int,
  eou_ms        int,
  created_at    timestamptz not null default now(),
  unique (session_id, turn_index)
);

create table tickets (
  id         bigint generated always as identity primary key,
  session_id uuid not null references call_sessions (id),
  order_id   text references orders (id),
  reason     text not null,
  summary    text not null,
  status     text not null default 'open' check (status in ('open', 'in_progress', 'closed')),
  created_at timestamptz not null default now()
);

create table call_outcomes (
  session_id         uuid primary key references call_sessions (id),
  summary            text not null,
  intent             text not null,
  resolved           boolean not null,
  actions_taken      jsonb not null default '[]'::jsonb,
  follow_up_needed   boolean not null default false,
  language           text check (language in ('bn', 'en', 'banglish')),
  handoff_ticket_id  bigint references tickets (id),
  created_at         timestamptz not null default now()
);
