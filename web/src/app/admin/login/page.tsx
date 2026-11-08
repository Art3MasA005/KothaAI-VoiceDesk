"use client";
import Link from "next/link";
import { useState } from "react";
import { useRouter } from "next/navigation";
import { ArrowUpRight, ShieldCheck } from "lucide-react";
import { supabase } from "@/lib/supabase";
import { errorText } from "@/lib/api";
import { useLanguage } from "@/components/language";
import { useStore } from "@/components/providers";

export default function StaffLogin() {
  const { t } = useLanguage();
  const { session } = useStore();
  const router = useRouter();
  const [busy, setBusy] = useState(false);
  const [error, setError] = useState("");
  const isStaff = ["admin", "viewer"].includes(
    session?.user.app_metadata.role || "",
  );
  async function signIn(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    const form = new FormData(event.currentTarget);
    try {
      const client = supabase("staff");
      const { data, error } = await client.auth.signInWithPassword({
        email: String(form.get("email")).trim(),
        password: String(form.get("password")),
      });
      if (error) throw error;
      if (!["admin", "viewer"].includes(data.user?.app_metadata.role || "")) {
        await client.auth.signOut({ scope: "local" });
        throw new Error(
          t(
            "এই অ্যাকাউন্টে staff access নেই। অ্যাডমিন অ্যাকাউন্ট দিয়ে লগইন করুন।",
          ),
        );
      }
      router.replace("/admin");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="page narrow staff-login">
      <span className="staff-login-icon">
        <ShieldCheck size={31} />
      </span>
      <span className="eyebrow">DESHI BAZAR / STAFF</span>
      <h1>{t("Staff লগইন")}</h1>
      <p className="muted">
        {t("অর্ডার, কথোপকথন ও অনুমোদন এখান থেকে পরিচালনা করুন।")}
      </p>
      {error && (
        <div className="notice error" role="alert">
          {t(error)}
        </div>
      )}
      {isStaff && (
        <div className="notice">
          <p>
            {t("আপনি লগইন আছেন")}: {session?.user.email}
          </p>
          <Link className="text-link" href="/admin">
            {t("অ্যাডমিন প্যানেল খুলুন")} <ArrowUpRight size={16} />
          </Link>
        </div>
      )}
      <form className="panel form" onSubmit={signIn}>
        <label>
          {t("ইমেইল")}
          <input
            type="email"
            name="email"
            required
            autoComplete="username"
            defaultValue={process.env.NEXT_PUBLIC_STAFF_LOGIN_EMAIL || ""}
            disabled={busy}
          />
        </label>
        <label>
          {t("পাসওয়ার্ড")}
          <input
            type="password"
            name="password"
            minLength={8}
            required
            autoComplete="current-password"
            disabled={busy}
          />
        </label>
        <button className="button" disabled={busy}>
          {t(busy ? "অপেক্ষা করুন…" : "অ্যাডমিন প্যানেলে লগইন করুন")}
          <ArrowUpRight size={18} />
        </button>
        <small className="muted">
          {t("এই window-র staff login দোকানের customer login থেকে আলাদা।")}
        </small>
      </form>
    </main>
  );
}
