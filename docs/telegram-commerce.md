# Telegram commerce and customer phone support

Implemented on 2026-11-02 at the owner's request, alongside M5. This does not mark the
remaining browser/voice acceptance gates complete.

## Current state

- The storefront displays the configured `NEXT_PUBLIC_SUPPORT_PHONE` as a `tel:` link in the
  footer and support panel. The local preview uses the number supplied by the owner.
- Checkout atomically queues `order.placed` with only an order ID. At delivery, the backend
  loads name, phone, ordered items, address, payment and total and sends the signed event to
  the owner's Telegram notification workflow. n8n execution-data saving must remain disabled.
- Owner-only discount/free-delivery commands, catalog pricing, expiry, stopping, audit and
  retry protection are implemented and tested. No customer agent tool can invoke them.
- Migration `0013_shop_offers.sql` is applied to the configured Supabase database.
- **Live Telegram delivery is pending setup.** The existing workflow refuses MCP access.
  `COMMERCE_JOBS` stays false until owner identity, signed endpoints and destinations are
  configured. Queued purchase notifications are retained in the backend.
- n8n contains an inactive draft, **KothaBot - owner inbox (setup pending)**, and its empty
  **KothaBot owner inbox** Data Table. The draft has the existing Telegram credential selected;
  owner IDs and HMAC remain placeholders. It has not registered a live Telegram trigger.
- **Owner order decisions (2026-11-08).** `/confirm DB-...` confirms a pending COD order and
  `/reject DB-... reason` cancels it (reserved stock returns). The alert shows one-tap forms
  (`/confirm_10251`, `/reject_10251`; Telegram sends a tapped command only up to the first
  space), and a bare `/confirm` lists the newest pending COD orders. Replying `ok` or `reject` to
  the order alert works too. The change is an `order_events` row with actor `admin`
  (`telegram:<owner id>`), and `order.decided` queues the customer's email; the address is
  added at delivery and never stored in the queue. Only pending COD orders can be decided:
  paid orders are confirmed at checkout, and rejecting one would be a refund (approval).
- **No outbound phone call is implemented or placed.** `/call DB-...` checks for a pending
  COD order and returns `CALLING_NOT_CONFIGURED`, preserving its status.
- The owner selected **Twilio** and has a Trial account. Call-free account/trunk checks and
  private credential intake are implemented; [Twilio setup](twilio-setup-bn.md). Account
  credentials were supplied privately and a real read-only check identified an active Trial
  account on 2026-11-02. SIP setup awaits upgrade and trunk credentials. `/calling_status`
  reports only local setup state.

Verification: **406 Python tests and 9 frontend tests passed**; Ruff, web lint/typecheck and
production build passed. HTTP checks confirmed database health, 25 catalog products and the
configured `tel:` link in the rendered homepage. Inbox node configurations and its complete
SDK graph validated through n8n. These checks do not establish live Telegram delivery or
outbound calling.

Existing workflow: [KothaBot - all workflows](https://vibeacademy.cloud/workflow/24OwoPO3UNgIGm2I).
Inactive draft: [owner inbox](https://vibeacademy.cloud/workflow/6GKGaTEEMP22Euh4).

## Finish n8n setup

1. In the existing **KothaBot - all workflows** workflow, enable **Available in MCP** in workflow
   settings. Adding the n8n MCP server to Codex again does not grant access to that workflow.
2. Reuse the existing Telegram API credential and verify the exact owner chat ID and sender ID.
   Set `TELEGRAM_OWNER_USER_ID` and `TELEGRAM_OWNER_CHAT_ID` in the backend `.env`. A group chat
   needs its group ID and the owner's separate user ID. Never authorize by display name.
3. Add the generated order-alert and owner-reply branches to the existing workflow, preserving
   its SMTP, OTP, handoff and summary settings. Configure the owner chat ID and the same HMAC
   secret as `N8N_WEBHOOK_SECRET`. Do not import a second active copy of a webhook path.
4. Configure the draft inbox's owner IDs and both signature verifiers. Its Data Table has
   `update_id`, `sender_id`, `chat_id` (number), `text`, `reply_order_id` (string), and `forwarded`,
   `done` (boolean). The generated `n8n/workflows/owner-inbox.json` is a portable template with
   placeholders; the draft already selects the created table. Keep execution success/error/
   manual saving disabled. Confirm that this bot has no other Telegram trigger before
   activating: Telegram uses one webhook destination per bot.
5. Activate the configured workflows and test signed empty polling, a harmless `/help`, one
   temporary offer and its `/stop`. Then set `COMMERCE_JOBS=true` and restart the backend.
   The local launcher disables automatic customer emails but permits these commerce jobs.

The local shop polls the signed `kothabot-owner-poll` endpoint every 60 seconds (minimum 30),
processes at most 10 updates, commits its result and reply atomically, then signs an ACK to
`kothabot-owner-ack`. ACK clears command text in the inbox. A lost ACK cannot repeat an offer.
No public localhost tunnel or local Telegram token is needed. Polling consumes n8n executions;
increase `OWNER_POLL_SECONDS` if needed. The backend must stay running to process commands.
For a deployed backend, signed `POST /integrations/v1/telegram` offers the same owner checks.

Outbox delivery retries with backoff. Checkout and owner actions are idempotent; an ambiguous
Telegram send followed by a retry can still produce a duplicate notification. Monitor failed
`outbound_events`; do not assume external message delivery is exactly once.

## Owner command examples

```text
/help
/products
/discount all 10
/discount 3,10 15 for 24h
/free_delivery all
/free_delivery 3
/offers
/stop OFFER_UUID
/stop all            (or: সব ছাড় বন্ধ, discount sorao)
/stop 3              (or: T-shirt er discount sorao)
free delivery bondho
/confirm             (lists pending COD orders with one-tap commands)
/confirm_10251       (same as /confirm DB-10251, or reply ok to the order alert)
/reject_10251 stock শেষ
/call DB-10251
```

Bangla digits and clear Bangla/Banglish product names also work. Ambiguous names are refused;
use `/products` IDs. Forwarded updates, other users and other chats cannot authorize actions.
Discounts are 1–100%, use the highest matching percentage, and never stack. No duration means
until manually stopped. One qualifying free-delivery product makes the whole checkout's
delivery free. Existing orders retain saved prices and delivery amounts. Catalog refreshes
every 15 seconds while visible; checkout independently calculates the total and rejects a
changed browser quote before charging the demo payment or consuming stock.

## Phone setup still needed

See [calling-number and trial setup](calling-setup.md) for the current free/trial options,
Bangladesh restrictions and account setup steps (checked 2026-11-02).

Displaying a support number does not connect it to the AI voice worker. For automated calls,
obtain an outbound SIP service that can call the required Bangladesh mobile destinations.
Ask the provider whether the supplied support number can be the authorized caller ID, or
whether they must issue/verify another number. Arbitrary caller IDs are not supported.

The remaining setup is: provider account and calling balance, SIP endpoint/authentication,
authorized originating number, then a LiveKit outbound trunk. Keep credentials in server-side
configuration, never in chat, frontend code or git. After that, implement and test the outbound
worker dispatch, order context, customer confirmation/read-back, audited commit, failed/busy/
no-answer handling and owner callback. An owner request to call is not customer confirmation.

Official setup: [LiveKit outbound workflow](https://docs.livekit.io/telephony/making-calls/workflow-setup/)
and [outbound trunks](https://docs.livekit.io/telephony/making-calls/outbound-trunk/).
