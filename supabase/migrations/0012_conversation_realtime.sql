-- The staff detail view also watches completed outcomes and redacted transcript turns.
do $$
begin
  if exists (select 1 from pg_publication where pubname = 'supabase_realtime') then
    alter publication supabase_realtime add table transcripts, call_outcomes;
  end if;
end $$;
