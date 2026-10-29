-- 0007_outbound_events: durable queue for events sent to n8n (PRD S12, CLAUDE.md rule 17).
--
-- The backend writes an event here in the same transaction as the thing it describes (a finished
-- conversation, a handoff ticket); a background loop signs and POSTs it to n8n and retries with
-- backoff. An n8n outage or a backend restart therefore delays a notification but never loses
-- it, and nothing on the live path waits for n8n.
--
-- Payloads carry ids, not contact details: the recipient's email is looked up at delivery time
-- and sent, never stored here. No browser role may read this table (no policy, no grant).

create table outbound_events (
  id              bigint generated always as identity primary key,
  event_id        uuid not null default gen_random_uuid() unique,
  event_type      text not null,
  dedupe_key      text not null,
  payload         jsonb not null,
  status          text not null default 'pending' check (status in ('pending', 'sent', 'failed')),
  attempts        int not null default 0,
  next_attempt_at timestamptz not null default now(),
  last_error      text,
  created_at      timestamptz not null default now(),
  sent_at         timestamptz,
  -- Enqueuing the same fact twice (a retried request, two workers) creates one event.
  unique (event_type, dedupe_key)
);

create index outbound_events_due on outbound_events (next_attempt_at) where status = 'pending';

alter table outbound_events enable row level security;

-- The after-call summary is written by a background loop (PRD F5). These two columns let several
-- workers share the job without doing it twice, and give up on the model after a few failed tries
-- (a plain fallback record is written instead) so a finished conversation never stays unrecorded.
alter table call_sessions
  add column outcome_attempts     int not null default 0,
  add column outcome_attempted_at timestamptz;
