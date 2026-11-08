"use client";
import { useLanguage } from "@/components/language";
import Link from "next/link";
import { useCallback, useEffect, useState } from "react";
import {
  Activity,
  ArrowLeft,
  Check,
  ClipboardList,
  Headphones,
  LayoutDashboard,
  Package,
  RefreshCw,
  ShieldCheck,
  X,
} from "lucide-react";
import { useStore } from "@/components/providers";
import { supabase } from "@/lib/supabase";
import { api, errorText } from "@/lib/api";
import { statuses, type Order, type Product } from "@/lib/types";

type Outcome = {
  summary: string;
  intent: string;
  resolved: boolean;
  actions_taken: unknown;
  follow_up_needed: boolean;
  language: string;
};
type Conversation = {
  id: string;
  channel: string;
  status: string;
  started_at: string;
  ended_at: string | null;
  verified_order_id: string | null;
  call_outcomes: Outcome | null;
  tickets: { id: number }[];
};
type OrderEvent = {
  id: number;
  order_id: string;
  actor_type: string;
  session_id: string | null;
  event: string;
  before: unknown;
  after: unknown;
  created_at: string;
};
type Approval = {
  id: string;
  order_id: string;
  type: string;
  amount_bdt: number | null;
  reason: string;
  status: string;
  created_at: string;
};
type Turn = {
  id: number;
  speaker: string;
  text_redacted: string;
  stt_ms: number | null;
  llm_ttft_ms: number | null;
  tts_ttfb_ms: number | null;
  eou_ms: number | null;
  v2v_ms: number | null;
  created_at: string;
};
type Audit = {
  id: number;
  tool: string;
  args_redacted: unknown;
  result_status: string;
  result_summary: unknown;
  latency_ms: number;
  created_at: string;
};
type Metric = {
  day: string;
  conversations: number;
  voice: number;
  chat: number;
  resolution_rate: number | null;
  handoff_rate: number;
  median_v2v_ms: number | null;
};
const tabs = [
  { id: "orders", title: "অর্ডার", icon: ClipboardList },
  { id: "conversations", title: "কথোপকথন", icon: Headphones },
  { id: "approvals", title: "অনুমোদন", icon: ShieldCheck },
  { id: "products", title: "পণ্য", icon: Package },
  { id: "metrics", title: "পরিসংখ্যান", icon: Activity },
];
function percentile(values: number[], q: number) {
  if (!values.length) return "—";
  values.sort((a, b) => a - b);
  const i = (values.length - 1) * q;
  return `${Math.round(values[Math.floor(i)] + (values[Math.ceil(i)] - values[Math.floor(i)]) * (i % 1))} ms`;
}

export default function Admin() {
  const { t, money, dateTime, productName } = useLanguage();
  const { session, ready } = useStore();
  const role = session?.user.app_metadata.role;
  const staff = role === "admin" || role === "viewer";
  const [tab, setTab] = useState("orders");
  const [orders, setOrders] = useState<Order[]>([]);
  const [events, setEvents] = useState<OrderEvent[]>([]);
  const [conversations, setConversations] = useState<Conversation[]>([]);
  const [products, setProducts] = useState<Product[]>([]);
  const [approvals, setApprovals] = useState<Approval[]>([]);
  const [metrics, setMetrics] = useState<Metric[]>([]);
  const [latencies, setLatencies] = useState<Turn[]>([]);
  const [selected, setSelected] = useState<{
    kind: "order" | "conversation";
    id: string;
  } | null>(null);
  const [history, setHistory] = useState<OrderEvent[]>([]);
  const [turns, setTurns] = useState<Turn[]>([]);
  const [audit, setAudit] = useState<Audit[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [detailLoading, setDetailLoading] = useState(false);
  const [live, setLive] = useState(false);
  const [changed, setChanged] = useState("");
  const [channel, setChannel] = useState("");
  const [filter, setFilter] = useState("");
  const [day, setDay] = useState("");
  const [intent, setIntent] = useState("");
  const [search, setSearch] = useState("");
  const [deciding, setDeciding] = useState("");
  const [confirm, setConfirm] = useState<{
    request: Approval;
    decision: "approve" | "reject";
  } | null>(null);

  const refresh = useCallback(async () => {
    if (!staff) return;
    try {
      const db = supabase();
      // All reads carry the user's token. Views/RLS decide what may leave the database.
      const responses = await Promise.all([
        db
          .from(role === "admin" ? "orders" : "orders_redacted")
          .select("*")
          .order("updated_at", { ascending: false })
          .limit(200),
        db
          .from("call_sessions")
          .select("*,call_outcomes(*),tickets(id)")
          .order("started_at", { ascending: false })
          .limit(200),
        db.from("products").select("*").order("id"),
        db
          .from("metrics_daily")
          .select("*")
          .order("day", { ascending: false })
          .limit(30),
        role === "admin"
          ? db
              .from("order_events")
              .select("*")
              .order("created_at", { ascending: false })
              .limit(500)
          : Promise.resolve({ data: [], error: null }),
        role === "admin"
          ? db
              .from("approval_requests")
              .select("*")
              .order("created_at", { ascending: false })
              .limit(200)
          : Promise.resolve({ data: [], error: null }),
        db
          .from("transcripts")
          .select("stt_ms,llm_ttft_ms,tts_ttfb_ms,eou_ms,v2v_ms,created_at")
          .gte("created_at", new Date(Date.now() - 7 * 86400000).toISOString())
          .order("created_at", { ascending: false })
          .limit(1000),
      ]);
      for (const response of responses)
        if (response.error) throw response.error;
      setOrders(responses[0].data as Order[]);
      setConversations(responses[1].data as unknown as Conversation[]);
      setProducts(responses[2].data as Product[]);
      setMetrics(responses[3].data as Metric[]);
      setEvents(responses[4].data as OrderEvent[]);
      setApprovals(responses[5].data as Approval[]);
      setLatencies(responses[6].data as Turn[]);
      setError("");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setLoading(false);
    }
  }, [staff, role]);
  useEffect(() => {
    if (!staff) return;
    let active = true;
    Promise.resolve().then(() => {
      if (active) void refresh();
    });
    const db = supabase();
    let subscription = db.channel(`staff-${session?.user.id}`);
    for (const table of [
      "orders",
      "order_events",
      "call_sessions",
      "approval_requests",
      "tickets",
      "transcripts",
      "call_outcomes",
    ]) {
      subscription = subscription.on(
        "postgres_changes",
        { event: "*", schema: "public", table },
        (payload) => {
          if (!active) return;
          if (table === "orders") {
            const row = payload.new as Order;
            setChanged(row.id);
          }
          void refresh();
        },
      );
    }
    subscription.subscribe((status) => {
      if (active) setLive(status === "SUBSCRIBED");
    });
    // Redacted views have no change stream; polling also recovers from dropped connections.
    const poll = setInterval(() => {
      if (active && document.visibilityState === "visible") void refresh();
    }, 5000);
    return () => {
      active = false;
      clearInterval(poll);
      void db.removeChannel(subscription);
    };
  }, [refresh, session?.user.id, staff]);
  useEffect(() => {
    if (!changed) return;
    const timer = setTimeout(() => setChanged(""), 3000);
    return () => clearTimeout(timer);
  }, [changed]);
  useEffect(() => {
    if (!selected || !staff) return;
    let active = true;
    Promise.resolve().then(() => {
      if (active) setDetailLoading(true);
    });
    const load = async () => {
      try {
        if (selected.kind === "order" && role === "admin") {
          const result = await supabase()
            .from("order_events")
            .select("*")
            .eq("order_id", selected.id)
            .order("created_at", { ascending: false });
          if (result.error) throw result.error;
          if (active) setHistory(result.data as OrderEvent[]);
        } else if (selected.kind === "conversation") {
          const results = await Promise.all([
            supabase()
              .from("transcripts")
              .select("*")
              .eq("session_id", selected.id)
              .order("turn_index"),
            supabase()
              .from("tool_calls")
              .select("*")
              .eq("session_id", selected.id)
              .order("id"),
          ]);
          for (const r of results) if (r.error) throw r.error;
          if (active) {
            setTurns(results[0].data as Turn[]);
            setAudit(results[1].data as Audit[]);
          }
        }
      } catch (e) {
        if (active) setError(errorText(e));
      } finally {
        if (active) setDetailLoading(false);
      }
    };
    void load();
    const poll = setInterval(load, 3000);
    return () => {
      active = false;
      clearInterval(poll);
    };
  }, [selected, staff, role]);

  async function decide() {
    if (!confirm || deciding) return;
    setDeciding(confirm.request.id);
    try {
      await api(
        `/api/admin/approvals/${confirm.request.id}/decision`,
        {
          method: "POST",
          body: JSON.stringify({ decision: confirm.decision }),
        },
        true,
      );
      setConfirm(null);
      await refresh();
    } catch (e) {
      setError(errorText(e));
      setConfirm(null);
    } finally {
      setDeciding("");
    }
  }
  if (!ready) return <main className="page">{t("অপেক্ষা করুন…")}</main>;
  if (!session)
    return (
      <main className="page narrow">
        <h1>Staff workspace</h1>
        <p>{t("অ্যাডমিন বা viewer অ্যাকাউন্ট দিয়ে লগইন করুন।")}</p>
        <Link href="/admin/login" className="button">
          {" "}
          {t("লগইন করুন")}{" "}
        </Link>
      </main>
    );
  if (!staff)
    return (
      <main className="page narrow">
        <ShieldCheck size={40} />
        <h1>{t("এটি staff-এর জন্য")}</h1>
        <p>
          {" "}
          {t(
            "এই অ্যাকাউন্টে staff access নেই। অ্যাডমিন অ্যাকাউন্ট দিয়ে লগইন করুন।",
          )}{" "}
        </p>
        <Link href="/admin/login" className="button">
          {" "}
          {t("Staff লগইন")}{" "}
        </Link>
      </main>
    );
  const chosenOrder =
    selected?.kind === "order"
      ? orders.find((o) => o.id === selected.id)
      : null;
  const chosenConvo =
    selected?.kind === "conversation"
      ? conversations.find((c) => c.id === selected.id)
      : null;
  const visibleConvos = conversations.filter(
    (c) =>
      (!channel || c.channel === channel) &&
      (!day ||
        new Date(c.started_at).toLocaleDateString("en-CA", {
          timeZone: "Asia/Dhaka",
        }) === day) &&
      (!intent || c.call_outcomes?.intent === intent) &&
      (!filter ||
        (filter === "active" && !c.ended_at) ||
        (filter === "resolved" && c.call_outcomes?.resolved) ||
        (filter === "unresolved" && c.call_outcomes?.resolved === false) ||
        (filter === "handoff" && c.tickets.length > 0)),
  );
  return (
    <main className="admin-layout">
      <aside className="admin-nav">
        <span className="eyebrow">KOTHABOT WORKSPACE</span>
        <h2>
          <LayoutDashboard size={20} /> {t("পরিচালনা")}{" "}
        </h2>
        {tabs
          .filter((t) => t.id !== "approvals" || role === "admin")
          .map((item) => (
            <button
              key={item.id}
              className={tab === item.id ? "active" : ""}
              onClick={() => {
                setTab(item.id);
                setSelected(null);
              }}
            >
              <item.icon size={19} />
              {t(item.title)}
              {item.id === "approvals" && (
                <small>
                  {approvals.filter((a) => a.status === "pending").length}
                </small>
              )}
            </button>
          ))}
        <div className="role-note">
          <ShieldCheck size={17} />
          <span>
            {role}
            <small>
              {role === "viewer"
                ? t("শুধু redacted তথ্য")
                : t("অনুমোদিত staff access")}
            </small>
          </span>
        </div>
      </aside>
      <section className="admin-content">
        <div className="section-heading">
          <div>
            <span className="eyebrow">DESHI BAZAR / {tab.toUpperCase()}</span>
            <h1>{t(tabs.find((item) => item.id === tab)?.title || "")}</h1>
          </div>
          <div className="row">
            <span className="live-label">
              <i className={live ? "dot" : "dot offline"} />
              {live ? t("Realtime যুক্ত") : t("প্রতি ৫ সেকেন্ডে রিফ্রেশ")}
            </span>
            <button
              className="icon-button"
              aria-label={t("রিফ্রেশ")}
              onClick={() => void refresh()}
            >
              <RefreshCw size={18} />
            </button>
          </div>
        </div>
        {error && (
          <div className="notice error" role="alert">
            {t(error)}
          </div>
        )}
        {loading ? (
          <p>{t("তথ্য আসছে…")}</p>
        ) : selected ? (
          <>
            <button className="text-button" onClick={() => setSelected(null)}>
              <ArrowLeft size={16} /> {t("তালিকায় ফিরুন")}{" "}
            </button>
            {detailLoading && <p className="muted">{t("বিস্তারিত আসছে…")}</p>}
            {chosenOrder && (
              <>
                <div className="panel">
                  <h2>{chosenOrder.id}</h2>
                  <span className="status">
                    {t(statuses[chosenOrder.status] || chosenOrder.status)}
                  </span>
                  <h3>{money(chosenOrder.total_bdt)}</h3>
                  {role === "admin" && (
                    <>
                      <p>{chosenOrder.address}</p>
                      {chosenOrder.items?.map((i) => (
                        <p key={i.product_id}>
                          {productName(i)} × {i.qty} ·{" "}
                          {money(i.qty * i.unit_price_bdt)}
                        </p>
                      ))}
                    </>
                  )}
                </div>
                {role === "admin" && (
                  <section className="panel">
                    <h2>{t("অর্ডারের ইতিহাস")}</h2>
                    {history.map((e) => (
                      <article className="event" key={e.id}>
                        <div className="row">
                          <span className="status">{e.actor_type}</span>
                          <strong>{e.event}</strong>
                          <small>{dateTime(e.created_at)}</small>
                        </div>
                        {e.session_id && (
                          <button
                            className="text-button"
                            onClick={() =>
                              setSelected({
                                kind: "conversation",
                                id: e.session_id!,
                              })
                            }
                          >
                            {" "}
                            {t("AI কথোপকথন দেখুন →")}{" "}
                          </button>
                        )}
                        <div className="event-diff">
                          <pre>{JSON.stringify(e.before, null, 2)}</pre>
                          <pre>{JSON.stringify(e.after, null, 2)}</pre>
                        </div>
                      </article>
                    ))}
                  </section>
                )}
              </>
            )}
            {chosenConvo && (
              <>
                <div className="panel">
                  <h2>
                    {chosenConvo.channel === "voice"
                      ? t("ভয়েস কল")
                      : t("চ্যাট")}{" "}
                    · {chosenConvo.id.slice(0, 8)}
                  </h2>
                  <p>
                    {dateTime(chosenConvo.started_at)} · {chosenConvo.status}
                  </p>
                  <h3>{t("সারসংক্ষেপ")}</h3>
                  <p>
                    {chosenConvo.call_outcomes?.summary ||
                      t("কথোপকথন শেষ হলে সারসংক্ষেপ তৈরি হবে।")}
                  </p>
                  {chosenConvo.call_outcomes && (
                    <pre>
                      {JSON.stringify(chosenConvo.call_outcomes, null, 2)}
                    </pre>
                  )}
                </div>
                <div className="detail-grid">
                  <section className="panel">
                    <h2>{t("কথোপকথন")}</h2>
                    {turns.map((turn) => (
                      <article className="transcript" key={turn.id}>
                        <strong>
                          {turn.speaker === "agent"
                            ? t("কথাবট")
                            : t("কাস্টমার")}
                        </strong>
                        <p>{turn.text_redacted}</p>
                        {turn.v2v_ms != null && (
                          <small className="muted">
                            Voice-to-voice {turn.v2v_ms} ms · STT{" "}
                            {turn.stt_ms ?? "—"} · LLM {turn.llm_ttft_ms ?? "—"}{" "}
                            · TTS {turn.tts_ttfb_ms ?? "—"}
                          </small>
                        )}
                      </article>
                    ))}
                    {!turns.length && <p>{t("এখনো কোনো transcript নেই।")}</p>}
                  </section>
                  <section className="panel">
                    <h2>Tool audit</h2>
                    {audit.map((a) => (
                      <article className="event" key={a.id}>
                        <strong>{a.tool}</strong>
                        <p>
                          {a.result_status} · {a.latency_ms} ms
                        </p>
                        <pre>{JSON.stringify(a.args_redacted, null, 2)}</pre>
                        {a.result_summary != null && (
                          <pre>{JSON.stringify(a.result_summary, null, 2)}</pre>
                        )}
                      </article>
                    ))}
                    {!audit.length && <p>{t("এখনো কোনো tool call নেই।")}</p>}
                  </section>
                </div>
              </>
            )}
            {!chosenOrder && !chosenConvo && (
              <p>
                {t("এই রেকর্ডটি বর্তমান তালিকায় নেই অথবা আপনার access নেই।")}
              </p>
            )}
          </>
        ) : (
          <>
            {tab === "orders" && (
              <>
                <label className="search wide">
                  <input
                    placeholder={t("অর্ডার নম্বর খুঁজুন…")}
                    aria-label={t("অর্ডার নম্বর")}
                    value={search}
                    onChange={(e) => setSearch(e.target.value)}
                  />
                </label>
                <div className="table-wrap panel">
                  <table>
                    <thead>
                      <tr>
                        <th>{t("অর্ডার")}</th>
                        <th>{t("অবস্থা")}</th>
                        <th>{t("মোট")}</th>
                        <th>{t("পরিবর্তন করেছেন")}</th>
                        <th>{t("সময়")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {orders
                        .filter((o) =>
                          o.id.toLowerCase().includes(search.toLowerCase()),
                        )
                        .map((o) => {
                          const event = events.find(
                            (e) =>
                              e.order_id === o.id &&
                              e.actor_type === o.updated_by,
                          );
                          return (
                            <tr
                              key={o.id}
                              className={changed === o.id ? "changed" : ""}
                            >
                              <td>
                                <button
                                  className="text-link"
                                  onClick={() =>
                                    setSelected({ kind: "order", id: o.id })
                                  }
                                >
                                  {o.id}
                                </button>
                              </td>
                              <td>
                                <span className={`status ${o.status}`}>
                                  {t(statuses[o.status] || o.status)}
                                </span>
                              </td>
                              <td>{money(o.total_bdt)}</td>
                              <td>
                                {o.updated_by === "agent" &&
                                event?.session_id ? (
                                  <button
                                    className="actor-badge"
                                    onClick={() =>
                                      setSelected({
                                        kind: "conversation",
                                        id: event.session_id!,
                                      })
                                    }
                                  >
                                    AI agent · {event.session_id.slice(0, 8)} ↗
                                  </button>
                                ) : (
                                  <span className="status">
                                    {o.updated_by === "agent"
                                      ? "AI agent"
                                      : o.updated_by || "system"}
                                  </span>
                                )}
                              </td>
                              <td>{dateTime(o.updated_at || o.created_at)}</td>
                            </tr>
                          );
                        })}
                    </tbody>
                  </table>
                  {!orders.length && (
                    <p className="empty">{t("কোনো অর্ডার নেই।")}</p>
                  )}
                </div>
                <small className="muted">
                  {" "}
                  {t("সর্বশেষ ২০০টি অর্ডার।")}{" "}
                  {role === "viewer" &&
                    t(
                      "ঠিকানা, পণ্যের বিবরণ ও event history viewer-কে দেখানো হয় না।",
                    )}
                </small>
              </>
            )}
            {tab === "conversations" && (
              <>
                <div className="filters">
                  <select
                    aria-label={t("চ্যানেল")}
                    value={channel}
                    onChange={(e) => setChannel(e.target.value)}
                  >
                    <option value="">{t("সব চ্যানেল")}</option>
                    <option value="voice">{t("ভয়েস")}</option>
                    <option value="chat">{t("চ্যাট")}</option>
                  </select>
                  <select
                    aria-label={t("ফলাফল")}
                    value={filter}
                    onChange={(e) => setFilter(e.target.value)}
                  >
                    <option value="">{t("সব ফলাফল")}</option>
                    <option value="active">{t("চলমান")}</option>
                    <option value="resolved">{t("সমাধান হয়েছে")}</option>
                    <option value="unresolved">{t("অসমাধান")}</option>
                    <option value="handoff">Human handoff</option>
                  </select>
                  <select
                    aria-label={t("উদ্দেশ্য")}
                    value={intent}
                    onChange={(e) => setIntent(e.target.value)}
                  >
                    <option value="">{t("সব উদ্দেশ্য")}</option>
                    {[
                      ...new Set(
                        conversations
                          .map((c) => c.call_outcomes?.intent)
                          .filter(Boolean),
                      ),
                    ].map((i) => (
                      <option key={i} value={i}>
                        {i}
                      </option>
                    ))}
                  </select>
                  <input
                    type="date"
                    aria-label={t("বাংলাদেশের তারিখ")}
                    value={day}
                    onChange={(e) => setDay(e.target.value)}
                  />
                </div>
                <div className="table-wrap panel">
                  <table>
                    <thead>
                      <tr>
                        <th>{t("কথোপকথন")}</th>
                        <th>{t("সময়")}</th>
                        <th>{t("অর্ডার")}</th>
                        <th>{t("উদ্দেশ্য")}</th>
                        <th>{t("ফলাফল")}</th>
                      </tr>
                    </thead>
                    <tbody>
                      {visibleConvos.map((c) => (
                        <tr key={c.id}>
                          <td>
                            <button
                              className="text-link"
                              onClick={() =>
                                setSelected({ kind: "conversation", id: c.id })
                              }
                            >
                              {c.channel} · {c.id.slice(0, 8)}
                            </button>
                          </td>
                          <td>{dateTime(c.started_at)}</td>
                          <td>{c.verified_order_id || "—"}</td>
                          <td>{c.call_outcomes?.intent || "—"}</td>
                          <td>
                            <span className="status">
                              {!c.ended_at
                                ? t("চলমান")
                                : c.tickets.length
                                  ? "Handoff"
                                  : c.call_outcomes?.resolved
                                    ? t("সমাধান")
                                    : t("শেষ হয়েছে")}
                            </span>
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {!visibleConvos.length && (
                    <p className="empty">
                      {t("এই ফিল্টারে কোনো কথোপকথন নেই।")}
                    </p>
                  )}
                </div>
                <small className="muted">
                  {" "}
                  {t("সর্বশেষ ২০০টি কথোপকথন · ব্যক্তিগত তথ্য redacted")}{" "}
                </small>
              </>
            )}
            {tab === "products" && (
              <div className="table-wrap panel">
                <table>
                  <thead>
                    <tr>
                      <th>{t("পণ্য")}</th>
                      <th>{t("নাম")}</th>
                      <th>{t("দাম")}</th>
                      <th>{t("স্টক")}</th>
                    </tr>
                  </thead>
                  <tbody>
                    {products.map((p) => (
                      <tr key={p.id}>
                        <td>#{p.id}</td>
                        <td>
                          {productName(p)}
                          <small className="block muted">{p.name_en}</small>
                        </td>
                        <td>{money(p.price_bdt)}</td>
                        <td>{p.stock}</td>
                      </tr>
                    ))}
                  </tbody>
                </table>
                <p className="muted">
                  {t("পণ্যের দাম ও stock এখানে শুধু দেখা যায়।")}
                </p>
              </div>
            )}
            {tab === "approvals" && role === "admin" && (
              <div className="approval-list">
                {!approvals.length && (
                  <p className="empty panel">
                    {t("কোনো অনুমোদনের অনুরোধ নেই।")}
                  </p>
                )}
                {approvals.map((a) => (
                  <article key={a.id} className="panel">
                    <div className="section-heading">
                      <div>
                        <span className="eyebrow">{a.order_id}</span>
                        <h2>
                          {a.type.replaceAll("_", " ")} ·{" "}
                          {a.amount_bdt == null
                            ? t("সম্পূর্ণ")
                            : money(a.amount_bdt)}
                        </h2>
                      </div>
                      <span className="status">{a.status}</span>
                    </div>
                    <p>{a.reason}</p>
                    <small className="muted">{dateTime(a.created_at)}</small>
                    {a.status === "pending" && (
                      <div className="row approval-actions">
                        <button
                          className="button"
                          disabled={!!deciding}
                          onClick={() =>
                            setConfirm({ request: a, decision: "approve" })
                          }
                        >
                          <Check size={17} /> {t("অনুমোদন")}{" "}
                        </button>
                        <button
                          className="secondary"
                          disabled={!!deciding}
                          onClick={() =>
                            setConfirm({ request: a, decision: "reject" })
                          }
                        >
                          <X size={17} /> {t("প্রত্যাখ্যান")}{" "}
                        </button>
                      </div>
                    )}
                  </article>
                ))}
              </div>
            )}
            {tab === "metrics" && (
              <>
                <div className="stat-grid">
                  <div className="panel">
                    <small>{t("প্রদর্শিত দিনগুলোর কথোপকথন")}</small>
                    <strong>
                      {metrics.reduce((n, m) => n + m.conversations, 0)}
                    </strong>
                  </div>
                  <div className="panel">
                    <small>{t("শেষ ৭ দিন · Median voice latency")}</small>
                    <strong>
                      {percentile(
                        latencies.flatMap((t) =>
                          t.v2v_ms == null ? [] : [t.v2v_ms],
                        ),
                        0.5,
                      )}
                    </strong>
                  </div>
                  <div className="panel">
                    <small>{t("শেষ ৭ দিন · P90 voice latency")}</small>
                    <strong>
                      {percentile(
                        latencies.flatMap((t) =>
                          t.v2v_ms == null ? [] : [t.v2v_ms],
                        ),
                        0.9,
                      )}
                    </strong>
                  </div>
                </div>
                <div className="panel table-wrap">
                  <h2>{t("প্রতিদিনের হিসাব")}</h2>
                  <table>
                    <thead>
                      <tr>
                        <th>{t("দিন")}</th>
                        <th>{t("কথোপকথন")}</th>
                        <th>Voice / Chat</th>
                        <th>{t("সমাধান")}</th>
                        <th>Handoff</th>
                        <th>Median</th>
                      </tr>
                    </thead>
                    <tbody>
                      {metrics.map((m) => (
                        <tr key={m.day}>
                          <td>{m.day}</td>
                          <td>{m.conversations}</td>
                          <td>
                            {m.voice} / {m.chat}
                          </td>
                          <td>
                            {m.resolution_rate == null
                              ? "—"
                              : `${Math.round(m.resolution_rate * 100)}%`}
                          </td>
                          <td>{Math.round(m.handoff_rate * 100)}%</td>
                          <td>
                            {m.median_v2v_ms == null
                              ? "—"
                              : `${m.median_v2v_ms} ms`}
                          </td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                  {!metrics.length && (
                    <p className="empty">
                      {" "}
                      {t("কথোপকথন হলে এখানে মাপা ফলাফল দেখা যাবে।")}{" "}
                    </p>
                  )}
                </div>
                <div className="panel table-wrap">
                  <h2>{t("Latency breakdown · শেষ ৭ দিন")}</h2>
                  <table>
                    <thead>
                      <tr>
                        <th>{t("ধাপ")}</th>
                        <th>Median</th>
                        <th>P90</th>
                      </tr>
                    </thead>
                    <tbody>
                      {(
                        [
                          "eou_ms",
                          "stt_ms",
                          "llm_ttft_ms",
                          "tts_ttfb_ms",
                        ] as const
                      ).map((k) => {
                        const values = latencies.flatMap((t) =>
                          t[k] == null ? [] : [t[k]!],
                        );
                        return (
                          <tr key={k}>
                            <td>{k}</td>
                            <td>{percentile([...values], 0.5)}</td>
                            <td>{percentile([...values], 0.9)}</td>
                          </tr>
                        );
                      })}
                    </tbody>
                  </table>
                  <small className="muted">
                    {" "}
                    {t(
                      "সর্বশেষ সর্বোচ্চ ১,০০০টি turn-এর নমুনা। অনুপস্থিত latency শূন্য হিসেবে গণনা হয় না।",
                    )}{" "}
                  </small>
                </div>
              </>
            )}
          </>
        )}
      </section>
      {confirm && (
        <div className="modal-backdrop">
          <section
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-label={t("অনুমোদনের সিদ্ধান্ত")}
          >
            <h2>
              {confirm.decision === "approve"
                ? t("অনুমোদন নিশ্চিত করুন")
                : t("প্রত্যাখ্যান নিশ্চিত করুন")}
            </h2>
            <p>
              {confirm.request.order_id} · {confirm.request.type} ·{" "}
              {confirm.request.amount_bdt == null
                ? t("সম্পূর্ণ")
                : money(confirm.request.amount_bdt)}
            </p>
            <p>
              {" "}
              {t(
                "সিদ্ধান্ত audit log-এ থাকবে। Demo shop-এ প্রকৃত refund পাঠানো হয় না।",
              )}{" "}
            </p>
            <div className="row">
              <button
                autoFocus
                className="secondary"
                disabled={!!deciding}
                onClick={() => setConfirm(null)}
              >
                {" "}
                {t("ফিরে যান")}{" "}
              </button>
              <button className="button" disabled={!!deciding} onClick={decide}>
                {deciding ? t("সংরক্ষণ হচ্ছে…") : t("সিদ্ধান্ত সংরক্ষণ")}
              </button>
            </div>
          </section>
        </div>
      )}
    </main>
  );
}
