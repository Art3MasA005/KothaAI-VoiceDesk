import { test } from "node:test";
import assert from "node:assert/strict";
import { parseCart, changeQuantity } from "../src/lib/cart.ts";
test("corrupt browser storage cannot create negative, duplicate or oversized lines", () => {
  assert.deepEqual(parseCart("invalid"), []);
  assert.deepEqual(
    parseCart(
      JSON.stringify([
        { product_id: 1, qty: 2, price: 1 },
        { product_id: 1, qty: 3 },
        { product_id: 2, qty: -1 },
        { product_id: 3, qty: 11 },
        null,
      ]),
    ),
    [{ product_id: 1, qty: 2 }],
  );
});
test("quantity zero removes only that item and additions are capped", () => {
  const cart = [
    { product_id: 1, qty: 2 },
    { product_id: 2, qty: 1 },
  ];
  assert.deepEqual(changeQuantity(cart, 1, 0), [{ product_id: 2, qty: 1 }]);
  assert.deepEqual(changeQuantity(cart, 1, 100), [
    { product_id: 2, qty: 1 },
    { product_id: 1, qty: 10 },
  ]);
});
