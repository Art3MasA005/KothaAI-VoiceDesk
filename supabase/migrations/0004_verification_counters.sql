-- 0004_verification_counters: per-order failed-verification window for the S10 lockout.
-- Three failures within 15 minutes lock the order (orders.locked_until), whichever session
-- they came from, so opening a fresh call or chat does not reset the count.

alter table orders
  add column verify_failures    int not null default 0,
  add column verify_failures_at timestamptz;
