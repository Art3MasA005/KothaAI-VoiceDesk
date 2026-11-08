export type AuthScope = "customer" | "staff";

export function isStaffPath(pathname: string): boolean {
  return pathname === "/admin" || pathname.startsWith("/admin/");
}

export const STAFF_AUTH_STORAGE_KEY = "deshi-bazar-staff-auth";

export function authOptions(
  scope: AuthScope,
  staffStorage?: Pick<Storage, "getItem" | "setItem" | "removeItem">,
) {
  return scope === "staff"
    ? {
        storageKey: STAFF_AUTH_STORAGE_KEY,
        storage: staffStorage,
        detectSessionInUrl: false,
      }
    : undefined;
}
