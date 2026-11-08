-- 0010_checkout: one order per checkout attempt.
--
-- The storefront sends a fresh key with each checkout and the same key again on a retry or a
-- double click; the backend stores it scoped to the customer, so a repeated submit returns the
-- order it already placed instead of placing (and charging stock for) a second one.

alter table orders add column checkout_key text unique;
