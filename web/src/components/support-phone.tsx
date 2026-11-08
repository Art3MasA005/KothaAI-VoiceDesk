"use client";
import { Phone } from "lucide-react";
import { useLanguage } from "./language";

export function SupportPhone() {
  const { t } = useLanguage();
  const phone = (process.env.NEXT_PUBLIC_SUPPORT_PHONE || "").trim();
  const dial = phone.replace(/[^+\d]/g, "");
  if (!/^\+?\d{7,15}$/.test(dial)) return null;
  return (
    <a className="support-phone" href={`tel:${dial}`}>
      <Phone size={14} />
      <span>
        {t("ফোনে সহায়তা")}: {phone}
      </span>
    </a>
  );
}
