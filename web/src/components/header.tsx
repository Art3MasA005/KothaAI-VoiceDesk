"use client";
import { useLanguage } from "@/components/language";
import Link from "next/link";
import {
  ShoppingBag,
  ArrowUpRight,
  UserRound,
  ShoppingBasket,
} from "lucide-react";
import { useStore } from "./providers";
import { usePathname } from "next/navigation";
import { isStaffPath } from "@/lib/auth-scope";
import { StaffHeader } from "./staff-header";
import { LanguageSwitch } from "./language-switch";
export function Header() {
  const { t } = useLanguage();
  const { cart, session } = useStore();
  const pathname = usePathname();
  if (isStaffPath(pathname)) return <StaffHeader />;
  return (
    <>
      <div className="topbar">
        {" "}
        {t("দেশজ পছন্দ, প্রতিদিনের আনন্দ")}{" "}
        <span>{t("ঢাকায় ডেলিভারি ৳৬০ · ঢাকার বাইরে ৳১২০")}</span>
      </div>
      <header className="header">
        <Link href="/" className="brand">
          <span className="brand-icon">
            <ShoppingBasket size={25} />
          </span>
          <span>
            {" "}
            {t("দেশি বাজার")}
            <small>DESHI BAZAR</small>
          </span>
        </Link>
        <nav aria-label={t("প্রধান নেভিগেশন")}>
          <Link href="/">{t("কেনাকাটা")}</Link>
          <Link href="/orders">{t("আমার অর্ডার")}</Link>
          <a
            href="/admin/login"
            target="_blank"
            rel="noopener noreferrer"
            className="staff-link"
            aria-label={t("Staff লগইন আলাদা window-তে খুলুন")}
            onClick={(event) => {
              if (
                event.metaKey ||
                event.ctrlKey ||
                event.shiftKey ||
                event.altKey
              )
                return;
              event.preventDefault();
              window.open(
                "/admin/login",
                "_blank",
                "popup=yes,width=1200,height=850,noopener,noreferrer",
              );
            }}
          >
            Staff <ArrowUpRight size={13} />
          </a>
        </nav>
        <div className="header-actions">
          <LanguageSwitch />
          <Link href="/account" className="icon-link">
            <UserRound size={20} />
            <span>{session ? t("অ্যাকাউন্ট") : t("লগইন")}</span>
          </Link>
          <Link href="/cart" className="cart-link">
            <ShoppingBag size={19} />
            <span>{t("ব্যাগ")}</span>
            <b>{cart.reduce((n, i) => n + i.qty, 0)}</b>
          </Link>
        </div>
      </header>
    </>
  );
}
