"use client";
import { useLanguage } from "./language";
import { usePathname } from "next/navigation";
import { isStaffPath } from "@/lib/auth-scope";
import { SupportPhone } from "./support-phone";
export function Footer() {
  const { t } = useLanguage();
  const pathname = usePathname();
  if (isStaffPath(pathname)) return null;
  return (
    <footer>
      <SupportPhone />
      <span className="brand">{t("দেশি বাজার")}</span>
      <p>{t("আপনার প্রতিদিনের দোকান। আপনার ভাষায় পাশে।")}</p>
      <small>
        {t(
          "KothaBot portfolio demo · অনলাইন পেমেন্টে প্রকৃত টাকা নেওয়া হয় না।",
        )}
      </small>
    </footer>
  );
}
