# M5 acceptance — 2026-11-01

Implemented: public catalog/search/categories/sort/detail; local persistent cart; Supabase signup
and sign-in; customer profile; multi-item COD/demo-online checkout; own-order history; chat SSE
with explicit confirm/cancel; LiveKit call with microphone, transcription and typed fallback;
staff orders/history, conversations/transcripts/audit, approvals, products and metrics.

Backend checks: 349 passed. Viewer RLS/PII scan, checkout authentication, concurrent retries,
overselling protection, phone ownership, quantity authorization, stale read-back, saved prices,
stock restoration, cross-session refusal and idempotent commits are included.

Real-model smoke: `eval/results/2026-11-02-storefront-smoke.md`, prompt `2026-11-02.9`.
The model used future tense before confirmation. One multi-item COD checkout,
one-item quantity change, no write before confirmation, unchanged unrelated line, safe replay.

Migrations 0010–0012 were applied to the configured Supabase project. Public catalog read was
verified against that project. No live customer orders were placed by the automated tests.

## Browser acceptance to finish before M6

Browser automation could not be completed: the browser access host was unavailable and native
Chrome control was not approved. The checklist below is **pending**, not a claimed test result.

- Desktop and mobile: inspect catalog, images, modal, cart, forms and support panel; keyboard
  navigation, overflow, error/retry and empty states.
- Signup → email confirmation → login → profile → two-product checkout → own orders.
  Check the Auth redirect allowlist; use a demo email address you control.
- Reload the cart; confirm it persists. Double-click/retry checkout and verify one order.
- COD: ask to change only one item, verify order+last4, inspect read-back, confirm/cancel.
  Refresh own orders and check stock and total.
- Demo paid: verify no payment PIN is requested and no funds move. Ask for a reduction;
  verify approval is required and the model does not change items itself.
- Separate admin window: subscribe to Orders, then make an agent change. Measure elapsed time
  from successful commit to highlighted row + AI badge. **Gate: <2 seconds**, linked transcript
  and audit must belong to that change. A 5-second polling fallback is not a passing measurement.
- Viewer window: redacted orders/conversations/metrics only. No address/item history, approvals
  or write controls. Customer role cannot enter the staff workspace.
- Voice: start the worker, allow microphone yourself, speak Bangla and Banglish, test typed order
  digits and hang-up; check microphone ends and no stale audio element remains.
- With approved notification settings enabled, check real summary/handoff/approval delivery.
  The implementation preview ran with background delivery disabled to avoid sending messages.

After M5's gate passes, continue M6: 50 scenarios, deployed services, measured results, and video.

## Local startup verified — 2026-11-02

`scripts/start-local.ps1` started the storefront, API and voice worker. The storefront, cart,
account and admin routes returned HTTP 200; the protected profile proxy returned 401 without a
token. Backend `/health` returned `status=ok, db=ok`. The voice worker registered as `kothabot`
with LiveKit. This verifies startup and connectivity; the browser acceptance checklist remains open.
