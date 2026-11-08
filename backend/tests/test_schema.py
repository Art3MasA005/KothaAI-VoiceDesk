"""Migrations, seed loading, RLS and the append-only audit log, against a real Postgres."""

import json
import re
from datetime import UTC, datetime

import psycopg
import pytest
from psycopg import errors
from seed import load_seed
from seed_data import build_seed

TABLES = {
    "customers",
    "products",
    "orders",
    "order_events",
    "approval_requests",
    "kb_documents",
    "call_sessions",
    "pending_actions",
    "otp_challenges",
    "tool_calls",
    "transcripts",
    "call_outcomes",
    "tickets",
    "outbound_events",  # M4: durable queue for n8n events (docs/decisions.md)
    "shop_offers",
    "commerce_events",
    "owner_commands",
}


def scalar(conn, sql, *args):
    return conn.execute(sql, args).fetchone()[0]


def as_role(conn, role, app_role=None):
    """Act as a Supabase browser role for the rest of this transaction."""
    claims = json.dumps({"app_metadata": {"role": app_role}} if app_role else {})
    conn.execute("select set_config('request.jwt.claims', %s, true)", (claims,))
    conn.execute(f"set local role {role}")


def new_session(conn):
    return scalar(conn, "insert into call_sessions (channel) values ('chat') returning id")


# --- schema ---------------------------------------------------------------------------------


def test_exactly_the_expected_tables_exist(conn):
    rows = conn.execute(
        "select table_name from information_schema.tables "
        "where table_schema = 'public' and table_type = 'BASE TABLE'"
    ).fetchall()
    assert {r[0] for r in rows} == TABLES


def test_rls_is_enabled_on_every_table(conn):
    rows = conn.execute(
        "select relname, relrowsecurity from pg_class c "
        "join pg_namespace n on n.oid = c.relnamespace "
        "where n.nspname = 'public' and c.relkind = 'r'"
    ).fetchall()
    assert {r[0] for r in rows} == TABLES
    assert [r[0] for r in rows if not r[1]] == []


def test_embedding_column_accepts_a_1024_dim_vector(conn):
    vec = "[" + ",".join(["0.1"] * 1024) + "]"
    conn.execute("update kb_documents set embedding = %s::vector", (vec,))
    assert scalar(conn, "select count(*) from kb_documents where embedding is not null") >= 6


def test_bad_phone_and_order_id_are_rejected(conn):
    with pytest.raises(errors.CheckViolation), conn.transaction():
        conn.execute(
            "insert into customers (name, phone, email, city) values ('x', '123', 'a@b.c', 'Dhaka')"
        )
    with pytest.raises(errors.CheckViolation), conn.transaction():
        conn.execute(
            "insert into orders "
            "(id, customer_id, items, total_bdt, payment_method, status, address) "
            "select 'BAD-1', id, '[]', 0, 'cod', 'pending_cod', 'x' from customers limit 1"
        )


# --- seed -----------------------------------------------------------------------------------


def test_seed_loaded_expected_rows(conn):
    assert scalar(conn, "select count(*) from products") == 25
    assert scalar(conn, "select count(*) from orders") == 50
    assert scalar(conn, "select count(*) from customers") == 30
    assert 6 <= scalar(conn, "select count(*) from kb_documents") <= 8
    assert scalar(conn, "select count(*) from orders where status = 'pending_cod'") >= 3
    assert scalar(conn, "select count(*) from order_events") >= 50


def test_every_order_has_history_ending_in_its_status(conn):
    bad = conn.execute(
        "select o.id from orders o where o.status::text <> "
        "(select e.after->>'status' from order_events e where e.order_id = o.id "
        " order by e.created_at desc, e.id desc limit 1)"
    ).fetchall()
    assert bad == []


def test_reseeding_is_idempotent(migrated_db):
    with psycopg.connect(migrated_db) as c:
        added = load_seed(c, build_seed(datetime.now(UTC)))
    assert added == {
        "customers": 0,
        "products": 0,
        "orders": 0,
        "order_events": 0,
        "kb_documents": 0,
    }


# --- append-only audit log (S9) -------------------------------------------------------------


@pytest.mark.parametrize(("table", "column"), [("tool_calls", "tool"), ("order_events", "event")])
def test_append_only_tables_reject_update_and_delete_even_for_the_owner(conn, table, column):
    if table == "tool_calls":
        conn.execute(
            "insert into tool_calls (tool, result_status) values ('get_order_status', 'ok')"
        )
    for stmt in (f"update {table} set {column} = {column}", f"delete from {table}"):
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute(stmt)


def test_service_role_can_insert_but_not_change_the_audit_log(conn):
    conn.execute("set local role service_role")
    conn.execute("insert into tool_calls (tool, result_status) values ('verify_caller', 'ok')")
    for stmt in ("update tool_calls set tool = 'x'", "delete from tool_calls"):
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute(stmt)


# --- RLS and roles (S11) --------------------------------------------------------------------


def test_anon_cannot_read_anything(conn):
    as_role(conn, "anon")
    for table in ("orders", "customers", "call_sessions", "customers_masked"):
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute(f"select * from {table}")


def test_authenticated_without_a_role_claim_sees_no_rows(conn):
    as_role(conn, "authenticated")
    assert scalar(conn, "select count(*) from orders") == 0
    assert scalar(conn, "select count(*) from orders_redacted") == 0
    assert scalar(conn, "select count(*) from customers_masked") == 0


def test_admin_reads_orders_and_masked_customers(conn):
    as_role(conn, "authenticated", "admin")
    assert scalar(conn, "select count(*) from orders") == 50
    rows = conn.execute("select phone, email from customers_masked").fetchall()
    assert len(rows) == 30
    for phone, email in rows:
        assert re.fullmatch(r"01•{7}\d{2}", phone), phone
        assert re.fullmatch(r"c•{3}@example\.com", email), email


def test_nobody_reads_raw_customers(conn):
    for role in ("admin", "viewer"):
        as_role(conn, "authenticated", role)
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute("select phone from customers")


def test_viewer_sees_redacted_orders_but_not_addresses_or_items(conn):
    as_role(conn, "authenticated", "viewer")
    assert scalar(conn, "select count(*) from orders_redacted") == 50
    assert scalar(conn, "select count(*) from orders") == 0
    columns = [d.name for d in conn.execute("select * from orders_redacted limit 1").description]
    assert "address" not in columns and "items" not in columns and "customer_id" not in columns


def test_viewer_reads_conversation_data_but_not_shop_internals(conn):
    sid = new_session(conn)
    conn.execute(
        "insert into transcripts (session_id, turn_index, speaker, text_redacted) "
        "values (%s, 0, 'customer', 'my number is 01•••••••45')",
        (sid,),
    )
    as_role(conn, "authenticated", "viewer")
    assert scalar(conn, "select count(*) from transcripts") == 1
    assert scalar(conn, "select count(*) from order_events") == 0
    assert scalar(conn, "select count(*) from approval_requests") == 0


@pytest.mark.parametrize("table", ["otp_challenges", "pending_actions"])
def test_browser_roles_cannot_read_security_tables(conn, table):
    for role in ("admin", "viewer"):
        as_role(conn, "authenticated", role)
        with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
            conn.execute(f"select * from {table}")


def test_browser_roles_cannot_write(conn):
    as_role(conn, "authenticated", "admin")
    with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
        conn.execute("update orders set status = 'cancelled'")
    with pytest.raises(errors.InsufficientPrivilege), conn.transaction():
        conn.execute(
            "insert into tickets (session_id, reason, summary) values (gen_random_uuid(), 'x', 'y')"
        )


def test_idempotency_key_is_unique(conn):
    sid = new_session(conn)
    oid = scalar(conn, "select id from orders where status = 'pending_cod' limit 1")
    insert = (
        "insert into pending_actions (session_id, order_id, action_type, summary, expires_at, "
        "idempotency_key) values (%s, %s, 'confirm_cod', 's', now() + interval '5 minutes', 'k1')"
    )
    conn.execute(insert, (sid, oid))
    with pytest.raises(errors.UniqueViolation), conn.transaction():
        conn.execute(insert, (sid, oid))
