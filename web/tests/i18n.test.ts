import { test } from "node:test";
import assert from "node:assert/strict";
import {
  normalizeLanguage,
  translate,
  formatMoney,
  formatDate,
  localizedName,
} from "../src/lib/i18n.ts";

test("a new visitor or an invalid preference defaults to English", () => {
  for (const value of [undefined, null, "", "fr", "EN", "../bn"])
    assert.equal(normalizeLanguage(value), "en");
  assert.equal(normalizeLanguage("bn"), "bn");
});
test("switching language translates fixed copy while preserving unknown customer content", () => {
  assert.equal(translate("ব্যাগ", "en"), "Bag");
  assert.equal(translate("ব্যাগ", "bn"), "ব্যাগ");
  assert.equal(translate("Bag", "bn"), "ব্যাগ");
  assert.equal(translate("House 17, Road 8", "bn"), "House 17, Road 8");
  assert.equal(translate("__proto__", "en"), "__proto__");
});
test("product names and numerals follow the selected language", () => {
  const product = { name_en: "Cotton Panjabi", name_bn: "সুতি পাঞ্জাবি" };
  assert.equal(localizedName(product, "en"), "Cotton Panjabi");
  assert.equal(localizedName(product, "bn"), "সুতি পাঞ্জাবি");
  assert.equal(formatMoney(1450, "en"), "৳1,450");
  assert.equal(formatMoney(1450, "bn"), "৳১,৪৫০");
});
test("changing language keeps the same Bangladesh date and time", () => {
  const date = "2026-11-01T21:30:00Z";
  assert.match(formatDate(date, "en"), /2 Nov 2026.*03:30/);
  assert.match(formatDate(date, "bn"), /২.*২০২৬.*৩:৩০/);
});
