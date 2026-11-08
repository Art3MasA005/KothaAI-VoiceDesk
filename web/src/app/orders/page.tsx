"use client";
import { useLanguage } from "@/components/language";
import Link from "next/link";
import { useEffect, useState } from "react";
import { Package, RefreshCw } from "lucide-react";
import { useStore } from "@/components/providers";
import { api, errorText } from "@/lib/api";
import { statuses, type Order } from "@/lib/types";
export default function Orders() {
  const { t, money, dateTime, productName } = useLanguage();
  const { session, ready } = useStore();
  const [orders, setOrders] = useState<Order[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [revision, setRevision] = useState(0);
  useEffect(() => {
    let active = true;
    if (session)
      api<Order[]>("/api/shop/orders", {}, true)
        .then((data) => {
          if (active) {
            setOrders(data);
            setError("");
          }
        })
        .catch((e) => {
          if (active) setError(errorText(e));
        })
        .finally(() => {
          if (active) setLoading(false);
        });
    return () => {
      active = false;
    };
  }, [session, revision]);
  return (
    <main className="page">
      <div className="section-heading">
        <div>
          <span className="eyebrow">FROM OUR SHOP TO YOUR DOOR</span>
          <h1>{t("আপনার অর্ডারগুলো")}</h1>
        </div>
        {session && (
          <button
            className="secondary"
            onClick={() => {
              setLoading(true);
              setRevision((n) => n + 1);
            }}
            disabled={loading}
          >
            <RefreshCw size={16} /> {t("রিফ্রেশ")}{" "}
          </button>
        )}
      </div>
      {error && (
        <div role="alert" className="notice error">
          {t(error)}
        </div>
      )}
      {!ready ? (
        <p>{t("অপেক্ষা করুন…")}</p>
      ) : !session ? (
        <Link className="button" href="/account">
          {" "}
          {t("অর্ডার দেখতে লগইন করুন")}{" "}
        </Link>
      ) : loading ? (
        <p>{t("অর্ডার আসছে…")}</p>
      ) : !orders.length ? (
        <div className="empty panel">
          <Package size={42} />
          <h2>{t("এখনো কোনো অর্ডার নেই")}</h2>
          <Link className="button" href="/">
            {" "}
            {t("পণ্য দেখুন")}{" "}
          </Link>
        </div>
      ) : (
        <div className="order-list">
          {orders.map((o) => (
            <article key={o.id} className="panel order-card">
              <div className="section-heading">
                <div>
                  <h2>{o.id}</h2>
                  <small className="muted">{dateTime(o.created_at)}</small>
                </div>
                <span className={`status ${o.status}`}>
                  {t(statuses[o.status] || o.status)}
                </span>
              </div>
              {o.items?.map((i) => (
                <div className="total-line" key={i.product_id}>
                  <span>
                    {productName(i)} × {i.qty}
                  </span>
                  <strong>{money(i.qty * i.unit_price_bdt)}</strong>
                </div>
              ))}
              <div className="total-line grand-total">
                <span>{t("ডেলিভারিসহ মোট")}</span>
                <strong>{money(o.total_bdt)}</strong>
              </div>
              <p>{o.address}</p>
              <small className="muted">
                {o.payment_method.toUpperCase()} ·{" "}
                {o.payment_status === "paid"
                  ? "Demo / paid"
                  : t("ডেলিভারির সময় পরিশোধ")}{" "}
                · {o.courier_status}
              </small>
              <p className="order-help">
                {" "}
                {t(
                  "পরিবর্তন বা সাহায্য লাগলে কথাবটকে অর্ডার নম্বরটি বলুন।",
                )}{" "}
              </p>
            </article>
          ))}
        </div>
      )}
    </main>
  );
}
