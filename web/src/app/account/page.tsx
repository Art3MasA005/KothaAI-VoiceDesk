"use client";
import { useLanguage } from "@/components/language";
import Link from "next/link";
import { useEffect, useState } from "react";
import { LogOut, ShieldCheck } from "lucide-react";
import { useStore } from "@/components/providers";
import { supabase } from "@/lib/supabase";
import { api, ApiError, errorText } from "@/lib/api";
import type { Profile } from "@/lib/types";

export default function Account() {
  const { t } = useLanguage();
  const { session, ready } = useStore();
  const [mode, setMode] = useState("login");
  const [message, setMessage] = useState("");
  const [error, setError] = useState("");
  const [busy, setBusy] = useState(false);
  const [profile, setProfile] = useState<Profile | null>(null);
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
  async function authenticate(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    const form = new FormData(event.currentTarget);
    const credentials = {
      email: String(form.get("email")),
      password: String(form.get("password")),
    };
    try {
      const result =
        mode === "login"
          ? await supabase().auth.signInWithPassword(credentials)
          : await supabase().auth.signUp({
              ...credentials,
              options: { emailRedirectTo: `${location.origin}/account` },
            });
      if (result.error) throw result.error;
      if (mode === "signup")
        setMessage("ইমেইলের confirmation link-এ ক্লিক করুন, তারপর লগইন করুন।");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  async function save(event: React.FormEvent<HTMLFormElement>) {
    event.preventDefault();
    setBusy(true);
    setError("");
    setMessage("");
    const form = new FormData(event.currentTarget);
    try {
      setProfile(
        await api<Profile>(
          "/api/shop/profile",
          {
            method: "PUT",
            body: JSON.stringify({
              name: form.get("name"),
              phone: form.get("phone"),
              city: form.get("city"),
            }),
          },
          true,
        ),
      );
      setMessage("আপনার তথ্য সংরক্ষণ হয়েছে। এবার অর্ডার করতে পারেন।");
    } catch (e) {
      setError(errorText(e));
    } finally {
      setBusy(false);
    }
  }
  return (
    <main className="page narrow">
      <span className="eyebrow">YOUR LITTLE CORNER</span>
      <h1>{session ? t("আপনার অ্যাকাউন্ট") : t("দেশি বাজারে স্বাগতম")}</h1>
      <p className="muted">
        {t("একটি অ্যাকাউন্টে আপনার কেনাকাটা ও অর্ডারের খবর।")}
      </p>
      {error && (
        <div role="alert" className="notice error">
          {t(error)}
        </div>
      )}
      {message && (
        <div role="status" className="notice">
          {t(message)}
        </div>
      )}
      {!ready ? (
        <p>{t("অপেক্ষা করুন…")}</p>
      ) : session ? (
        <>
          <div className="account-email">
            <ShieldCheck size={18} />
            {session.user.email}
          </div>
          <form
            key={profile?.phone || "new"}
            className="panel form"
            onSubmit={save}
          >
            <label>
              {" "}
              {t("আপনার নাম")}{" "}
              <input
                name="name"
                minLength={2}
                maxLength={60}
                defaultValue={profile?.name}
                required
                autoComplete="name"
              />
            </label>
            <label>
              {" "}
              {t("মোবাইল নম্বর")}{" "}
              <input
                name="phone"
                type="tel"
                defaultValue={profile?.phone}
                placeholder="01XXXXXXXXX"
                required
                autoComplete="tel"
              />
            </label>
            <label>
              {" "}
              {t("শহর")}{" "}
              <input
                name="city"
                minLength={2}
                maxLength={40}
                defaultValue={profile?.city}
                placeholder={t("Dhaka / ঢাকা")}
                required
                autoComplete="address-level2"
              />
            </label>
            <button className="button" disabled={busy}>
              {busy ? t("সংরক্ষণ হচ্ছে…") : t("তথ্য সংরক্ষণ করুন")}
            </button>
            <Link className="text-link" href="/cart">
              {" "}
              {t("ব্যাগে ফিরে যান →")}{" "}
            </Link>
          </form>
          <button
            className="text-button"
            onClick={async () => {
              try {
                await supabase().auth.signOut();
                setProfile(null);
              } catch (e) {
                setError(errorText(e));
              }
            }}
          >
            <LogOut size={16} /> {t("লগআউট")}{" "}
          </button>
        </>
      ) : (
        <>
          <div className="tabs">
            <button
              className={mode === "login" ? "active" : ""}
              onClick={() => setMode("login")}
            >
              {" "}
              {t("লগইন")}{" "}
            </button>
            <button
              className={mode === "signup" ? "active" : ""}
              onClick={() => setMode("signup")}
            >
              {" "}
              {t("নতুন অ্যাকাউন্ট")}{" "}
            </button>
          </div>
          <form className="panel form" onSubmit={authenticate}>
            <label>
              {" "}
              {t("ইমেইল")}{" "}
              <input name="email" type="email" required autoComplete="email" />
            </label>
            <label>
              {" "}
              {t("পাসওয়ার্ড")}{" "}
              <input
                name="password"
                type="password"
                minLength={8}
                required
                autoComplete={
                  mode === "login" ? "current-password" : "new-password"
                }
              />
            </label>
            <button className="button" disabled={busy}>
              {busy
                ? t("অপেক্ষা করুন…")
                : mode === "login"
                  ? t("লগইন করুন")
                  : t("অ্যাকাউন্ট তৈরি করুন")}
            </button>
            <small className="muted">
              {" "}
              {t("অর্ডার করার আগে ইমেইল নিশ্চিত করা প্রয়োজন।")}{" "}
            </small>
          </form>
        </>
      )}
    </main>
  );
}
