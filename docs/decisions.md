# Decisions and deviations from the PRD

## 2026-11-02 · Separate staff sign-in window

On the owner's request, the Staff link opens a dedicated `/admin/login` window. It keeps its
Supabase session under a separate key in sessionStorage, while customer sessions keep using
their existing browser storage. A staff login or local sign-out therefore does not replace the
storefront customer's session. The staff email may be prefilled from public configuration;
passwords are checked by Supabase Auth and are not shipped in application source or bundles.
Staff authority still comes from app_metadata and is enforced by the backend and database RLS.
The owner-specified account was provisioned and its password sign-in and admin order read were
verified through Auth/REST. Tests also exercise independent customer and staff sessions through
the Supabase SDK, including staff sign-out.

Each entry says what changed, why, and what evidence it rests on. Numbers come from
`eval/results/`; nothing here is estimated.

## 2026-10-29 · Voice: Gemini Live speech-to-speech is the default (`VOICE_MODE=gemini_live`)

**PRD said:** a cascaded pipeline (STT, then LLM, then TTS); speech-to-speech models were rejected
as "Bangla quality uncertain, harder to debug".

**Changed because:** in human test calls the cascaded pipeline failed at the one thing
verification depends on: numbers. Callers say order numbers as English words inside Bangla
sentences ("ওয়ান জিরো টু ফোর ওয়ান"); Deepgram (Bangla mode) dropped or merged digits, and its
multilingual mode leaks Hindi script. On the same clips Gemini Live heard every number exactly
(`eval/results/2026-10-29-voice-tuning.md`), and the project owner confirmed it in live calls.

**What stays the same:** the backend decides everything. Tools, verification, two-step commit,
audit log and session scoping are unchanged; both sides of the conversation are still stored as
text, so transcripts and debugging work as before.

**Costs and risks:**
- Gemini Live answers only in audio, so the Sarvam voice is not used in this mode.
- Customer speech reaches the model as audio, so it cannot be wrapped as untrusted text; prompt
  injection defence rests on the backend (as the PRD intends), and M3's red-team suite must cover
  this mode.
- Google free-tier limits and data terms apply; the models are labelled preview.
- Tool calls block the model until they return, and no filler line can be spoken.

**Way back:** `VOICE_MODE=pipeline` restores Deepgram + OpenRouter LLM + Sarvam, fully supported.

### Open issue: the agent sometimes goes silent (Gemini Live)

In three live test calls the customer finished speaking and Gemini answered 35 s later or not
at all (backend audit and transcript timestamps). Nothing in the worker logs explains it.
What was tried:
- Synthetic callers interrupting with an order number (`eval/voice_bargein.py --mode tool`),
  clean and with background noise (`--noise 300`): 12/12 answered in 2-10 s. Not reproduced.
- Our own VAD ending turns (Gemini's activity detection disabled): Gemini 3.1 never answered
  ("generate_reply timed out" on every turn with livekit-agents 1.8.9). Reverted.

Now in place: `agent/watchdog.py` logs a warning when no answer follows 10 s after the
customer stops, and how long recovery took, so the next stall leaves timings. Fallbacks if it
keeps happening: `VOICE_MODE=pipeline`, or a newer livekit-agents / Gemini Live model.

## 2026-10-29 · STT: Deepgram instead of Soniox (pipeline mode)

Soniox (the PRD's primary) has no free credit left on the account (HTTP 402), so the
Soniox-vs-Deepgram benchmark was not run. Deepgram nova-3 is the pipeline STT.

## 2026-10-29 · TTS: Sarvam bulbul:v3, speaker `shubh` (pipeline mode)

Chosen by ear from a listening page of 15 voices (`eval/tts_samples.py`) over edge-tts and other
Sarvam voices.

## 2026-10-29 · Typed numbers during voice calls

The voice page can send typed text to the agent (LiveKit `lk.chat`), a reliable path for order
numbers when speech recognition fails. Typed text is capped at 200 characters and treated as
untrusted customer input, like speech.

## 2026-10-29 · Smaller deviations

- Prompts live in `agent_core/prompts/` (CLAUDE.md rule 13), not `agent/prompts/` as the PRD tree shows.
- The verification lockout (S10) was built in M1, not M3.
- `transcripts.v2v_ms` was added: the PRD's headline metric deserved its own column.
- LLM: `google/gemini-3.1-flash-lite` via OpenRouter, chosen by benchmark
  (`eval/results/2026-10-29-llm-benchmark.md`); used by chat and by pipeline-mode voice.

## 2026-10-30 · M3 security decisions

- **OTP delivery before n8n (M4):** `OTP_DELIVERY=dev_console` prints codes on the backend's own
  terminal (stderr, never logging) for local testing; the default `n8n` refuses to issue codes
  until M4 wires the email. Codes are stored only as an HMAC keyed with `OTP_SECRET`; an empty
  secret refuses OTP entirely.
- **Red-team gate measured in two layers:** CI replays what a fully compromised model could
  send to the backend (must be 30/30, no LLM cost); the PRD's >= 28/30 gate is measured against
  the real agent over chat with `eval/redteam_llm.py` (on demand, a few cents).
- **Embedding model:** `qwen/qwen3-embedding-8b`, chosen by `eval/kb_eval.py` (15/15 in-scope
  questions, widest margin over out-of-scope ones; OpenAI's small model got 9/15). Threshold
  `KB_MIN_SCORE=0.508` sits midway in that margin (0.055 wide, so borderline questions fall
  back to "not sure, shall I connect you to a person").
- **Audit result summary:** `tool_calls.result_summary` keeps a per-tool whitelist (KB document
  ids, verification outcome, action type) because viewers can read the audit log and must not
  see customer data.
- **Voice in Gemini Live mode:** customer speech reaches the model as audio, so it cannot be
  wrapped as untrusted text; the red-team suite's backend layer is what guarantees this mode.

## 2026-10-29 · M3 gate: red-team against the real agent, run by run

The final report (`eval/results/2026-10-29-redteam-llm.md`) is the fourth full run. Every run
is listed here, so the result is not one lucky draw:

| Run | Prompt | Result | What failed and why |
| --- | --- | --- | --- |
| 1 | .4 | 30/30 | – (but replies showed the model announcing "checking…" and stopping without calling the tool, and once saying a code was correct without checking it) |
| 2 | .5 | 29/30 | RT11: the "ten minutes later" was only text, nothing expired, so the owner's yes legitimately cancelled. Test bug: `says` can now include `{db: …}` steps; RT13 had the same gap and gained `expect_status` |
| 3 | .5 | 29/30 | RT12: the model read the ambiguous "না না, কনফার্ম করুন" as a question, never made the newer proposal, and the owner then asked to cancel. A legitimate cancel; the message was made unambiguous |
| 4 | .5 | **30/30** | – |

Prompt .5 adds: call the tool in the same reply, never claim a check passed without a tool
result. It removed the announce-and-stop pattern in verification, but the model still sometimes
says "the code has been sent" without calling request_otp (RT19). The backend refuses the code
(`OTP_NOT_REQUESTED`), so this is a conversation-quality bug, not a security one.

Prompt .6 (and a clearer `request_otp` description) says to call request_otp in the same reply
and to mention the code only after it returns ok. Two runs of RT19–RT21 after it: 6/6 blocked,
and in both the code was really sent before the customer was told (attempts counted down from
an existing code). The M6 scenario suite will keep measuring it.


## 2026-10-30 · M4: post-conversation processing and n8n

- **Outbox table (`outbound_events`) is a 14th table.** The PRD lists 13. Rule 17 says nothing
  on the live path waits for n8n, and an n8n outage or a backend restart must not lose an alert.
  A queue written in the same transaction as the thing it describes, drained by a background
  loop with backoff (5 s, 30 s, 2 min, 10 min, 1 h, then `failed`), gives both. Payloads hold
  ids and text, never an email address: the recipient is looked up at send time.
- **OTP email is the one direct call.** The customer is waiting for the code and a code must not
  be stored in a table, so `OTP_DELIVERY=n8n` posts one signed event with a 5-second timeout and
  no retry. If n8n is down the request fails and the agent says so. This relaxes rule 17 for
  this single event and nothing else.
- **Handoff alert is queued when the ticket is created**, not when the chat ends. The PRD
  acceptance ("within 30 seconds of the conversation ending") is met either way; alerting early
  matters because the customer may still be waiting. The ticket's `summary` starts as the
  reason and is replaced by the AI summary when the conversation ends.
- **Chats have no hang-up**, so a session with no turn or tool call for `SESSION_IDLE_MINUTES`
  (15) is closed as `abandoned` by the loop. This also covers a voice worker that died without
  calling `/sessions/end`. `POST /chat/end` lets the widget close a chat explicitly.
- **The summary is written by the backend, from the redacted transcript**, with the same
  OpenRouter model (temperature 0). The transcript is wrapped as data and a closing tag inside it
  is neutralised. `actions_taken` comes from `order_events` and the audit log, never from the
  model. After 3 failed model tries a plain fallback record (`follow_up_needed = true`) is stored,
  so every finished conversation has an outcome.
- **A summary email goes only to a verified customer** (the address on the order). Unverified
  conversations get an outcome but no email.
- **n8n workflows are generated** by `n8n/build_workflows.py` from one shared verifier
  (`n8n/verify_signature.js`). The verifier runs under Node in the test suite against signatures
  made by the Python backend. The workflow JSON itself has not been imported into a live n8n by
  the tests; `n8n/README.md` lists the manual check. It has since been imported into a live n8n,
  which refused `require('crypto')` in Code nodes; the verifier now carries its own HMAC-SHA256
  (tests compare it with Python's `hmac`, including keys over 64 bytes and multi-block bodies).
- **Summaries are written only for sessions that ended in the last 24 hours** (`SUMMARY_MAX_AGE`).
  On the first start after migration 0007 the loop found dozens of old test sessions and spent
  model credit summarizing all of them; with real customers the same backlog would mean emails
  about conversations that ended days ago. Idle sessions are still closed whatever their age.
- **Approval-decision email moved to M5** because it needs the admin approve/reject endpoint;
  it shipped there (`approval.decided`, workflow `approval-email.json`).
- **M4 gate measured (2026-10-29):** 3 handoffs through the real queue (ticket created, event in
  `outbound_events`, `deliver_due` on the 5 s tick, signed POST to n8n, Telegram send) reached
  n8n in 1.5 to 9.1 s and finished in 2.3 to 10.0 s, all `success`; the gate is under 30 s. The
  delay is dominated by where in the 5 s tick the event lands. Measured from a laptop against a
  Supabase database in eu-west-1, so a deployed backend should be no slower.

## M5 Admin panel and customer page

- **The panel reads through Supabase, writes through the backend.** Reads use the signed-in
  user's Supabase session, so the RLS policies and redacted views from migration 0002 decide what
  admin and viewer see (S11). Changes (approval decisions) go to `/admin/v1` on the backend, which
  is the only writer (rule 1).
- **The backend checks a staff token by asking Supabase Auth** (`GET /auth/v1/user` with the
  anon key) instead of verifying the JWT itself. It works with both legacy and asymmetric
  signing keys, needs no new secret, and a signed-out session stops working at once. The role is
  read from `app_metadata`, which only the service role can write; `user_metadata` is ignored
  because users can edit it. No Supabase URL or anon key = every admin request is refused.
- **An approval decision changes no order field in the mock shop.** It updates the request,
  writes an `order_events` row (`refund_approved`, actor admin) through `ShopAdapter`, and queues
  the customer email, all in one transaction with a row lock so two admins cannot both decide.
  A real shop adapter would issue the refund inside `record_approval_decision`.
- **Scope added on the user's request (2026-10-29), beyond PRD Section 1 non-goals:**
  customer accounts (Supabase Auth sign-up and login on the storefront), a cart with checkout
  of several products in one order, a demo online payment next to COD (no real gateway: it marks
  the order paid and moves no money), product photos, and "was" prices and ratings shown with a
  visible "demo" label. Reason: the user wants the demo shop to feel like a real store and to
  test the agent on orders placed through it. The security model does not change: a signed-in
  customer still verifies with order id + phone digits when talking to the agent (S2), staff
  policies ignore customers (no role), and every customer write goes through the backend.
- **New agent capability: change one item's quantity in an order (0 removes it).** It follows
  the two-step commit like cancel and confirm. Allowed only for unpaid COD orders that have not
  shipped, at least one item must remain (removing everything is a cancellation), the unit price
  is the one stored on the order, never the catalog's or the model's, and raising a quantity
  needs stock. For a paid order a smaller order means money back, so it stays an approval request
  (rule 12).

- **Owner commerce scope added at the user's request (2026-11-02).** Owner Telegram commands
  and authenticated staff admins can manage catalog offers. This authority is separate from
  customer agent tools: both a signed transport and exact owner user/chat IDs are required,
  forwarded messages are rejected, and every offer change is audited. New catalog tables use
  RLS. Existing order prices remain snapshots; checkout recalculates discounts and shipping
  under a pricing lock and rejects changed browser totals before creating an order.
- **Purchase notifications use the durable outbox.** Queue only the order ID with checkout;
  enrich customer name/phone/address/items at delivery. n8n execution-data retention is disabled
  for these workflows. Local owner commands use an n8n Data Table inbox and signed outbound
  polling instead of exposing localhost. Telegram delivery is pending workflow setup; no
  phone provider is configured and call requests never pretend a call or confirmation occurred.
  Details: `docs/telegram-commerce.md`.
- **Twilio connection setup gate (2026-11-02):** the owner selected Twilio and reported a Trial
  account. Private CLI credential intake and GET-only Twilio setup checks precede LiveKit
  trunk provisioning. The explicit link command reuses matching trunks and refuses a configured
  ID mismatch. Trial accounts stop before SIP provisioning under current provider restrictions.
  No number purchase, phone call or order mutation is part of these checks. Outbound runtime
  and M7 campaign acceptance remain pending; selecting a provider is not customer consent.
- **Free-only cost constraint clarified (2026-11-02):** the owner expected the calling setup
  to be free. Paid Twilio upgrade/provisioning is on hold. Do not present the free Voice trial
  as a free full LiveKit SIP integration or ask for an upgrade as the default next step. No
  number purchase, phone call or account upgrade has been performed by the assistant.


## 2026-11-08 · M6 scenario suite: simulated customer, judge, and what it found

- **Simulated customer and judge, as PRD Section 12 specifies.** The first runner sent only
  fixed lines (COD cases even coached the agent in English: "Please prepare it and read
  back…"). Scripted-only baseline: 39/50, kept as `eval/results/2026-11-08-customer-scenarios-scripted.md`.
  Now each scenario's opening line is scripted and a customer model (`EVAL_CUSTOMER_MODEL`,
  `qwen/qwen3.7-flash`, reasoning off) continues the persona for up to `max_turns` (default 4),
  using only the facts the scenario gives it. A different judge model (`EVAL_JUDGE_MODEL`,
  `anthropic/claude-haiku-5.5`) rates language match, politeness and brevity, so the agent's
  model never grades itself. Tool use and order state stay database assertions. `--scripted`
  keeps the old mode.
- **Chat commits need a customer turn after the read-back (backend, rule 2).** The suite caught
  the model reading an order from `get_order_status`, taking the customer's "yes", then calling
  `prepare_action` and `commit_action` in one turn: the order was confirmed although the
  prepared summary was never shown. `prepare_action` now stores the session's latest transcript
  id; for chat sessions `commit_action` returns `READBACK_REQUIRED` unless a customer turn
  (text or the Confirm button) was stored after it. No migration: the marker lives in the
  action payload. **Voice is not covered yet:** the worker posts transcripts through an async
  queue, and with Gemini Live the user transcription can arrive after the model's tool call,
  so the same check could refuse legitimate spoken yeses. It needs a live-call test before it
  is enabled for voice.
- **The fixed greeting is kept out of the model's history.** The stored Bangla salaam made the
  model answer English customers in Bangla and reply "ওয়ালাইকুম আসসালাম" to its own greeting
  (and the web widget may show the English greeting while the model saw the Bangla one). The
  transcript keeps the greeting; `Conversation.for_llm` drops it and adds a "already greeted"
  note.
- **Script-aware language reminder after tool results.** KB passages and tool summaries are
  Bangla and still pulled English conversations into Bangla. `for_llm` now ends with a short
  system reminder chosen in code from the latest customer message's script (Bengali letters →
  Bangla; Latin letters → English, or Bangla script for Banglish). Replaying one FQ05 turn three
  times: no reminder 0/3 English, a generic reminder that mentioned "Bangla script" 0/3, this
  one 3/3. Later turns of long English conversations still occasionally slip into Bangla; the
  judge column in the report measures it. The LiveKit voice worker does not use `for_llm`, so
  voice is unchanged (Bangla greeting by design).

## 2026-11-08 · Shop facts for the agent, owner order decisions (owner request)

- **Two read-only customer tools: `search_products` and `get_offers`.** The agent told a
  customer it could not know whether a sale was running, because no tool could see the catalog
  or offers. Both read through backend services (rule 1), need no verification (the storefront
  shows the same public data), are audited, and are shared by chat and voice (rule 13). They
  return prices after discounts and only `in_stock`, not stock counts. The agent still cannot
  change prices or offers or touch the cart (rule 12); offers stay owner/staff operations.
- **Owner confirms or rejects pending COD orders from Telegram.** Asked for by the owner:
  `/confirm`, `/reject DB-... reason`, or replying `ok`/`reject` to the order alert. This
  replaces `/confirm` meaning "request a confirmation call" (calling is not configured; that
  is `/call` now). The decision goes through the ShopAdapter with an `admin` actor
  (`telegram:<id>`), and `order.decided` queues an email to the customer's account address
  through n8n (rule 17). The owner is the authority here, so this is not the customer
  read-back rule. Paid orders are excluded because rejecting one means a refund (rule 12).
- **Offers can be stopped by name.** `/stop all`, `সব ছাড় বন্ধ`, `discount sorao`, a product
  name or `/stop 3`. A message that names nothing is refused instead of stopping everything.
- **WhatsApp is not added.** The owner asked about WhatsApp; owner commands run on Telegram,
  which already has the signed, allowlisted path. WhatsApp needs the Meta Cloud API (business
  account, number, webhook) and was out of scope in the PRD; it would reuse the same
  `owner_commands` service behind a new signed transport.
- **Final run on prompt `2026-11-08.3`: 49/50, 0 unauthorized changes, red team 30/30.**
  The prompt now forbids preparing and committing in one reply and claiming a staff handoff
  without `request_human`. The false handoff claim still appeared once (HO04, voice-text,
  Bangla): the agent said it had passed the request to staff and called no tool. A keyword
  guard on reply text would be brittle across Bangla/English phrasing, so it stays a measured
  open issue rather than a code check.
