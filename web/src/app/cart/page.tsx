"use client";
import { useLanguage } from "@/components/language";
import Link from "next/link";
import { useEffect, useRef, useState } from "react";
import { CheckCircle2, Minus, Plus, ShoppingBag, Trash2 } from "lucide-react";
import { useStore } from "@/components/providers";
import { ProductPhoto } from "@/components/product-photo";
import { api, ApiError, errorText } from "@/lib/api";
import type { Product, Profile, Order } from "@/lib/types";

export default function Cart() {
  const { t, money, productName } = useLanguage();
  const { cart, setQty, clearCart, session, ready } = useStore();
  const [products, setProducts] = useState<Product[]>([]);
  const [profile, setProfile] = useState<Profile | null>(null);
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [method, setMethod] = useState("cod");
  const [placed, setPlaced] = useState<Order | null>(null);
  const inFlight = useRef(false);
  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const data = await api<Product[]>("/api/shop/catalog");
        if (active) setProducts(data);
      } catch (e) {
        if (active) setError(errorText(e));
      }
    };
    void load();
    const tick = setInterval(() => {
      if (document.visibilityState === "visible") void load();
    }, 15000);
    window.addEventListener("focus", load);
    return () => {
      active = false;
      clearInterval(tick);
      window.removeEventListener("focus", load);
    };
  }, []);
  useEffect(() => {
    let active = true;
    if (session)
      api<Profile>("/api/shop/profile", {}, true)
        .then((p) => {
          if (active) setProfile(p);
        })
        .catch((e) => {
          if (
            active &&
            !(e instanceof ApiError && e.code === "PROFILE_REQUIRED")
          )
            setError(errorText(e));
        });
    return () => {
      active = false;
    };
  }, [session]);
  const subtotal = cart.reduce(
    (sum, i) =>
      sum +
      (products.find((p) => p.id === i.product_id)?.price_bdt || 0) * i.qty,
    0,
  );
  const freeDelivery = cart.some((i) =>
    products.some((p) => p.id === i.product_id && p.free_delivery),
  );
  const delivery = freeDelivery
    ? 0
    : profile && ["dhaka", "ঢাকা"].includes(profile.city.trim().toLowerCase())
      ? 60
      : 120;
  const unavailable = cart.some(
    (i) => !products.some((p) => p.id === i.product_id && p.stock >= i.qty),
  );
  async function checkout(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    if (inFlight.current) return;
    inFlight.current = true;
    setBusy(true);
    setError("");
    const form = new FormData(event.currentTarget);
    const payload = {
      items: cart,
      address: form.get("address"),
      payment_method: method,
    };
    const body = JSON.stringify({
      ...payload,
      expected_total_bdt: subtotal + delivery,
    });
    // A refreshed quote must reuse the same checkout attempt after an ambiguous network failure.
    const fingerprint = `${session?.user.id}:${JSON.stringify(payload)}`;
    try {
      const previous = JSON.parse(
        sessionStorage.getItem("checkout-attempt") || "null",
      );
      const key =
        previous?.fingerprint === fingerprint
          ? previous.key
          : crypto.randomUUID();
      sessionStorage.setItem(
        "checkout-attempt",
        JSON.stringify({ fingerprint, key }),
      );
      const result = await api<{ order: Order }>(
        "/api/shop/orders",
        { method: "POST", body, headers: { "Idempotency-Key": key } },
        true,
      );
      setPlaced(result.order);
      clearCart();
      sessionStorage.removeItem("checkout-attempt");
    } catch (e) {
      setError(errorText(e));
      if (e instanceof ApiError && e.code === "PRICE_CHANGED") {
        try {
          setProducts(await api<Product[]>("/api/shop/catalog"));
        } catch {
          /* Keep the review message visible. */
        }
      }
    } finally {
      setBusy(false);
      inFlight.current = false;
    }
  }
  if (placed)
    return (
      <main className="page narrow">
        <div className="success-icon">
          <CheckCircle2 size={48} />
        </div>
        <h1>{t("অর্ডার হয়ে গেছে!")}</h1>
        <p>{t("আপনার অর্ডার নম্বর")}</p>
        <h2 className="order-number">{placed.id}</h2>
        <p>
          {" "}
          {t("মোট")} {money(placed.total_bdt)} ·{" "}
          {placed.payment_method === "cod"
            ? t("ক্যাশ অন ডেলিভারি")
            : t("Demo payment সম্পন্ন · কোনো টাকা নেওয়া হয়নি")}
        </p>
        <div className="notice">
          {" "}
          {t(
            "কথাবটকে এই অর্ডার নম্বর এবং ফোনের শেষ চার সংখ্যা বলুন। এক অর্ডারের নির্দিষ্ট পণ্যের quantity বদলাতেও সাহায্য করবে।",
          )}{" "}
        </div>
        <Link href="/orders" className="button">
          {" "}
          {t("অর্ডারের বিস্তারিত দেখুন")}{" "}
        </Link>
      </main>
    );
  return (
    <main className="page">
      <span className="eyebrow">GOOD THINGS IN YOUR BAG</span>
      <h1>{t("আপনার কেনাকাটার ব্যাগ")}</h1>
      {error && (
        <div className="notice error" role="alert">
          {t(error)}
        </div>
      )}
      {!cart.length ? (
        <div className="empty panel">
          <ShoppingBag size={45} />
          <h2>{t("ব্যাগে এখনো কিছু নেই")}</h2>
          <p>{t("পছন্দের পণ্যগুলো এখানে জমা করুন।")}</p>
          <Link href="/" className="button">
            {" "}
            {t("কেনাকাটা শুরু করুন")}{" "}
          </Link>
        </div>
      ) : (
        <div className="checkout-grid">
          <div>
            <div className="panel cart-items">
              {cart.map((i) => {
                const p = products.find((p) => p.id === i.product_id);
                return (
                  <article className="cart-item" key={i.product_id}>
                    <div className="cart-thumb">
                      <ProductPhoto
                        id={i.product_id}
                        name={(p ? productName(p) : undefined) || t("পণ্য")}
                        url={p?.image_url}
                      />
                    </div>
                    <div className="grow">
                      <h3>
                        {(p ? productName(p) : undefined) ||
                          `${t("পণ্য")} #${i.product_id}`}
                      </h3>
                      <small>
                        {p ? money(p.price_bdt) : t("দাম লোড হচ্ছে…")}{" "}
                        {t("/ টি")}{" "}
                      </small>
                      {p && p.stock < i.qty && (
                        <p className="error-text">
                          {" "}
                          {t("স্টকে")} {p.stock}{" "}
                          {t("টি আছে। পরিমাণ কমান।")}{" "}
                        </p>
                      )}
                      <div className="quantity">
                        <button
                          aria-label={t("পরিমাণ কমান")}
                          disabled={busy}
                          onClick={() => setQty(i.product_id, i.qty - 1)}
                        >
                          <Minus size={14} />
                        </button>
                        <span>{i.qty}</span>
                        <button
                          aria-label={t("পরিমাণ বাড়ান")}
                          disabled={
                            busy || i.qty >= Math.min(10, p?.stock || 0)
                          }
                          onClick={() => setQty(i.product_id, i.qty + 1)}
                        >
                          <Plus size={14} />
                        </button>
                      </div>
                    </div>
                    <strong>{money((p?.price_bdt || 0) * i.qty)}</strong>
                    <button
                      aria-label={t("পণ্য সরান")}
                      className="icon-button"
                      disabled={busy}
                      onClick={() => setQty(i.product_id, 0)}
                    >
                      <Trash2 size={18} />
                    </button>
                  </article>
                );
              })}
            </div>
            <Link href="/" className="text-link">
              {" "}
              {t("← আরও পণ্য দেখুন")}{" "}
            </Link>
          </div>
          <aside className="panel checkout">
            <h2>{t("অর্ডারের হিসাব")}</h2>
            <div className="total-line">
              <span>{t("পণ্যের মূল্য")}</span>
              <strong>{money(subtotal)}</strong>
            </div>
            <div className="total-line">
              <span>
                {" "}
                {t("ডেলিভারি")}
                {profile ? ` · ${profile.city}` : ` ${t("(শহর অনুযায়ী)")}`}
              </span>
              <span>
                {freeDelivery
                  ? t("ফ্রি ডেলিভারি")
                  : profile
                    ? money(delivery)
                    : t("৳৬০–১২০")}
              </span>
            </div>
            <div className="total-line grand-total">
              <span>{profile ? t("সর্বমোট") : t("ডেলিভারি ছাড়া")}</span>
              <strong>{money(subtotal + (profile ? delivery : 0))}</strong>
            </div>
            {!ready ? (
              <p>{t("অপেক্ষা করুন…")}</p>
            ) : !session ? (
              <Link href="/account" className="button">
                {" "}
                {t("অর্ডার করতে লগইন করুন")}{" "}
              </Link>
            ) : !profile ? (
              <Link href="/account" className="button">
                {" "}
                {t("আগে নাম, ফোন ও শহর দিন")}{" "}
              </Link>
            ) : (
              <form className="form" onSubmit={checkout}>
                <p className="muted">
                  {profile.name} · {profile.phone}
                </p>
                <label>
                  {" "}
                  {t("সম্পূর্ণ ডেলিভারি ঠিকানা")}{" "}
                  <textarea
                    name="address"
                    minLength={10}
                    maxLength={200}
                    placeholder={t("বাসা, রোড, এলাকা, শহর")}
                    required
                    disabled={busy}
                  />
                </label>
                <fieldset>
                  <legend>{t("পেমেন্টের মাধ্যম")}</legend>
                  {[
                    ["cod", t("ক্যাশ অন ডেলিভারি")],
                    ["bkash", "bKash · demo"],
                    ["nagad", "Nagad · demo"],
                  ].map(([value, label]) => (
                    <label className="radio" key={value}>
                      <input
                        type="radio"
                        name="payment"
                        value={value}
                        checked={method === value}
                        onChange={() => setMethod(value)}
                        disabled={busy}
                      />
                      {t(label)}
                    </label>
                  ))}
                </fieldset>
                {method !== "cod" && (
                  <div className="notice">
                    {" "}
                    {t(
                      "এটি demo payment। কোনো টাকা নেওয়া হবে না; অর্ডারটি demo-paid হিসেবে সংরক্ষণ হবে। PIN বা OTP দেবেন না।",
                    )}{" "}
                  </div>
                )}
                <button className="button" disabled={busy || unavailable}>
                  {busy
                    ? t("অর্ডার হচ্ছে…")
                    : method === "cod"
                      ? t("অর্ডার নিশ্চিত করুন")
                      : t("Demo payment ও অর্ডার করুন")}
                </button>
                <small className="muted">
                  {" "}
                  {t("চূড়ান্ত দাম ও stock সার্ভার যাচাই করবে।")}{" "}
                </small>
              </form>
            )}
          </aside>
        </div>
      )}
    </main>
  );
}
