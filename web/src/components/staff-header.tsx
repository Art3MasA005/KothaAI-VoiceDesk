"use client";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { ExternalLink, LogOut, ShieldCheck } from "lucide-react";
import { LanguageSwitch } from "./language-switch";
import { useLanguage } from "./language";
import { useStore } from "./providers";
import { supabase } from "@/lib/supabase";
import { errorText } from "@/lib/api";

export function StaffHeader() {
  const { t } = useLanguage();
  const { session } = useStore();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  async function signOut() {
    setBusy(true);
    setError("");
    try {
      const { error } = await supabase("staff").auth.signOut({
        scope: "local",
      });
      if (error) throw error;
      router.replace("/admin/login");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <>
      <header className="staff-header">
        <a className="brand" href="/" target="_blank" rel="noopener noreferrer">
          <span className="brand-icon">
            <ShieldCheck size={24} />
          </span>
          <span>
            {t("দেশি বাজার")}
            <small>STAFF WORKSPACE</small>
          </span>
        </a>
        <div className="staff-header-actions">
          <a
            href="/"
            target="_blank"
            rel="noopener noreferrer"
            className="text-link"
          >
            {t("দোকান দেখুন")} <ExternalLink size={15} />
          </a>
          <LanguageSwitch />
          {session && (
            <button className="secondary" disabled={busy} onClick={signOut}>
              <LogOut size={16} />
              {t("লগআউট")}
            </button>
          )}
        </div>
      </header>
      {error && (
        <p role="alert" className="notice error staff-header-error">
          {t(error)}
        </p>
      )}
    </>
  );
}
