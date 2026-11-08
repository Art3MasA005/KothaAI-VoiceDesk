"use client";
import { useLanguage } from "@/components/language";
import { useEffect, useState } from "react";
import { ProductPhoto } from "./product-photo";
import {
  ArrowDown,
  ArrowUpRight,
  Check,
  Headphones,
  Search,
  ShieldCheck,
  ShoppingBag,
  Star,
  Truck,
} from "lucide-react";
import { api, errorText } from "@/lib/api";
import type { Product } from "@/lib/types";
import { useStore } from "./providers";

export function Catalog() {
  const { t, money, productName, productDescription, language } = useLanguage();
  const [products, setProducts] = useState<Product[]>([]);
  const [error, setError] = useState("");
  const [loading, setLoading] = useState(true);
  const [query, setQuery] = useState("");
  const [category, setCategory] = useState("সব পণ্য");
  const [sort, setSort] = useState("default");
  const [detail, setDetail] = useState<Product | null>(null);
  const { cart, setQty } = useStore();
  useEffect(() => {
    let active = true;
    const load = async () => {
      try {
        const data = await api<Product[]>("/api/shop/catalog");
        if (active) {
          setProducts(data);
          setError("");
        }
      } catch (e) {
        if (active) setError(errorText(e));
      } finally {
        if (active) setLoading(false);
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
  const categories = [
    "সব পণ্য",
    ...new Set(products.map((p) => p.category).filter(Boolean)),
  ];
  const labels: Record<string, string> = {
    clothing: "পোশাক",
    electronics: "ইলেকট্রনিক্স",
    grocery: "নিত্যপণ্য",
    accessories: "অ্যাক্সেসরিজ",
  };
  const shown = products
    .filter(
      (p) =>
        (category === "সব পণ্য" || p.category === category) &&
        `${p.name_bn} ${p.name_en}`.toLowerCase().includes(query.toLowerCase()),
    )
    .sort((a, b) =>
      sort === "low"
        ? a.price_bdt - b.price_bdt
        : sort === "high"
          ? b.price_bdt - a.price_bdt
          : a.id - b.id,
    );
  function add(p: Product) {
    setQty(
      p.id,
      Math.min(
        p.stock,
        (cart.find((i) => i.product_id === p.id)?.qty || 0) + 1,
      ),
    );
  }
  return (
    <main className="shop-main">
      <section className="hero">
        <div className="hero-copy">
          <span className="eyebrow">
            <span className="dot" /> {t("ছোট ছোট পছন্দে, ঘর হোক আপন")}{" "}
          </span>
          <h1>
            {" "}
            {t("প্রতিদিনের প্রয়োজন।")} <br />
            <em>{t("একটু দেশি ছোঁয়া।")}</em>
          </h1>
          <p>
            {" "}
            {t("পছন্দের পোশাক থেকে ঘরের নিত্যপণ্য—সব এক জায়গায়।")} <br />{" "}
            {t("নিশ্চিন্তে কিনুন, বাংলায় কথা বলুন।")}{" "}
          </p>
          <a href="#products" className="button">
            {" "}
            {t("পণ্য দেখুন")} <ArrowUpRight size={19} />
          </a>
          <span className="hero-note">
            {t("আপনার জন্য বাছাই করা ২৫টি পণ্য")}
          </span>
        </div>
        <div className="hero-art" aria-hidden="true">
          <div className="art-ring" />
          <div className="bag">
            <ShoppingBag strokeWidth={0.8} />
            <span>
              {" "}
              {t("দেশি")} <br /> {t("বাজার")}{" "}
            </span>
            <small>{t("সাথে থাকুক ভালো লাগা")}</small>
          </div>
          <div className="floating-label label-top">
            <ShieldCheck size={18} /> {t("নিজের মতো কেনাকাটা")}{" "}
          </div>
          <div className="floating-label label-bottom">
            <Headphones size={19} />
            <span>
              {" "}
              {t("সাহায্য লাগবে?")}
              <small>{t("বাংলাতেই বলুন।")}</small>
            </span>
            <ArrowUpRight size={18} />
          </div>
          <span className="art-star">✳</span>
        </div>
        <span className="hero-index">01 / EVERYDAY ESSENTIALS</span>
      </section>
      <section className="benefits">
        <span>
          <Truck /> {t("সারা বাংলাদেশে ডেলিভারি")}{" "}
        </span>
        <span>
          <ShieldCheck /> {t("ক্যাশ অন ডেলিভারি")}{" "}
        </span>
        <span>
          <Headphones /> {t("বাংলা AI সহায়তা")}{" "}
        </span>
        <span>
          <ShoppingBag /> {t("এক ব্যাগে সব পছন্দ")}{" "}
        </span>
      </section>
      <section id="products" className="catalog">
        <div className="section-heading">
          <div>
            <span className="eyebrow">THE EVERYDAY COLLECTION</span>
            <h2>
              {" "}
              {t("যা কিছু আপনার প্রয়োজন")}
              <span>{language === "en" ? "." : "।"}</span>
            </h2>
          </div>
          <a href="#product-grid">
            {" "}
            {t("সব পণ্য")} <ArrowDown size={16} />
          </a>
        </div>
        <div className="catalog-tools">
          <div className="tabs">
            {categories.map((c) => (
              <button
                className={c === category ? "active" : ""}
                key={c}
                onClick={() => setCategory(c)}
              >
                {t(labels[c] || c)}
              </button>
            ))}
          </div>
          <div className="search-sort">
            <label className="search">
              <Search size={17} />
              <input
                aria-label={t("পণ্য খুঁজুন")}
                value={query}
                onChange={(e) => setQuery(e.target.value)}
                placeholder={t("কী খুঁজছেন?")}
              />
            </label>
            <select
              aria-label={t("পণ্য সাজান")}
              value={sort}
              onChange={(e) => setSort(e.target.value)}
            >
              <option value="default">{t("বাছাই করা")}</option>
              <option value="low">{t("দাম: কম থেকে বেশি")}</option>
              <option value="high">{t("দাম: বেশি থেকে কম")}</option>
            </select>
          </div>
        </div>
        {error && (
          <div className="notice error" role="alert">
            {t(error)}
            <button className="text-button" onClick={() => location.reload()}>
              {" "}
              {t("আবার চেষ্টা করুন")}{" "}
            </button>
          </div>
        )}
        {loading && <p className="empty">{t("পণ্য আসছে…")}</p>}
        {!loading && !error && !shown.length && (
          <p className="empty">
            {" "}
            {t("এই নামে কোনো পণ্য পাওয়া যায়নি। অন্য নামে খুঁজুন।")}{" "}
          </p>
        )}
        <div id="product-grid" className="product-grid">
          {shown.map((p) => {
            const qty = cart.find((i) => i.product_id === p.id)?.qty || 0;
            return (
              <article className="product" key={p.id}>
                <button
                  className="product-image"
                  onClick={() => setDetail(p)}
                  aria-label={`${productName(p)} — ${t("বিস্তারিত")}`}
                >
                  <ProductPhoto
                    id={p.id}
                    name={productName(p)}
                    url={p.image_url}
                  />
                  {p.compare_at_bdt && (
                    <span className="product-badge">
                      {p.discount_percent
                        ? `${p.discount_percent}% ${t("ছাড়")}`
                        : t("বিশেষ দাম · demo")}
                    </span>
                  )}
                  <span className="product-arrow">
                    <ArrowUpRight size={18} />
                  </span>
                </button>
                <div className="product-meta">
                  <span>{t(labels[p.category] || p.category)}</span>
                  {p.rating_demo && (
                    <span>
                      <Star size={12} fill="currentColor" /> {p.rating_demo}{" "}
                      <small>demo</small>
                    </span>
                  )}
                </div>
                <button className="product-name" onClick={() => setDetail(p)}>
                  {productName(p)}
                </button>
                <p className="english-name">
                  {language === "bn" ? p.name_en : ""}
                </p>
                {p.free_delivery && (
                  <small className="offer-delivery">
                    <Truck size={13} />
                    {t("ফ্রি ডেলিভারি")}
                  </small>
                )}
                <div className="product-bottom">
                  <div>
                    <strong>{money(p.price_bdt)}</strong>
                    {p.compare_at_bdt && <del>{money(p.compare_at_bdt)}</del>}
                  </div>
                  <button
                    className={qty ? "add added" : "add"}
                    onClick={() => add(p)}
                    disabled={p.stock === 0 || qty >= Math.min(10, p.stock)}
                    aria-label={`${t("ব্যাগে যোগ করুন")}: ${productName(p)}`}
                  >
                    {qty ? <Check size={17} /> : <ShoppingBag size={17} />}
                    {p.stock === 0
                      ? t("স্টক শেষ")
                      : qty
                        ? `${t("ব্যাগে")}: ${qty}`
                        : t("ব্যাগে নিন")}
                  </button>
                </div>
              </article>
            );
          })}
        </div>
        <p className="catalog-disclosure">
          {" "}
          {t(
            "পণ্যের ছবি AI-তৈরি ও rating নমুনা। demo চিহ্নিত কাটা দাম নমুনা; % ছাড় সক্রিয় অফার।",
          )}{" "}
        </p>
      </section>
      <section className="help-banner">
        <div>
          <span className="eyebrow">MEET KOTHABOT</span>
          <h2>{t("দোকান অনলাইনে। কথাটা হোক আপন ভাষায়।")}</h2>
          <p>
            {" "}
            {t(
              "অর্ডারের খবর, পণ্য পরিবর্তন বা যেকোনো প্রশ্ন—পাশের সহায়তা বাটনে কথা বলুন।",
            )}{" "}
          </p>
        </div>
        <Headphones size={68} strokeWidth={1} />
      </section>
      {detail && (
        <div className="modal-backdrop" onClick={() => setDetail(null)}>
          <section
            className="modal"
            role="dialog"
            aria-modal="true"
            aria-label={productName(detail)}
            onClick={(e) => e.stopPropagation()}
          >
            <button className="close" autoFocus onClick={() => setDetail(null)}>
              {" "}
              {t("বন্ধ করুন ×")}{" "}
            </button>
            <span className="eyebrow">{detail.name_en}</span>
            <h2>{productName(detail)}</h2>
            <div className="product-image detail-photo">
              <ProductPhoto
                id={detail.id}
                name={productName(detail)}
                url={detail.image_url}
              />
            </div>
            <small className="muted">{t("AI-তৈরি demo ছবি")}</small>
            <p>{productDescription(detail)}</p>
            <h3>{money(detail.price_bdt)}</h3>
            {detail.free_delivery && (
              <p className="offer-delivery">{t("ফ্রি ডেলিভারি")}</p>
            )}
            <p>
              {t("স্টকে আছে")} {detail.stock} {t("টি")}
            </p>
            <button
              className="button"
              disabled={!detail.stock}
              onClick={() => {
                add(detail);
                setDetail(null);
              }}
            >
              {" "}
              {t("ব্যাগে যোগ করুন")} <ShoppingBag size={18} />
            </button>
          </section>
        </div>
      )}
    </main>
  );
}
