# Zero-cash Bangladesh AI calling: research, not a working integration

Checked **2026-11-02**. Goal: a real phone call to a Bangladesh mobile with no payment/card/
deposit or number subscription. Expiring trial quotas may support a demo; they do not establish
free ongoing calls to arbitrary customers. No research call or account creation was performed.

## Candidates that need a specific capability check

### Infobip: strongest explicit Bangladesh trial coverage found

The Voice getting-started page lists Bangladesh for outbound trial calls, a 60-day trial,
15 outgoing phone calls/messages, a five-minute call limit and the signup-verified mobile as
recipient. A separate trial page describes a shared test sender. These facts establish a
documented trial phone-call path, not entitlement to a custom AI audio pipeline.

The Calls API page says media streaming and SIP features need account-manager activation.
Outbound Calls API scenarios may also require an owned number. Confirm whether a self-signup
trial can use custom Calls API/webhooks/audio playback or IVR with its shared test sender,
and whether any activation is free. Do not infer that trial Voice Messaging exposes low-level
Calls API events: the Calls API documentation explicitly distinguishes its own applications.

- [Voice trial quotas and country list](https://www.infobip.com/docs/voice-and-video/getting-started)
- [Shared sender and trial limits](https://www.infobip.com/docs/get-started/build-and-go-live/free-trial)
- [Calls API prerequisites](https://www.infobip.com/docs/voice-and-video/calls)
- [WebSocket audio options](https://www.infobip.com/docs/voice-and-video/calls/use-websocket-streaming)

### Existing Twilio trial: investigate a turn-based flow without SIP

Current Voice trial docs allow restricted custom TwiML including Gather and Play, but block
Stream and Dial/Sip. The same page's call-creation section describes provider-template URLs
only. This ambiguity must be resolved for this account before claiming custom webhook calls
work. A turn-based speech/DTMF flow could avoid the paid SIP path if custom callbacks are
actually permitted. This is an architectural hypothesis, not a tested free call.

- [Trial API parameters, allowed/blocked verbs](https://www.twilio.com/docs/usage/trials/try-out-voice)
- [SIP upgrade requirement](https://www.twilio.com/docs/sip-trunking/scale-and-limits)

## Other options checked

| Provider | Finding / remaining blocker |
|---|---|
| Plivo | Advertises $10 no-card credits, but current self-service pricing limits coverage to US/India; global coverage is enterprise. Old global Zentrunk marketing alone is insufficient evidence for a free Bangladesh trial. |
| Telnyx | Developer trial docs describe $5 and verified-recipient calling. Signup help says no current promotional trial credit. Pretrial/AI credits differ from PSTN credit. Bangladesh routing, number provisioning and actual entitlement remain unconfirmed. |
| Vonage | Trial Voice targets the registered number and cannot use credit to buy a virtual number. Getting-started docs provide a test sender. Need proof of Bangladesh destination permission and custom NCCO/WebSocket access during trial. |
| Vapi free numbers | Current docs say inbound only; cannot originate the required outbound call. |
| Retell managed numbers | Bangladesh is absent from the current published supported international destination tables. Imported-provider calling has separate provider costs/limits. |
| Bandwidth Build | No-card trial has SIP/Voice, but official details restrict traffic to US/Canada and the verified mobile. |
| SignalWire trial | Official docs exclude international calls and outbound SIP endpoints; does not establish a Bangladesh path. |

Sources:

- [Plivo pricing](https://www.plivo.com/pricing/), [plans/regions](https://www.plivo.com/docs/faq/account/plans)
- [Telnyx trial](https://developers.telnyx.com/docs/account-setup/levels-and-capabilities/trial),
  [signup/credit statement](https://support.telnyx.com/en/articles/5295540-how-to-sign-up-for-a-telnyx-account),
  [pretrial](https://developers.telnyx.com/docs/account-setup/levels-and-capabilities/pretrial)
- [Vonage trial limits](https://api.support.vonage.com/hc/en-us/articles/212554438-What-are-the-limitations-of-a-trial-account),
  [Voice getting started](https://developer.vonage.com/en/voice/voice-api/getting-started)
- [Vapi phone calling](https://docs.vapi.ai/phone-calling)
- [Retell international destinations](https://docs.retellai.com/deploy/international-call)
- [Bandwidth trial details](https://dev.bandwidth.com/docs/voice/programmable-voice/build-free-trial/)
- [SignalWire trial](https://signalwire.com/docs/platform/trial-mode)

## Acceptance before recommending another signup

Verify both the call route and custom interaction entitlement, credit/card requirements,
number/caller-ID funding, Bengali speech/audio support and external AI/hosting usage. Clearly
label one-way playback, keypad IVR, turn-based speech and full-duplex audio separately.
An own-verified-number demo does not fulfill unrestricted calls to all customers. Browser/
WhatsApp calls are separate fallbacks. Preserve backend verification, read-back/confirmation,
idempotency and redaction; do not mark an order confirmed merely because its owner requested
a call. The local Twilio check blocks the SIP path; it is not a comprehensive test of every
Programmable Voice trial capability.

Independent research prompt: [Claude prompt](claude-free-calling-prompt.txt).

## Local trial API observation — 2026-11-02

The authorized own-number keypad capability probe made one create-call request after offline
and public webhook/audio checks. Twilio rejected it with HTTP 400, numeric code 0, citing limited
trial parameter access. The request contained custom Url, From, StatusCallback, TimeLimit and
Timeout; the generic response does not identify which field was rejected. No CallSid or webhook
interaction resulted. There was no retry, upgrade or purchase. Custom Bengali keypad access is
still unverified; see [probe scope and result](twilio-keypad-demo-bn.md).
