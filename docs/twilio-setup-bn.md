# Twilio → LiveKit setup

**বর্তমান খরচের সীমা: owner সম্পূর্ণ free setup চান (২ নভেম্বর ২০২৬)। Paid upgrade ও
SIP provisioning-এর পথ এখন স্থগিত। নিচের paid ধাপগুলো ভবিষ্যতের reference; এগুলো এখন
করতে বলা হচ্ছে না। Trial account-এর verification সম্পন্ন হয়েছে, কিন্তু পুরো LiveKit
outbound calling ফ্রি চালু হয়েছে এমন দাবি করা যাবে না।**

তথ্য যাচাই: **২ নভেম্বর ২০২৬**। Owner Twilio বেছে নিয়েছেন এবং Trial account আছে জানিয়েছেন।
Local project-এ provider নির্বাচন ও public API endpoints বসানো হয়েছে। Owner private `.env`-এ
Account SID/Auth Token দিয়েছেন; ২ নভেম্বর ২০২৬-এর read-only account check সফলভাবে active
**Trial** account শনাক্ত করেছে (`TRIAL_REQUIRES_UPGRADE`)। কোনো number কেনা, paid upgrade
বা phone call করা হয়নি। LiveKit trunk এখনো যুক্ত নয়।

## ১. Account credentials নিরাপদে বসান

Twilio Console-এর account details থেকে **Account SID (AC...)** ও **Auth Token** নিন।
এগুলো Twilio-এর Test Credentials বা SIP password নয়। Project-এর PowerShell-এ চালান:

```powershell
Set-Location D:\KothaAI
.\.venv\Scripts\python.exe scripts/twilio_setup.py configure-account
```

Script SID চাইবে, তারপর Auth Token চাইবে। Token লেখার সময় পর্দায় দেখা যাবে না। এটি শুধু
project-এর ignored root `.env`-এ সংরক্ষণ করবে। Chat-এ বা `web/.env.local`-এ দেবেন না।

সরাসরি file edit করতে চাইলে **`D:\KothaAI\.env`**-এর শেষের `TWILIO ACCOUNT` অংশে
`TWILIO_ACCOUNT_SID=` এবং `TWILIO_AUTH_TOKEN=`-এর পাশে Console-এর values বসিয়ে Save করুন।
এই দুটি ফাঁকা field স্থানীয় ফাইলে তৈরি করা আছে। তারপর চালান:

```powershell
.\.venv\Scripts\python.exe scripts/twilio_setup.py check
```

এটি Twilio-তে শুধু GET request করে। Trial হলে `TRIAL_REQUIRES_UPGRADE` দেখাবে; সেটি
account শনাক্ত হওয়ার ফল, SIP calling চালু হওয়ার প্রমাণ নয়। Pending setup-এ exit code 2
স্বাভাবিক। Report-এ token, SIP password বা phone number ছাপানো হয় না।

## ২. Trial-এ নিজের মোবাইলে basic call পরীক্ষা করুন

Twilio Console → `Communications → Voice → Overview → Try out Voice` খুলে নিজের verified
মোবাইল নম্বরে guided call দিন। Trial-এ একই sign-up country-এর verified নম্বরে পরীক্ষা
করতে হয়; account-পিছু সর্বোচ্চ পাঁচটি verified recipient থাকে। নতুন Voice trial-এর
TwiML/media সীমাবদ্ধতা আছে। এটি পুরো LiveKit agent-এর পরীক্ষা নয়।
[Official Voice trial guide](https://www.twilio.com/docs/usage/trials/try-out-voice)।

## ৩. SIP ব্যবহারের জন্য paid account প্রস্তুত করুন

Twilio-এর বর্তমান SIP limits পেজ অনুযায়ী SIP trunking account upgrade-এর পরে পাওয়া যায়।
Console-এর upgrade flow, billing/payment এবং প্রয়োজনীয় verification নিজের account থেকে
সম্পন্ন করুন। এই project বা setup script account upgrade বা payment করে না।
[SIP trial limits](https://www.twilio.com/docs/sip-trunking/scale-and-limits)।

Outbound caller ID হিসেবে Twilio account-এর একটি voice-enabled number অথবা Twilio-তে
অনুমোদিত verified caller ID দরকার। Site-এর Brilliant support number স্বয়ংক্রিয়ভাবে caller
ID হবে না। ব্যবহার করতে চাইলে Twilio-এর verification ও route support নিশ্চিত করতে হবে।
নম্বর কেনার আগে Console-এ তার recurring price ও Voice capability দেখুন।

## ৪. Twilio outbound SIP trunk তৈরি করুন

Twilio Console-এ `Elastic SIP Trunking → Trunks` থেকে একটি trunk তৈরি করুন। আলাদা নাম দিন,
যেমন `Deshi Bazar`। এর **Termination SIP domain** কনফিগার করুন; সেটি একটি unique
`...pstn.twilio.com` address হবে। Trunk-এর **TK... SID** সংরক্ষণ করুন।

এরপর `Voice → Credential lists` থেকে নতুন SIP username ও শক্ত password তৈরি করুন।
Trunk খুলে `Termination → Authentication → Credential Lists`-এ সেটি যুক্ত করে Save করুন।
এই SIP password ও account Auth Token আলাদা।
[LiveKit-এর Twilio configuration guide](https://docs.livekit.io/telephony/start/providers/twilio/)।

Twilio Console-এর `Voice → Settings → Geo permissions`-এ প্রয়োজনীয় Bangladesh destination
range চালু আছে কি না দেখুন এবং Save করুন। একই পেজের Phone Number Permission Check দিয়ে
নিজের test number-এর range যাচাই করা যায়। Programmable Voice ও Elastic SIP Trunking উভয়ের
ক্ষেত্রে এই permission প্রযোজ্য।
[Geographic permissions](https://www.twilio.com/docs/sip-trunking/voice-dialing-geographic-permissions)।

## ৫. Trunk settings local project-এ বসান

```powershell
.\.venv\Scripts\python.exe scripts/twilio_setup.py configure-trunk
```

Script চাইবে: Twilio trunk SID (`TK...`), authorized From number (`+country...`), SIP username
ও SIP password। Password hidden থাকবে। তারপর `check` আবার চালান। এটি যাচাই করে:

- Account active এবং Full কি না।
- Trunk একই account-এর এবং valid Twilio termination domain ব্যবহার করে কি না।
- From number account-এর voice-enabled number অথবা verified caller ID কি না।
- SIP username trunk-এর সঙ্গে যুক্ত credential list-এ আছে কি না।
- সংযোগ থাকলে LiveKit trunk-এর address/number/username মেলে কি না।

এটি SIP password-এর কার্যকারিতা, number-এর actual route permission বা audio পরীক্ষা করে না।
Provider list-এর প্রথম 1000 item-এ match না পেলে চেক বন্ধ হবে; বড় account-এ resourceটি
manual যাচাই করতে হবে।

## ৬. LiveKit trunk যুক্ত করুন

Project-এর existing `LIVEKIT_URL`, `LIVEKIT_API_KEY`, `LIVEKIT_API_SECRET` ঠিক থাকলে চালান:

```powershell
.\.venv\Scripts\python.exe scripts/twilio_setup.py link-livekit
```

এই command আগে Twilio checks করে, তারপর matching LiveKit outbound trunk থাকলে সেটিই
ব্যবহার করে; না থাকলে একটি তৈরি করে। নতুন ID private `.env`-এর
`LIVEKIT_OUTBOUND_TRUNK_ID`-এ রাখে। এটি Twilio number কেনে না, Twilio configuration বদলায়
না এবং কোনো phone call দেয় না। আগে থেকে configured ID-এর settings না মিললে overwrite
করার বদলে mismatch জানায়। Password rotation existing trunk-এ নিজে থেকে হয় না।

`SETUP_LINKED` মানে configuration মিলে trunk পাওয়া গেছে। এর অর্থ customer calling চালু
হয়ে গেছে নয়। [LiveKit outbound trunk API](https://docs.livekit.io/telephony/making-calls/outbound-trunk/)।

## ৭. Runtime integration এখনও বাকি

এই ধাপ connection setup gate। `/confirm` এখনও call করে না এবং order pending রাখে।
Owner-এর `/calling_status` স্থানীয় configuration-এর অবস্থা জানায়; এটি remote account
check নয়। Outbound call queue, worker dispatch, customer verification/read-back, audited
confirmation, duplicate-call protection, hang-up/no-answer ও owner result notification
সংযোগের পরের implementation gate। M7 batch campaign শুরু করা হয়নি।

Private `.env` বদলানোর পরে backend process restart করলে `/calling_status` নতুন স্থানীয়
settings দেখাবে। CLI `check` প্রতিবার `.env` নতুন করে পড়ে।

Connection setup এবং প্রয়োজনীয় test access পাওয়ার পরে নিজের মোবাইলে actual AI call
পরীক্ষা করতে হবে। শুধু setup check দিয়ে live-call success দাবি করা হবে না।
