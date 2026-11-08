-- Owner offers affect future checkout quotes. Existing order unit prices are immutable snapshots.
create table shop_offers (
  id uuid primary key default gen_random_uuid(),
  type text not null check (type in ('discount', 'free_delivery')),
  percent int,
  all_products boolean not null default false,
  product_ids int[] not null default '{}',
  active boolean not null default true,
  created_by text not null,
  created_at timestamptz not null default now(),
  ends_at timestamptz,
  check ((type = 'discount' and percent is not null and percent between 1 and 100)
      or (type = 'free_delivery' and percent is null)),
  check ((all_products and cardinality(product_ids) = 0)
      or (not all_products and cardinality(product_ids) > 0)),
  check (ends_at is null or ends_at > created_at)
);

create table commerce_events (
  id bigint generated always as identity primary key,
  actor_id text not null,
  event text not null,
  details jsonb not null,
  created_at timestamptz not null default now()
);
create trigger commerce_events_append_only before update or delete on commerce_events
  for each row execute function forbid_mutation();

create table owner_commands (
  update_id bigint primary key,
  sender_id bigint not null,
  chat_id bigint not null,
  result jsonb not null,
  created_at timestamptz not null default now()
);
create trigger owner_commands_append_only before update or delete on owner_commands
  for each row execute function forbid_mutation();

alter table shop_offers enable row level security;
alter table commerce_events enable row level security;
alter table owner_commands enable row level security;
create policy admin_read on shop_offers for select to authenticated using (app_role() = 'admin');
create policy admin_read on commerce_events for select to authenticated using (app_role() = 'admin');
create policy admin_read on owner_commands for select to authenticated using (app_role() = 'admin');
grant select on shop_offers, commerce_events, owner_commands to authenticated;
grant all on shop_offers to service_role;
grant insert, select on commerce_events, owner_commands to service_role;
grant usage, select on sequence commerce_events_id_seq to service_role;
