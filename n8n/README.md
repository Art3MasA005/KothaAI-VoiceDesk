# n8n workflows

n8n receives signed events from the backend (CLAUDE.md rule 17). It sends the emails and the
Telegram message, and pings the backend so the free server stays awake. It never reads the
database and never sits on a live call or chat.

The owner commerce extension also accepts allowlisted Telegram owner messages into an n8n
Data Table. The local backend polls it over signed HTTPS and acknowledges committed results.
Setup and current activation status: [Telegram commerce](../docs/telegram-commerce.md).

| File | Webhook path | Trigger | What it does |
| --- | --- | --- | --- |
| `workflows/otp-email.json` | `kothabot-otp` | customer asks to change an address | emails the 6-digit code |
| `workflows/summary-email.json` | `kothabot-summary` | conversation ended | emails the summary to the customer on file |
| `workflows/handoff-alert.json` | `kothabot-handoff` | agent created a handoff ticket | Telegram message to the admin |
| `workflows/approval-email.json` | `kothabot-approval` | admin approved or rejected a refund/discount | emails the decision to the customer on file |
| `workflows/order-decision-email.json` | `kothabot-order-decision` | owner confirmed or rejected a pending COD order in Telegram | emails the customer that the order is confirmed or cancelled |
| `workflows/order-alert.json` | `kothabot-order` | checkout committed | customer details and products to the owner |
| `workflows/owner-reply.json` | `kothabot-owner-reply` | owner command processed | result to the owner |
| `workflows/owner-inbox.json` | `kothabot-owner-poll`, `kothabot-owner-ack` | owner Telegram message / signed backend poll | private command inbox for localhost |
| `workflows/keep-alive.json` | – | every 10 minutes | `GET /health` on the backend (also wakes Supabase) |

The files are generated: change `build_workflows.py` or `verify_signature.js`, run
`uv run python n8n/build_workflows.py`, and commit the result (a test fails if they differ).

## Setup (once)

1. **n8n**: sign up for n8n Cloud (free trial) or run your own. Note the production webhook base,
   e.g. `https://<you>.app.n8n.cloud/webhook`.
2. **Secret**: make a long random string and put it in the backend's `N8N_WEBHOOK_SECRET`.
3. **Import** the five files (Workflows, then Import from file).
4. In each of the four webhook workflows, open **Verify signature** and replace
   `PASTE_N8N_WEBHOOK_SECRET_HERE` with the same secret. (If your n8n allows env access in
   nodes, set `KOTHABOT_WEBHOOK_SECRET` there instead.) While the placeholder is in place every
   request is refused, which is the safe default.
5. **Email** (`otp-email`, `summary-email`, `approval-email`, `order-decision-email`): open the *Send email* node, pick an SMTP credential
   (a Gmail app password works) and set the sender address.
6. **Telegram** (`handoff-alert`): message @BotFather, send `/newbot`, copy the token and add a
   *Telegram API* credential in n8n. Send any message to your bot, open
   `https://api.telegram.org/bot<token>/getUpdates` and copy `chat.id` into the node's *Chat ID*.
7. **Keep-alive**: in the `GET /health` node replace `REPLACE_WITH_BACKEND_URL` with the deployed
   backend URL.
8. **Activate** the workflows (toggle at the top right). Production webhook URLs only work for
   active workflows.
9. Backend `.env`: `N8N_WEBHOOK_URL=https://<you>.app.n8n.cloud/webhook`, `OTP_DELIVERY=n8n`.

## Check it works

Run `uv run python agent/textmode.py` (or use the chat widget), ask for a human, then end the
conversation. You should get the Telegram alert within seconds of the handoff, and the summary
email shortly after the conversation ends (the backend loop runs every 5 seconds; an idle chat
closes after `SESSION_IDLE_MINUTES`). Failed deliveries show in `outbound_events` (`status`,
`attempts`, `last_error`); n8n errors show under Executions.

## Gotchas

- Code nodes may not `require('crypto')` on many n8n installs (`Module 'crypto' is disallowed`),
  so `verify_signature.js` has its own HMAC-SHA256.
- Put the secret in the node with the exact value the backend reads (`get_settings()`). A `.env`
  line such as `N8N_WEBHOOK_SECRET=abc  # note` ends at the `#`; copying the whole line makes
  every signed request fail with `Bad or stale KothaBot signature`.
- Saving a workflow in the editor while someone changed it through the API fails with a
  conflict; reload the tab instead of publishing.
- Webhook nodes that are *disabled* in the editor are not registered: the URL answers 404.

## The signature

Every request carries `X-KothaBot-Timestamp` and `X-KothaBot-Signature: v1=<hex>`, where the hex is
HMAC-SHA256 of `<timestamp>.<raw body>` with the shared secret. `verify_signature.js` checks it in
constant time and refuses requests older than 5 minutes. The workflow answers only after its last
node succeeds, so a failed email or Telegram send comes back to the backend as an error and the
event is retried with backoff.

The workflow JSON follows n8n's documented node formats but is imported by hand. If a node's
parameters look different in your n8n version, re-select the options in the editor; the verifier
and the wiring are what matter, and those are tested.
