# বিনা পেমেন্টে সীমিত keypad demo

২ নভেম্বর ২০২৬: owner নিজের verified বাংলাদেশি নম্বরে একটি keypad trial call অনুমোদন করেছেন।
এই আলাদা capability test-এ বাংলা অডিও বাজবে, ফোনের keypad-এ `১` চাপলে স্থানীয় demo result
`confirmed` হবে। কোনো customer/order database সংযোগ, অর্ডার পরিবর্তন বা Telegram command নেই।
এটি AI কথোপকথন বা M7 COD campaign-এর acceptance নয়।

## সীমা

- `.env`-এ আগে থেকে থাকা Twilio credentials ব্যবহার হয়; token/phone console-এ ছাপা হয় না।
- `TWILIO_TRIAL_TO_NUMBER`: শুধু নিজের verified mobile, সঠিক E.164 format। বাংলাদেশি
  `017…` নম্বর আন্তর্জাতিক format-এ `+88017…`; `+880017…` নয়।
- `TWILIO_TRIAL_FROM_NUMBER`: Console → Voice → Try out Voice-এ ওই recipient-এর জন্য দেখানো caller।
- POST করার ঠিক আগে account অবশ্যই active **Trial** হতে হবে। Full/paid account প্রত্যাখ্যাত হয়।
- একবার POST করার আগেই `.local/twilio-keypad-demo/probe.sqlite3`-এ durable attempt claim হয়।
  timeout/rejection/restart-এর পরেও আর dial করে না। নতুন পরীক্ষা করতে owner-এর নতুন নির্দেশ প্রয়োজন;
  state মুছে স্বয়ংক্রিয়ভাবে retry করবেন না।
- Call request-এ `TimeLimit=60`, ring `Timeout=20`। কেবল prerecorded static বাংলা audio;
  LLM/STT/SIP/LiveKit billing নেই। Trial quota খরচ হতে পারে; upgrade/purchase করা হয় না।
- Twilio signature, account, To/From, CallSid এবং flow state যাচাই করে callback নেওয়া হয়।
  প্রথম digit outcome স্থির থাকে। Webhook URL এক ঘণ্টা পরে অকার্যকর।
- Access logs বন্ধ। Generic audio-তে customer data নেই। Private callback nonce প্রকাশ করবেন না।

## স্থানীয় চালানোর ধাপ

```powershell
.\.venv\Scripts\python.exe scripts/twilio_trial_probe.py prepare
.\.venv\Scripts\python.exe scripts/twilio_trial_probe.py serve
```

`prepare` project-এর configured edge-tts voice দিয়ে চারটি বাংলা MP3 তৈরি করে। `serve` কেবল
`127.0.0.1:8011`-এ আলাদা FastAPI app চালায়; মূল backend-এর routes/DB/background jobs নেই।
অন্য terminal-এ [Cloudflare-এর official executable](https://developers.cloudflare.com/tunnel/downloads/)
দিয়ে temporary tunnel চালান:

```powershell
.\.local\bin\cloudflared.exe tunnel --url http://127.0.0.1:8011 --no-autoupdate
.\.venv\Scripts\python.exe scripts/twilio_trial_probe.py configure-url --url https://YOUR-TEMPORARY-HOST.trycloudflare.com
.\.venv\Scripts\python.exe scripts/twilio_trial_probe.py verify-public
```

কলের আগে tests ও public health/audio/signature gate পাস করতে হবে। Owner-এর অনুমোদিত নম্বর
এবং একবারের test scope যাচাই করার পরেই নিচের **call** command ব্যবহার করুন:

```powershell
.\.venv\Scripts\python.exe scripts/twilio_trial_probe.py call
.\.venv\Scripts\python.exe scripts/twilio_trial_probe.py status
.\.venv\Scripts\python.exe scripts/twilio_trial_probe.py refresh
```

`status` private স্থানীয় result পড়ে, `refresh` provider-এর existing call status শুধু পড়ে। পরীক্ষা
শেষে এই demo server এবং tunnel process বন্ধ করুন; storefront/backend চালু রাখতে পারেন।

## যাচাই ও সিদ্ধান্ত

Offline tests: signed flow, official Twilio signature test vector, invalid signature/account/phone,
wrong call/step, malformed/empty input, expiry, first-result replay, durable single dial, trial-only
account, duration request, sanitized rejection এবং ambiguous timeout। সব HTTP provider request mocked।

বর্তমান [Twilio trial documentation](https://www.twilio.com/docs/usage/trials/try-out-voice)
restricted custom Gather/Play অনুমোদন করে, কিন্তু একই পৃষ্ঠার create-call অংশে template URL-এর
সীমা আছে। বাস্তব API test না হওয়া পর্যন্ত এই account-এ custom callback কাজ করে বলা যাবে না।
Provider বাধা দিলে সেটির code রিপোর্ট করে থামতে হবে—live call update দিয়ে trial restriction
এড়িয়ে যাওয়া বা paid upgrade করা এই পরীক্ষার অংশ নয়।

Security reference: [Twilio webhook signatures](https://www.twilio.com/docs/usage/webhooks/webhooks-security)।

## প্রথম বাস্তব পরীক্ষার ফল — ২ নভেম্বর ২০২৬

- চারটি MP3 তৈরি ও decode হয়েছে; greeting প্রায় ১০.২৫ সেকেন্ড। Public health/audio এবং
  unsigned callback rejection পাস করেছে। Ruff, frontend lint ও **৪৫২ Python tests** পাস।
- Owner-এর নিশ্চিত করা সঠিক E.164 To এবং Console-এ দেখানো trial From দিয়ে **একবার** POST করা হয়েছে।
- Twilio **HTTP 400**, numeric code `0` দিয়েছে: “Invalid or disallowed parameters provided”;
  বাকি message trial parameter access সীমিত বলেছে। CallSid তৈরি হয়নি, voice/digit callback আসেনি।
- Request-এ custom Url, From, StatusCallback, TimeLimit এবং Timeout ছিল। Response কোন field
  প্রত্যাখ্যান করেছে তা বলে না; custom Url একাই ব্যর্থতার কারণ বলা যাবে না।
- কোনো automatic retry, number purchase, paid account upgrade বা customer/order write হয়নি।
  এই ফল custom বাংলা keypad demo সফল হওয়ার প্রমাণ নয়।
- Prepared provider-template `Keyboard Input` দিয়ে Console থেকে পরবর্তী পরীক্ষা করা যায়;
  নতুন dial-এর আগে owner-এর নতুন নির্দেশ এবং সঠিক verified To প্রয়োজন। Existing attempt state
  রেখে দিন। এক মিনিটের সীমা ছাড়া নতুন পরীক্ষা নিঃশব্দে চালানো যাবে না।
