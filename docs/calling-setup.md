# Calling number and trial setup

Checked against official provider documentation on **2026-11-02**. No calling number has been
provisioned and no call has been placed by this setup guide.

**Current choice: Twilio.** Owner has a Trial account. Follow the new
[Twilio setup guide](twilio-setup-bn.md) and private local setup script.
The earlier [Brilliant walkthrough](brilliant-setup-bn.md) remains an alternative reference.

## First ask Brilliant about reusing the existing number

The owner confirmed that **+880XXXXXXXXXX** is a Brilliant Connect number. Brilliant's official
[business PBX page](https://pbx.brilliant.com.bd/) lists **CRM/API integration** and **SIP trunk
connectivity with an on-site IP PBX** in its enterprise offering. It uses manual registration
and pricing on request. Its Lite offering's advertised starting price does not establish that
it includes an external SIP trunk.

No public free external-SIP trial was established from the checked pages. A personal Connect
number does not automatically include business trunk credentials. Number reuse, AI order calls
and direct connectivity from LiveKit Cloud must be confirmed with Brilliant sales. In
particular, ask about reachability from a cloud server outside Bangladesh, media access and IP
allowlisting before assuming the published on-site PBX service works with LiveKit Cloud.

Official PBX sales contact: **sales@brilliant.com.bd**, **09638 383838**. A draft request to send
yourself (no message has been sent):

> আমার Brilliant Connect নম্বর +880XXXXXXXXXX। আমার e-commerce demo project-এর LiveKit AI
> agent দিয়ে বাংলাদেশি customer-এর order-confirmation call পরীক্ষা করতে চাই। এই নম্বরটি
> authorized caller ID হিসেবে রেখে outbound SIP trunk নেওয়া যাবে কি? LiveKit Cloud-এর মতো
> external cloud থেকে SIP ও audio সংযোগ অনুমোদিত কি? একটি test channel ও trial/test credit
> দেওয়া সম্ভব কি? প্রয়োজনীয় registration, SIP endpoint/authentication, IP restrictions,
> setup/monthly fee এবং mobile call rate জানাবেন। API থাকলে calling/media documentation-ও
> চাই।

Brilliant's personal unlimited-plan terms restrict commercial use; use a provider-approved
business arrangement for automated shop calls. Source:
[Brilliant Connect terms](https://app.brilliant.com.bd/terms).

## Alternative: Twilio trial for basic phone-call testing

Twilio currently advertises a **30-day trial with 75 Voice minutes**, with no credit card
required. Bangladesh is included in the supported trial countries. Trial calls stay within the
sign-up country and only verified recipients can be called (up to five verified numbers).
This is a test allowance, not a permanently free number or unrestricted customer calling.

1. Open [Twilio signup](https://www.twilio.com/try-twilio), create your account and verify your
   email and your own Bangladesh mobile number. Complete OTP/identity prompts yourself.
2. In Console, open **Communications → Voice → Overview → Try out Voice**. Complete the guided
   call to your own verified mobile. The provider supplies the trial originating number; this
   does not establish ownership of a permanent Bangladesh number.
3. Check the Console's **Free units tracker** and confirm that Voice is available for your
   account and destination. If number verification or a trial call fails, resolve it with
   provider support before buying a number or building the integration.
4. Twilio's current SIP limits page says **SIP trunking requires an upgraded account**. The
   free Voice trial therefore does not provide the existing LiveKit agent's SIP connection.
   Its Programmable Voice trial also restricts TwiML/media functionality. A successful guided
   test call is useful for basic testing but does not establish a free AI integration.
   Upgrade only after reviewing the cost and deciding to use this provider.
5. Once SIP access is confirmed, configure the provider's SIP hostname, username/password,
   authorized originating number and a LiveKit outbound trunk. Store secrets server-side,
   never in this document, browser code or chat. Then the project still needs the outbound
   dispatch and customer-confirmation worker implementation described in
   [Telegram commerce](telegram-commerce.md#phone-setup-still-needed).

For ordinary customer orders, unverified destination numbers require an appropriate paid
account. Provider minutes, number rental and the AI/LiveKit service are separate usage items;
do not assume a trial phone allowance covers the full AI call.

Sources: [trial entitlements and Bangladesh availability](https://www.twilio.com/docs/usage/trials),
[Voice trial and restrictions](https://www.twilio.com/docs/usage/trials/try-out-voice),
[SIP trial limits](https://www.twilio.com/docs/sip-trunking/scale-and-limits),
[LiveKit outbound setup](https://docs.livekit.io/telephony/making-calls/workflow-setup/).

## LiveKit's free number

LiveKit documents one free **US local number** on all Cloud plans and **50 inbound minutes**
on Build. Its managed phone numbers currently support **inbound calling only**. It can be used
to test a customer calling the agent, but does not supply the outbound customer-confirmation
calls requested for this project. Calling a US number from a Bangladesh SIM can itself incur
international charges.

Source: [LiveKit Phone Numbers](https://docs.livekit.io/telephony/start/phone-numbers/).

## Existing support number

The site already displays the owner-supplied **+880XXXXXXXXXX**. It is not connected to the AI
calling service. Ask its current provider whether your account includes an outbound SIP trunk,
PSTN/mobile destination access and permission to originate with that number. A displayed number
or an OTP verification alone is not a SIP account. Reuse is subject to provider approval.

Ask the provider:

> I want to connect a LiveKit AI agent to my existing +880XXXXXXXXXX number for outbound
> Bangladesh mobile order-confirmation calls. Do you offer an outbound SIP trunk and test
> credit? Please confirm the SIP endpoint/authentication method, authorized caller ID,
> destination restrictions, per-minute charges and any required account verification.

Do not order another number until the chosen provider confirms the desired route and caller
ID. No paid subscription, number purchase or customer call is enabled in the project yet.
