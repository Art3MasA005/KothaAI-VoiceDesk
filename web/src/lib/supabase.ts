import { createClient, type SupabaseClient } from "@supabase/supabase-js";
import { isStaffPath, authOptions, type AuthScope } from "./auth-scope";
const instances: Partial<Record<AuthScope, SupabaseClient>> = {};
export function supabase(
  scope: AuthScope = typeof window !== "undefined" &&
  isStaffPath(window.location.pathname)
    ? "staff"
    : "customer",
) {
  const url = process.env.NEXT_PUBLIC_SUPABASE_URL;
  const key = process.env.NEXT_PUBLIC_SUPABASE_ANON_KEY;
  if (!url || !key)
    throw new Error(
      "এই মুহূর্তে দোকানের সাথে সংযোগ করা যাচ্ছে না। পরে আবার চেষ্টা করুন।",
    );
  instances[scope] ??= createClient(url, key, {
    auth: authOptions(
      scope,
      typeof window !== "undefined" ? window.sessionStorage : undefined,
    ),
  });
  return instances[scope];
}
