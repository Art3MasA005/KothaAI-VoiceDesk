import { supabase } from "./supabase";
import { currentLanguage, translate } from "./i18n";
export class ApiError extends Error {
  constructor(
    public code: string,
    message: string,
  ) {
    super(message);
  }
}
export async function api<T>(
  path: string,
  init: RequestInit = {},
  authenticated = false,
): Promise<T> {
  const headers = new Headers(init.headers);
  if (init.body) headers.set("Content-Type", "application/json");
  if (authenticated) {
    const { data } = await supabase().auth.getSession();
    if (!data.session) throw new ApiError("SIGN_IN_REQUIRED", "আগে লগইন করুন।");
    headers.set("Authorization", `Bearer ${data.session.access_token}`);
  }
  const response = await fetch(path, {
    ...init,
    headers,
    credentials: "same-origin",
    cache: "no-store",
  });
  const data = await response.json().catch(() => ({}));
  if (!response.ok)
    throw new ApiError(
      data.code || "UNAVAILABLE",
      (currentLanguage() === "en" ? data.say_en : data.say_bn) ||
        translate(
          "সংযোগ পাওয়া যাচ্ছে না। আবার চেষ্টা করুন।",
          currentLanguage(),
        ),
    );
  return data as T;
}
export const errorText = (e: unknown) =>
  e instanceof Error
    ? translate(e.message, currentLanguage())
    : translate("একটি সমস্যা হয়েছে। আবার চেষ্টা করুন।", currentLanguage());
