-- 0002_rls: Row Level Security, grants and redacted views (PRD S9, S11, Section 8 "Roles").
--
-- Model: the backend's service role does all writes (it bypasses RLS). Browser users are
-- `authenticated` with a role claim in app_metadata ('admin' or 'viewer'). They get SELECT only,
-- and never see raw phone or email: customers are exposed through a masking view.
-- Tables with no policy (otp_challenges, pending_actions) are unreadable to browser roles.

create function public.app_role() returns text language sql stable as $$
  select coalesce(auth.jwt() -> 'app_metadata' ->> 'role', '')
$$;

-- 01•••••••45: keep the first 2 and last 2 characters of the 11-digit number.
create function public.mask_phone(p text) returns text language sql immutable as $$
  select left(p, 2) || repeat('•', greatest(length(p) - 4, 0)) || right(p, 2)
$$;

create function public.mask_email(e text) returns text language sql immutable as $$
  select left(e, 1) || '•••' || substr(e, position('@' in e))
$$;

alter table customers         enable row level security;
alter table products          enable row level security;
alter table orders            enable row level security;
alter table order_events      enable row level security;
alter table approval_requests enable row level security;
alter table kb_documents      enable row level security;
alter table call_sessions     enable row level security;
alter table pending_actions   enable row level security;
alter table otp_challenges    enable row level security;
alter table tool_calls        enable row level security;
alter table transcripts       enable row level security;
alter table call_outcomes     enable row level security;
alter table tickets           enable row level security;

-- Start from nothing, then grant narrowly.
revoke all on all tables in schema public from anon, authenticated;
revoke all on all sequences in schema public from anon, authenticated;
alter default privileges in schema public revoke all on tables from anon, authenticated;
alter default privileges in schema public revoke all on sequences from anon, authenticated;

-- Admin-only: shop data and internals the viewer has no business seeing.
create policy admin_read on orders            for select to authenticated using (public.app_role() = 'admin');
create policy admin_read on order_events      for select to authenticated using (public.app_role() = 'admin');
create policy admin_read on approval_requests for select to authenticated using (public.app_role() = 'admin');
create policy admin_read on kb_documents      for select to authenticated using (public.app_role() = 'admin');

-- Conversation data is redacted at write time (S8), so admin and viewer may both read it.
create policy staff_read on products      for select to authenticated using (public.app_role() in ('admin', 'viewer'));
create policy staff_read on call_sessions for select to authenticated using (public.app_role() in ('admin', 'viewer'));
create policy staff_read on transcripts   for select to authenticated using (public.app_role() in ('admin', 'viewer'));
create policy staff_read on call_outcomes for select to authenticated using (public.app_role() in ('admin', 'viewer'));
create policy staff_read on tool_calls    for select to authenticated using (public.app_role() in ('admin', 'viewer'));
create policy staff_read on tickets       for select to authenticated using (public.app_role() in ('admin', 'viewer'));

grant select on orders, order_events, approval_requests, kb_documents to authenticated;
grant select on products, call_sessions, transcripts, call_outcomes, tool_calls, tickets
  to authenticated;

-- customers has no policy and no grant for browser roles: raw phone/email stay in the backend.
-- These views run as their owner on purpose (that is how they read `customers`), so each one
-- filters on app_role() itself.
create view customers_masked as
  select id, name, public.mask_phone(phone) as phone, public.mask_email(email) as email, city
  from customers
  where public.app_role() = 'admin';

create view orders_redacted as
  select id, status, payment_method, total_bdt, courier_status, updated_by, created_at, updated_at
  from orders
  where public.app_role() in ('admin', 'viewer');

grant select on customers_masked, orders_redacted to authenticated;

-- service_role: full access, except the audit log which is insert/select only (S9).
grant usage on schema public to service_role;
grant all on all tables in schema public to service_role;
grant all on all sequences in schema public to service_role;
revoke update, delete, truncate on tool_calls, order_events from service_role;
