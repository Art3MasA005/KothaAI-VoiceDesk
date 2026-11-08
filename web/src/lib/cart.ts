export type CartLine = { product_id: number; qty: number };
export function parseCart(raw: string | null): CartLine[] {
  try {
    const value: unknown = JSON.parse(raw || "[]");
    if (!Array.isArray(value)) return [];
    const seen = new Set<number>();
    return value
      .filter((i): i is CartLine => {
        if (
          !i ||
          !Number.isInteger(i.product_id) ||
          i.product_id < 1 ||
          !Number.isInteger(i.qty) ||
          i.qty < 1 ||
          i.qty > 10 ||
          seen.has(i.product_id)
        )
          return false;
        seen.add(i.product_id);
        return true;
      })
      .slice(0, 25)
      .map((i) => ({ product_id: i.product_id, qty: i.qty }));
  } catch {
    return [];
  }
}
export function changeQuantity(
  cart: CartLine[],
  id: number,
  qty: number,
): CartLine[] {
  const rest = cart.filter((i) => i.product_id !== id);
  return qty <= 0
    ? rest
    : [...rest, { product_id: id, qty: Math.min(10, Math.trunc(qty)) }];
}
