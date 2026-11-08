# Brilliant দিয়ে KothaBot-এর calling setup

তথ্য যাচাই: **২ নভেম্বর ২০২৬**। আপনার বর্তমান নম্বর: **+880XXXXXXXXXX**।
এটি সাইটে support number হিসেবে আছে; AI calling এখনো সংযুক্ত হয়নি।

## ১. আগে প্রয়োজনীয় service নিশ্চিত করুন

আপনার দরকার **বাংলাদেশের মোবাইল নম্বরে outbound SIP calling**, যেখানে LiveKit AI agent
customer-এর সঙ্গে কথা বলতে পারবে। Brilliant-এর business PBX পেজে enterprise service-এর
সঙ্গে SIP trunk ও CRM/API integration আছে। Registration manual এবং দাম প্রয়োজন অনুযায়ী।
সাধারণ Brilliant Connect app account থেকেই এই সুবিধা পাওয়া নিশ্চিত নয়।

যোগাযোগ: **sales@brilliant.com.bd**, ফোন **09638 383838**।
[Official PBX পেজ](https://pbx.brilliant.com.bd/)।

প্রথমে এই মেসেজটি দিন:

> বিষয়: Existing Brilliant number দিয়ে LiveKit AI outbound calling trial
>
> আমার Brilliant Connect নম্বর +880XXXXXXXXXX। আমার e-commerce demo project-এ LiveKit AI
> agent দিয়ে বাংলাদেশি customer-এর order-confirmation call করতে চাই। প্রথমে নিজের
> মোবাইলে পরীক্ষা করব। আমার বর্তমান নম্বর caller ID হিসেবে রেখে একটি outbound SIP trunk
> এবং একটি test channel দেওয়া যাবে কি? Trial/test credit আছে কি?
>
> LiveKit Cloud-এর external server থেকে SIP signaling ও RTP audio অনুমোদিত কি? LiveKit
> SIP REGISTER করে না; INVITE authentication বা অনুমোদিত IP দিয়ে trunk দরকার। এই পদ্ধতি
> সমর্থিত কি? Existing নম্বরটি ব্যবহার করা যাবে, নাকি অন্য business number নিতে হবে?
>
> SIP endpoint, authentication পদ্ধতি, dial format, codec/transport, IP restrictions,
> setup/monthly fee, minimum recharge, tax-সহ mobile call rate এবং registration-এর জন্য
> প্রয়োজনীয় কাগজপত্র জানাবেন। API প্রয়োজন হলে সংশ্লিষ্ট documentation-ও চাই।

এই গাইড থেকে কোনো email পাঠানো হয়নি। নিজের email বা provider-এর support channel দিয়ে
পাঠাতে পারবেন। Free external-SIP trial-এর প্রকাশ্য নিশ্চয়তা পাওয়া যায়নি; লিখিত উত্তর নিন।

## ২. Lite registration-এর ধাপ, যদি সেই account প্রয়োজন হয়

[Registration form](https://pbx.brilliant.com.bd/Account/RegistrationForm) খুলুন। Form-এ
বর্তমানে ৫টি extension × ১০ টাকা = **৫০ টাকা/মাস** দেখায়। এটি external SIP trunk-এর
দাম বা অন্তর্ভুক্তির প্রমাণ নয়। আপনার ব্যবহার উপযোগী package Brilliant নিশ্চিত করলে:

1. Extension-এর সংখ্যা নির্বাচন করুন।
2. `Brilliant Number`-এর prefix selector ও number field মিলিয়ে নিজের নম্বর দিন। একই prefix
   দুইবার দেবেন না; field-এর দেখানো format অনুসরণ করুন।
3. `Send OTP` চাপুন। নিজের account-এ পাওয়া code দিয়ে `Confirm` করুন।
4. `PBX Name`-এ যেমন `Deshi Bazar`, নিজের নাম, email ও নতুন password দিন।
5. Form-এর terms পড়ুন এবং `NEXT` দিন। পরের ধাপে দেখানো package, charge ও account
   activation-এর নির্দেশনা অনুসরণ করুন। পরের payment screen এখানে যাচাই করা হয়নি।

OTP ও password নিজে লিখবেন। Enterprise registration-এর জন্য sales যে কাগজপত্র চাইবে,
সেগুলো তাদের যাচাইকৃত channel-এ জমা দিন; কোন document লাগবে এখানে অনুমান করা হয়নি।

## ৩. App extension যোগ করা, যদি PBX account চালু হয়

Brilliant-এর official FAQ অনুযায়ী `Manage App Extension → Add` থেকে Brilliant নম্বরসহ
extension যোগ করা যায়। ওই নম্বরে পাঠানো confirmation link-এ `Agree` করলে তা active হয়।
এতে app-টিকে PBX extension করা যায়; এটি external LiveKit SIP trunk provisioning-এর
সমতুল্য নয়। [Official FAQ](https://pbx.brilliant.com.bd/Report/Content/PDF/Brilliant%20PBX%20FAQ.pdf)।

## ৪. Provider থেকে যে connection details নিতে হবে

| তথ্য | কী কাজে লাগবে |
|---|---|
| SIP server/proxy hostname ও port | কোথায় call request যাবে |
| Authentication পদ্ধতি | INVITE username/password নাকি IP অনুমোদন |
| SIP username/auth ID ও password | Trunk authentication, যদি প্রয়োজন হয় |
| Authorized caller ID | +880XXXXXXXXXX অনুমোদিত কি না |
| Destination number format | +8801…, 8801… বা অন্য provider format |
| Transport ও audio codec | SIP signaling ও audio compatibility |
| Cloud/IP/media restrictions | LiveKit Cloud থেকে দুই পাশে audio পৌঁছাতে পারবে কি না |
| Test balance, concurrent call limit ও rate | পরীক্ষার সীমা ও খরচ |

**সামঞ্জস্যের শর্ত:** LiveKit সরাসরি SIP REGISTER সমর্থন করে না। Brilliant যদি কেবল
registration-নির্ভর softphone connection দেয়, তবে direct configuration যথেষ্ট হবে না।
Provider-এর compatible trunk অথবা অনুমোদিত অতিরিক্ত SIP bridge-এর নকশা প্রয়োজন হতে পারে।
শেষেরটি সম্ভাব্য implementation পথ; Brilliant-এর অনুমোদিত সমাধান হিসেবে যাচাই হয়নি।
[LiveKit SIP capabilities](https://docs.livekit.io/telephony/)।

## ৫. Compatible trunk পেলে LiveKit-এ যোগ করা

শুধু provider compatibility নিশ্চিত হওয়ার পর:

1. [LiveKit Cloud](https://cloud.livekit.io/) খুলে project নির্বাচন করুন।
2. `Telephony → SIP trunks → Create new trunk` খুলুন।
3. Direction `Outbound` দিন। `Trunk details`-এ provider-এর hostname, অনুমোদিত caller
   number ও authentication বসান। প্রয়োজনে `JSON editor` ব্যবহার করুন।
4. Provider যে transport ও IP অনুমোদনের পদ্ধতি দিয়েছে, সেটি মিলিয়ে দিন।
5. `Create` করে পাওয়া trunk ID সংরক্ষণ করুন।

Username/password authentication হলে JSON editor-এর কাঠামো এমন হতে পারে:

```json
{
  "name": "Deshi Bazar - Brilliant outbound",
  "address": "PROVIDER_CONFIRMED_SIP_HOST",
  "numbers": ["+880XXXXXXXXXX"],
  "auth_username": "PROVIDER_AUTH_USERNAME",
  "auth_password": "PROVIDER_AUTH_PASSWORD"
}
```

এটি একটি অসম্পূর্ণ template। Hostname/credentials উদাহরণ থেকে অনুমান করবেন না; caller
number-টিও provider অনুমোদন করলে ব্যবহার করবেন। IP-based authentication হলে provider ও
LiveKit নির্দেশনা অনুযায়ী authentication fields বদলাবে। Credentials server-side বা private
LiveKit configuration-এ রাখবেন; source code/git/chat-এ দেবেন না।
[LiveKit outbound trunk নির্দেশনা](https://docs.livekit.io/telephony/making-calls/outbound-trunk/)।

## ৬. Project-এর বাকি integration

Trunk তৈরি করলে শুধু provider সংযোগ তৈরি হবে। বর্তমান project-এ এখনো outbound dispatch,
customer confirmation call worker এবং call-result handling তৈরি হয়নি। সেটি যোগ করলে
নির্ধারিত flow হবে:

```text
Owner-এর Telegram /confirm DB-...
→ backend order ও calling configuration যাচাই
→ LiveKit agent এবং outbound call চালু
→ customer-এর কাছে অর্ডারের বিবরণ পড়ে নিশ্চিতকরণ চাওয়া
→ customer স্পষ্টভাবে সম্মতি দিলে audited confirmation
→ owner-কে ফলাফল জানানো
```

কল না ধরা, busy, ভুল নম্বর বা অস্পষ্ট সম্মতিতে order pending থাকবে। Owner-এর call request
নিজে customer-এর confirmation নয়। এখন `/confirm` স্পষ্ট করে `CALLING_NOT_CONFIGURED`
জানায় এবং কোনো কল করে না।

## ৭. প্রথম পরীক্ষা

আপনার নিজের অনুমোদিত মোবাইল দিয়ে শুরু করুন: ফোন বাজে কি না, সঠিক caller ID দেখা যায় কি
না, দুই পাশের audio আসে কি না এবং call কাটলে connection বন্ধ হয় কি না দেখুন। এরপর
একটি test order দিয়ে সম্মতি, অস্বীকৃতি, no-answer এবং একই request পুনরায় আসার পরিস্থিতি
পরীক্ষা করতে হবে। Charges provider-এর call record/balance-এর সঙ্গে মিলিয়ে নেবেন।

সবশেষে একবারে একটি test channel দিয়ে owner command চালু হবে। Provider-এর SIP endpoint,
authentication type, existing number ব্যবহারের অনুমতি ও cloud compatibility পাওয়া পর্যন্ত
প্রথম ধাপের sales enquiry-ই আপনার করণীয়।
