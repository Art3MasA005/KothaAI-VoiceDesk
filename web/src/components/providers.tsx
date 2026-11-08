"use client";
import {
  createContext,
  useContext,
  useEffect,
  useState,
  type ReactNode,
} from "react";
import type { Session } from "@supabase/supabase-js";
import { supabase } from "@/lib/supabase";
import { parseCart, changeQuantity, type CartLine } from "@/lib/cart";
import { usePathname } from "next/navigation";
import { isStaffPath, type AuthScope } from "@/lib/auth-scope";

type Context = {
  session: Session | null;
  ready: boolean;
  cart: CartLine[];
  setQty: (id: number, qty: number) => void;
  clearCart: () => void;
};
const Store = createContext<Context | null>(null);
export function Providers({ children }: { children: ReactNode }) {
  const scope = isStaffPath(usePathname()) ? "staff" : "customer";
  return (
    <ScopedProviders key={scope} scope={scope}>
      {children}
    </ScopedProviders>
  );
}
function ScopedProviders({
  children,
  scope,
}: {
  children: ReactNode;
  scope: AuthScope;
}) {
  const [session, setSession] = useState<Session | null>(null);
  const [ready, setReady] = useState(false);
  const [cart, setCart] = useState<CartLine[]>([]);
  useEffect(() => {
    let active = true;
    Promise.resolve().then(() => {
      if (active) setCart(parseCart(localStorage.getItem("deshi-cart")));
    });
    try {
      const client = supabase(scope);
      const {
        data: { subscription },
      } = client.auth.onAuthStateChange((_event, current) => {
        if (active) {
          setSession(current);
          setReady(true);
        }
      });
      client.auth.getSession().then(({ data }) => {
        if (active) {
          setSession(data.session);
          setReady(true);
        }
      });
      return () => {
        active = false;
        subscription.unsubscribe();
      };
    } catch {
      Promise.resolve().then(() => {
        if (active) setReady(true);
      });
    }
    return () => {
      active = false;
    };
  }, [scope]);
  function update(next: CartLine[]) {
    setCart(next);
    localStorage.setItem("deshi-cart", JSON.stringify(next));
  }
  return (
    <Store.Provider
      value={{
        session,
        ready,
        cart,
        setQty: (id, qty) => update(changeQuantity(cart, id, qty)),
        clearCart: () => update([]),
      }}
    >
      {children}
    </Store.Provider>
  );
}
export function useStore() {
  const value = useContext(Store);
  if (!value) throw new Error("Missing store provider");
  return value;
}
