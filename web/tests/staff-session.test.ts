import { test } from "node:test";
import assert from "node:assert/strict";
import { createClient } from "@supabase/supabase-js";
import { authOptions, isStaffPath } from "../src/lib/auth-scope.ts";

test("staff sign-in and sign-out preserve the customer's independent Supabase session", async () => {
  function storage() {
    const entries = new Map<string, string>();
    return {
      entries,
      getItem: (key: string) => entries.get(key) ?? null,
      setItem: (key: string, value: string) => {
        entries.set(key, value);
      },
      removeItem: (key: string) => {
        entries.delete(key);
      },
    };
  }
  const customerStorage = storage();
  const staffStorage = storage();
  const customerId = "11111111-1111-4111-8111-111111111111";
  const staffId = "22222222-2222-4222-8222-222222222222";
  const token = (id: string) =>
    [
      Buffer.from(JSON.stringify({ alg: "HS256", typ: "JWT" })).toString(
        "base64url",
      ),
      Buffer.from(
        JSON.stringify({ sub: id, exp: Math.floor(Date.now() / 1000) + 3600 }),
      ).toString("base64url"),
      "c2ln",
    ].join(".");
  const mockFetch: typeof fetch = async (input, init) => {
    if (String(input).includes("/logout"))
      return new Response(null, { status: 204 });
    const jwt = new Headers(init?.headers).get("Authorization")!.slice(7);
    const id = JSON.parse(
      Buffer.from(jwt.split(".")[1], "base64url").toString(),
    ).sub;
    return Response.json({
      id,
      aud: "authenticated",
      app_metadata: { role: id === staffId ? "admin" : null },
    });
  };
  const customer = createClient(
    "https://project.supabase.co",
    "public-test-key",
    {
      global: { fetch: mockFetch },
      auth: {
        ...authOptions("customer"),
        storage: customerStorage,
        autoRefreshToken: false,
      },
    },
  );
  const staff = createClient("https://project.supabase.co", "public-test-key", {
    global: { fetch: mockFetch },
    auth: { ...authOptions("staff", staffStorage), autoRefreshToken: false },
  });
  assert.equal(
    (
      await customer.auth.setSession({
        access_token: token(customerId),
        refresh_token: "customer-refresh",
      })
    ).error,
    null,
  );
  const before = [...customerStorage.entries];
  assert.equal(
    (
      await staff.auth.setSession({
        access_token: token(staffId),
        refresh_token: "staff-refresh",
      })
    ).error,
    null,
  );
  assert.deepEqual([...customerStorage.entries], before);
  assert.equal(
    (await customer.auth.getSession()).data.session?.user.id,
    customerId,
  );
  assert.equal((await staff.auth.getSession()).data.session?.user.id, staffId);
  assert.equal((await staff.auth.signOut({ scope: "local" })).error, null);
  assert.equal((await staff.auth.getSession()).data.session, null);
  assert.deepEqual([...customerStorage.entries], before);
  assert.equal(
    (await customer.auth.getSession()).data.session?.user.id,
    customerId,
  );
});

test("only the admin route family uses the staff session", () => {
  assert.equal(isStaffPath("/admin"), true);
  assert.equal(isStaffPath("/admin/login"), true);
  assert.equal(isStaffPath("/account"), false);
  assert.equal(isStaffPath("/administrator"), false);
});
