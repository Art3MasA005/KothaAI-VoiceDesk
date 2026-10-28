-- 0003_realtime: tables the admin panel watches live (F6). Skipped on plain Postgres (CI),
-- where the supabase_realtime publication does not exist.

do $$
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    alter publication supabase_realtime
      add table orders, order_events, call_sessions, approval_requests, tickets;
  end if;
end $$;
