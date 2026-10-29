-- 0009_storefront: what the demo shop needs (docs/decisions.md, scope added 2026-10-29):
-- product pages, customer accounts, checkout of several products, and a demo online payment.

-- Display fields for the product pages. compare_at_bdt ("was" price) and rating_demo are demo
-- numbers the storefront labels as such; nothing reads them to charge anyone.
alter table products
  add column description_bn text,
  add column description_en text,
  add column image_url      text,
  add column compare_at_bdt int,
  add column rating_demo    numeric(2, 1),
  add constraint products_compare_at_above_price
    check (compare_at_bdt is null or compare_at_bdt > price_bdt),
  add constraint products_rating_range check (rating_demo is null or rating_demo between 0 and 5);

-- The catalog is public: anyone browsing the shop may read it. Writes stay with the backend.
create policy public_read on products for select to anon, authenticated using (true);
grant select on products to anon;

-- A customer who signs up on the shop is linked to their customers row. Staff policies look
-- only at app_metadata.role, which customers never have, so an account grants no staff access.
alter table customers add column auth_user_id uuid unique;

-- Paid or not is separate from the order status: a paid order that gets smaller means money
-- back, which only an admin approval may grant (rule 12).
alter table orders
  add column payment_status text not null default 'unpaid'
    check (payment_status in ('unpaid', 'paid', 'refunded'));
-- Online payments are taken at checkout; cash on delivery is paid once delivered.
update orders set payment_status = 'paid' where payment_method <> 'cod' or status = 'delivered';

-- Order numbers for checkout continue after the seeded ones (DB-10201 ...).
create sequence order_number_seq;
select setval(
  'order_number_seq',
  greatest(coalesce((select max(substring(id from 4)::int) from orders), 0), 10000)
);
grant usage on sequence order_number_seq to service_role;
