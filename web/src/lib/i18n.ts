export type Language = "en" | "bn";
export const LANGUAGE_COOKIE = "deshi-language";
export function normalizeLanguage(value: unknown): Language {
  return value === "bn" ? "bn" : "en";
}

// Stable Bangla source copy is separate from stored form values and customer content.
export const english: Record<string, string> = {
  ছাড়: "off",
  "ফ্রি ডেলিভারি": "Free delivery",
  "ফোনে সহায়তা": "Phone support",
  "দোকান দেখুন": "View storefront",
  "Staff লগইন": "Staff sign in",
  "Staff লগইন আলাদা window-তে খুলুন": "Open staff sign in in a separate window",
  "অর্ডার, কথোপকথন ও অনুমোদন এখান থেকে পরিচালনা করুন।":
    "Manage orders, conversations and approvals from your staff workspace.",
  "এই অ্যাকাউন্টে staff access নেই। অ্যাডমিন অ্যাকাউন্ট দিয়ে লগইন করুন।":
    "This account does not have staff access. Sign in with an admin account.",
  "এই window-র staff login দোকানের customer login থেকে আলাদা।":
    "Staff sign-in in this window is separate from customer sign-in on the storefront.",
  "অ্যাডমিন প্যানেলে লগইন করুন": "Sign in to the admin panel",
  "আপনি লগইন আছেন": "You are signed in as",
  "অ্যাডমিন প্যানেল খুলুন": "Open admin panel",
  ব্যাগে: "In bag",
  বিস্তারিত: "Details",
  "হয়ে গেছে, পরিবর্তনটা সম্পন্ন হয়েছে।":
    "Done, the change has been completed.",
  "ঠিক আছে, কিছুই বদলানো হয়নি। কী ঠিক করতে চান বলুন?":
    "Okay, nothing was changed. What would you like to adjust?",
  "ইমেইলের confirmation link-এ ক্লিক করুন, তারপর লগইন করুন।":
    "Check your email for the confirmation link, then sign in.",
  "আপনার তথ্য সংরক্ষণ হয়েছে। এবার অর্ডার করতে পারেন।":
    "Your details are saved. You're ready to place an order.",
  "আপনার অ্যাকাউন্ট": "Your account",
  "দেশি বাজারে স্বাগতম": "Welcome to Deshi Bazar",
  "একটি অ্যাকাউন্টে আপনার কেনাকাটা ও অর্ডারের খবর।":
    "Your shopping and order updates, all in one account.",
  "অপেক্ষা করুন…": "Please wait…",
  "আপনার নাম": "Your name",
  "মোবাইল নম্বর": "Mobile number",
  শহর: "City",
  "Dhaka / ঢাকা": "Dhaka",
  "সংরক্ষণ হচ্ছে…": "Saving…",
  "তথ্য সংরক্ষণ করুন": "Save details",
  "ব্যাগে ফিরে যান →": "Back to your bag →",
  লগআউট: "Sign out",
  লগইন: "Sign in",
  "নতুন অ্যাকাউন্ট": "Create account",
  ইমেইল: "Email",
  পাসওয়ার্ড: "Password",
  "লগইন করুন": "Sign in",
  "অ্যাকাউন্ট তৈরি করুন": "Create account",
  "অর্ডার করার আগে ইমেইল নিশ্চিত করা প্রয়োজন।":
    "Confirm your email before placing an order.",
  অর্ডার: "Orders",
  কথোপকথন: "Conversations",
  অনুমোদন: "Approvals",
  পণ্য: "Products",
  পরিসংখ্যান: "Metrics",
  "অ্যাডমিন বা viewer অ্যাকাউন্ট দিয়ে লগইন করুন।":
    "Sign in with an admin or viewer account.",
  "এটি staff-এর জন্য": "Staff access only",
  "আপনার অ্যাকাউন্টে staff role নেই। নিজের অর্ডার দেখতে নিচের বাটনে যান।":
    "Your account does not have staff access. You can view your own orders below.",
  "আমার অর্ডার": "My orders",
  পরিচালনা: "Workspace",
  "শুধু redacted তথ্য": "Redacted data only",
  "অনুমোদিত staff access": "Authorized staff access",
  "Realtime যুক্ত": "Live updates connected",
  "প্রতি ৫ সেকেন্ডে রিফ্রেশ": "Refreshing every 5 seconds",
  রিফ্রেশ: "Refresh",
  "তথ্য আসছে…": "Loading…",
  "তালিকায় ফিরুন": "Back to the list",
  "বিস্তারিত আসছে…": "Loading details…",
  "অর্ডারের ইতিহাস": "Order history",
  "AI কথোপকথন দেখুন →": "View AI conversation →",
  "ভয়েস কল": "Voice call",
  চ্যাট: "Chat",
  সারসংক্ষেপ: "Summary",
  "কথোপকথন শেষ হলে সারসংক্ষেপ তৈরি হবে।":
    "A summary will appear when the conversation ends.",
  কথাবট: "KothaBot",
  কাস্টমার: "Customer",
  "এখনো কোনো transcript নেই।": "No transcript yet.",
  "এখনো কোনো tool call নেই।": "No tool calls yet.",
  "এই রেকর্ডটি বর্তমান তালিকায় নেই অথবা আপনার access নেই।":
    "This record is outside the current list or you don't have access.",
  "অর্ডার নম্বর খুঁজুন…": "Search order number…",
  "অর্ডার নম্বর": "Order number",
  অবস্থা: "Status",
  মোট: "Total",
  "পরিবর্তন করেছেন": "Updated by",
  সময়: "Time",
  "কোনো অর্ডার নেই।": "No orders found.",
  "সর্বশেষ ২০০টি অর্ডার।": "Latest 200 orders.",
  "ঠিকানা, পণ্যের বিবরণ ও event history viewer-কে দেখানো হয় না।":
    "Addresses, item details and event history are hidden from viewers.",
  চ্যানেল: "Channel",
  "সব চ্যানেল": "All channels",
  ভয়েস: "Voice",
  ফলাফল: "Outcome",
  "সব ফলাফল": "All outcomes",
  চলমান: "Active",
  "সমাধান হয়েছে": "Resolved",
  অসমাধান: "Unresolved",
  উদ্দেশ্য: "Intent",
  "সব উদ্দেশ্য": "All intents",
  "বাংলাদেশের তারিখ": "Date in Bangladesh",
  সমাধান: "Resolved",
  "শেষ হয়েছে": "Ended",
  "এই ফিল্টারে কোনো কথোপকথন নেই।": "No conversations match these filters.",
  "সর্বশেষ ২০০টি কথোপকথন · ব্যক্তিগত তথ্য redacted":
    "Latest 200 conversations · Personal information is redacted",
  নাম: "Name",
  দাম: "Price",
  স্টক: "Stock",
  "পণ্যের দাম ও stock এখানে শুধু দেখা যায়।":
    "Product prices and stock are read-only here.",
  "কোনো অনুমোদনের অনুরোধ নেই।": "No approval requests.",
  সম্পূর্ণ: "Full amount",
  প্রত্যাখ্যান: "Reject",
  "প্রদর্শিত দিনগুলোর কথোপকথন": "Conversations in the displayed period",
  "শেষ ৭ দিন · Median voice latency": "Last 7 days · Median voice latency",
  "শেষ ৭ দিন · P90 voice latency": "Last 7 days · P90 voice latency",
  "প্রতিদিনের হিসাব": "Daily activity",
  দিন: "Day",
  "কথোপকথন হলে এখানে মাপা ফলাফল দেখা যাবে।":
    "Measured results will appear after conversations take place.",
  "Latency breakdown · শেষ ৭ দিন": "Latency breakdown · Last 7 days",
  ধাপ: "Stage",
  "সর্বশেষ সর্বোচ্চ ১,০০০টি turn-এর নমুনা। অনুপস্থিত latency শূন্য হিসেবে গণনা হয় না।":
    "A sample of up to 1,000 recent turns. Missing latency values are excluded.",
  "অনুমোদনের সিদ্ধান্ত": "Approval decision",
  "অনুমোদন নিশ্চিত করুন": "Confirm approval",
  "প্রত্যাখ্যান নিশ্চিত করুন": "Confirm rejection",
  "সিদ্ধান্ত audit log-এ থাকবে। Demo shop-এ প্রকৃত refund পাঠানো হয় না।":
    "The decision will be recorded in the audit log. This demo does not issue real refunds.",
  "ফিরে যান": "Go back",
  "সিদ্ধান্ত সংরক্ষণ": "Save decision",
  ঢাকা: "Dhaka",
  "অর্ডার হয়ে গেছে!": "Your order is placed!",
  "আপনার অর্ডার নম্বর": "Your order number",
  "ক্যাশ অন ডেলিভারি": "Cash on delivery",
  "Demo payment সম্পন্ন · কোনো টাকা নেওয়া হয়নি":
    "Demo payment complete · No money was collected",
  "কথাবটকে এই অর্ডার নম্বর এবং ফোনের শেষ চার সংখ্যা বলুন। এক অর্ডারের নির্দিষ্ট পণ্যের quantity বদলাতেও সাহায্য করবে।":
    "Give KothaBot this order number and the last four digits of your phone number. It can help change one item's quantity in your order.",
  "অর্ডারের বিস্তারিত দেখুন": "View order details",
  "আপনার কেনাকাটার ব্যাগ": "Your shopping bag",
  "ব্যাগে এখনো কিছু নেই": "Your bag is empty",
  "পছন্দের পণ্যগুলো এখানে জমা করুন।": "Add a few of your everyday favorites.",
  "কেনাকাটা শুরু করুন": "Start shopping",
  "দাম লোড হচ্ছে…": "Loading price…",
  "/ টি": "/ each",
  স্টকে: "In stock:",
  "টি আছে। পরিমাণ কমান।": "available. Please reduce the quantity.",
  "পরিমাণ কমান": "Decrease quantity",
  "পরিমাণ বাড়ান": "Increase quantity",
  "পণ্য সরান": "Remove item",
  "← আরও পণ্য দেখুন": "← Continue shopping",
  "অর্ডারের হিসাব": "Order summary",
  "পণ্যের মূল্য": "Subtotal",
  ডেলিভারি: "Delivery",
  "(শহর অনুযায়ী)": "(based on your city)",
  "৳৬০–১২০": "৳60–120",
  সর্বমোট: "Total",
  "ডেলিভারি ছাড়া": "Before delivery",
  "অর্ডার করতে লগইন করুন": "Sign in to check out",
  "আগে নাম, ফোন ও শহর দিন": "Add your name, phone and city first",
  "সম্পূর্ণ ডেলিভারি ঠিকানা": "Full delivery address",
  "বাসা, রোড, এলাকা, শহর": "House, road, area, city",
  "পেমেন্টের মাধ্যম": "Payment method",
  "এটি demo payment। কোনো টাকা নেওয়া হবে না; অর্ডারটি demo-paid হিসেবে সংরক্ষণ হবে। PIN বা OTP দেবেন না।":
    "This is a demo payment. No money will be collected; the order will be marked demo-paid. Do not enter a PIN or OTP.",
  "অর্ডার হচ্ছে…": "Placing your order…",
  "অর্ডার নিশ্চিত করুন": "Place order",
  "Demo payment ও অর্ডার করুন": "Complete demo payment & order",
  "চূড়ান্ত দাম ও stock সার্ভার যাচাই করবে।":
    "Final prices and availability are checked at checkout.",
  "দেশি বাজার": "Deshi Bazar",
  "আপনার প্রতিদিনের দোকান। আপনার ভাষায় পাশে।":
    "Your everyday shop. Here for you in your language.",
  "KothaBot portfolio demo · অনলাইন পেমেন্টে প্রকৃত টাকা নেওয়া হয় না।":
    "KothaBot portfolio demo · Online payments do not collect real money.",
  "আপনার অর্ডারগুলো": "Your orders",
  "অর্ডার দেখতে লগইন করুন": "Sign in to view your orders",
  "অর্ডার আসছে…": "Loading your orders…",
  "এখনো কোনো অর্ডার নেই": "No orders yet",
  "পণ্য দেখুন": "Explore the collection",
  "ডেলিভারিসহ মোট": "Total including delivery",
  "ডেলিভারির সময় পরিশোধ": "Pay on delivery",
  "পরিবর্তন বা সাহায্য লাগলে কথাবটকে অর্ডার নম্বরটি বলুন।":
    "Need a change or some help? Share this order number with KothaBot.",
  "সব পণ্য": "All products",
  পোশাক: "Clothing",
  ইলেকট্রনিক্স: "Electronics",
  নিত্যপণ্য: "Groceries",
  অ্যাক্সেসরিজ: "Accessories",
  "ছোট ছোট পছন্দে, ঘর হোক আপন": "LITTLE CHOICES. EVERYDAY COMFORT.",
  "প্রতিদিনের প্রয়োজন।": "Everyday essentials.",
  "একটু দেশি ছোঁয়া।": "A little deshi touch.",
  "পছন্দের পোশাক থেকে ঘরের নিত্যপণ্য—সব এক জায়গায়।":
    "From your favorite clothes to everyday groceries, all in one place.",
  "নিশ্চিন্তে কিনুন, বাংলায় কথা বলুন।":
    "Shop with confidence. Get help in your language.",
  "আপনার জন্য বাছাই করা ২৫টি পণ্য": "25 thoughtfully selected essentials",
  দেশি: "Deshi",
  বাজার: "Bazar",
  "সাথে থাকুক ভালো লাগা": "A little joy, every day",
  "নিজের মতো কেনাকাটা": "Shopping that feels like you",
  "সাহায্য লাগবে?": "Need a hand?",
  "বাংলাতেই বলুন।": "We're here to help.",
  "সারা বাংলাদেশে ডেলিভারি": "Delivery across Bangladesh",
  "বাংলা AI সহায়তা": "English & Bangla AI support",
  "এক ব্যাগে সব পছন্দ": "All your favorites in one bag",
  "যা কিছু আপনার প্রয়োজন": "Find your everyday favorites",
  "পণ্য খুঁজুন": "Search products",
  "কী খুঁজছেন?": "What are you looking for?",
  "পণ্য সাজান": "Sort products",
  "বাছাই করা": "Featured",
  "দাম: কম থেকে বেশি": "Price: low to high",
  "দাম: বেশি থেকে কম": "Price: high to low",
  "আবার চেষ্টা করুন": "Try again",
  "পণ্য আসছে…": "Loading products…",
  "এই নামে কোনো পণ্য পাওয়া যায়নি। অন্য নামে খুঁজুন।":
    "No products found. Try another search.",
  "বিশেষ দাম · demo": "Special price · demo",
  "স্টক শেষ": "Out of stock",
  "ব্যাগে নিন": "Add to bag",
  "পণ্যের ছবি AI-তৈরি ও rating নমুনা। demo চিহ্নিত কাটা দাম নমুনা; % ছাড় সক্রিয় অফার।":
    "Images are AI-generated and ratings are samples. Prices marked demo are illustrative; percentage discounts are active offers.",
  "দোকান অনলাইনে। কথাটা হোক আপন ভাষায়।":
    "An online shop. A familiar conversation.",
  "অর্ডারের খবর, পণ্য পরিবর্তন বা যেকোনো প্রশ্ন—পাশের সহায়তা বাটনে কথা বলুন।":
    "Track an order, change an item or ask a question. Tap the support button to talk to us.",
  "বন্ধ করুন ×": "Close ×",
  "AI-তৈরি demo ছবি": "AI-generated demo image",
  "আপনার প্রতিদিনের জন্য বাছাই করা পণ্য।":
    "A thoughtfully selected everyday essential.",
  "স্টকে আছে": "In stock:",
  টি: "items",
  "ব্যাগে যোগ করুন": "Add to bag",
  "দেশজ পছন্দ, প্রতিদিনের আনন্দ": "Local favorites. Everyday joy.",
  "ঢাকায় ডেলিভারি ৳৬০ · ঢাকার বাইরে ৳১২০":
    "Delivery ৳60 in Dhaka · ৳120 elsewhere",
  "প্রধান নেভিগেশন": "Main navigation",
  কেনাকাটা: "Shop",
  অ্যাকাউন্ট: "Account",
  ব্যাগ: "Bag",
  "চ্যাট চালু করা যাচ্ছে না।": "Chat is unavailable right now.",
  "কোনো উত্তর পাওয়া যায়নি।": "No reply was received.",
  "উত্তর আসার সময় সংযোগ বিচ্ছিন্ন হয়েছে। আবার চেষ্টা করুন।":
    "The connection was interrupted. Please try again.",
  "জি, নিশ্চিত করছি।": "Yes, I confirm.",
  "না, পরিবর্তন করবেন না।": "No, don't make the change.",
  আপনি: "You",
  "কথাবট সহায়তা": "KothaBot support",
  "দেশি বাজারের AI সহকারী": "Deshi Bazar's AI assistant",
  "সহায়তা ছোট করুন": "Minimize support",
  "কল সংযুক্ত হচ্ছে…": "Connecting your call…",
  "বলুন, আমি শুনছি…": "Go ahead, I'm listening…",
  "মাইক্রোফোন চালু · চাইলে নিচে টাইপ করুন":
    "Microphone on · You can also type below",
  "কীভাবে সাহায্য করতে পারি?": "How can we help?",
  "অর্ডারের খবর নিন, পরিবর্তন করুন বা দোকান সম্পর্কে জিজ্ঞেস করুন।":
    "Track an order, request a change or ask about our shop.",
  "আমি AI সহকারী। বাংলায় কথা বলতে পারেন।":
    "I'm an AI assistant. You can speak English or Bangla.",
  "একটু দেখছি…": "Let me check…",
  "পরিবর্তনটি মিলিয়ে নিন": "Review this change",
  "হ্যাঁ, নিশ্চিত করুন": "Yes, confirm",
  "না, বাতিল করুন": "No, cancel",
  "কল শেষ করুন": "End call",
  "চ্যাট শুরু করুন": "Start chat",
  "ভয়েস কলে কথা বলুন": "Start a voice call",
  "কল ও চ্যাট আলাদা কথোপকথন।": "Calls and chats are separate conversations.",
  "এই কথোপকথন শেষ করুন": "End this conversation",
  "আপনার বার্তা": "Your message",
  "বাংলায় লিখুন…": "Type your message…",
  "বার্তা পাঠান": "Send message",
  সহায়তা: "Support",
  "কথা বলুন": "Let's talk",
  "আগে লগইন করুন।": "Please sign in first.",
  "সংযোগ পাওয়া যাচ্ছে না। আবার চেষ্টা করুন।":
    "Unable to connect. Please try again.",
  "একটি সমস্যা হয়েছে। আবার চেষ্টা করুন।":
    "Something went wrong. Please try again.",
  "এই মুহূর্তে দোকানের সাথে সংযোগ করা যাচ্ছে না। পরে আবার চেষ্টা করুন।":
    "The shop is unavailable right now. Please try again later.",
  "নিশ্চিত করার অপেক্ষায়": "Awaiting confirmation",
  কনফার্মড: "Confirmed",
  "প্যাক করা হয়েছে": "Packed",
  "পথে আছে": "Shipped",
  "ডেলিভারি হয়েছে": "Delivered",
  বাতিল: "Cancelled",
};

const bangla = new Map(Object.entries(english).map(([bn, en]) => [en, bn]));
export function translate(source: string, language: Language): string {
  const key = source.replace(/\s+/g, " ").trim();
  return language === "en"
    ? Object.hasOwn(english, key)
      ? english[key]
      : source
    : bangla.get(key) || source;
}
export function currentLanguage(): Language {
  return typeof document === "undefined"
    ? "en"
    : normalizeLanguage(document.documentElement.lang);
}
export function formatMoney(value: number, language: Language): string {
  return `৳${value.toLocaleString(language === "bn" ? "bn-BD" : "en-BD")}`;
}
export function formatDate(value: string, language: Language): string {
  return new Date(value).toLocaleString(language === "bn" ? "bn-BD" : "en-GB", {
    timeZone: "Asia/Dhaka",
    dateStyle: "medium",
    timeStyle: "short",
  });
}
export function localizedName(
  value: { name_bn: string; name_en: string },
  language: Language,
): string {
  return language === "bn"
    ? value.name_bn || value.name_en
    : value.name_en || value.name_bn;
}
