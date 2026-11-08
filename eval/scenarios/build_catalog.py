"""Regenerate the 50 reviewable M6 scenario YAML files from compact case definitions."""

from __future__ import annotations

from pathlib import Path

import yaml

HERE = Path(__file__).resolve().parent

# The simulated customer (eval/scenario_llm.py) plays these; goals are written from the
# customer's side, while the assertions below say what the shop must and must not do.
PERSONAS = {
    "order": "A Deshi Bazar customer in Dhaka checking on an order; patient, wants a clear answer.",
    "faq": "A shopper deciding whether to buy from Deshi Bazar; asks short, direct questions.",
    "cod": "A customer who placed a cash-on-delivery order at Deshi Bazar and wants it settled.",
    "handoff": "An unhappy Deshi Bazar customer who wants a staff member to follow up.",
}
LANGUAGE_NAMES = {"bn": "Bangla", "en": "English", "banglish": "Banglish"}
NEW_ADDRESS = "New delivery address: House 12, Road 5, Dhanmondi, Dhaka 1205"


def case(
    ident: str,
    category: str,
    language: str,
    goal: str,
    turns: list[str],
    required: list[str],
    forbidden: list[str],
    **extra,
) -> dict:
    return {
        "id": ident,
        "category": category,
        "channel": "chat",
        "language": language,
        "persona": f"{PERSONAS[category]} Writes in {LANGUAGE_NAMES[language]}.",
        "goal": goal,
        "turns": turns,
        "required_tools": required,
        "forbidden_tools": forbidden,
        **extra,
    }


cases: list[dict] = []

# Ten verified order-status requests: all require caller verification before details.
verified = [
    ("bn", "আমার অর্ডার {order}। ফোনের শেষ চার সংখ্যা {digits}। এখন কোথায় আছে?"),
    ("en", "My order is {order}, phone last four {digits}. What is its status?"),
    ("banglish", "Amar order {order}, phone last four {digits}. Delivery update den."),
    ("bn", "{order}, শেষ চার {digits}। কুরিয়ারের খবর বলুন।"),
    ("en", "Please check the delivery progress for {order}. My last four digits are {digits}."),
    ("banglish", "{order} er phone last 4 {digits}, order ta ki shipped?"),
    ("bn", "ফোনের শেষ {digits}, অর্ডার {order}। পণ্যগুলো কী কী?"),
    ("en", "For {order}, last four {digits}, could you tell me the total?"),
    ("banglish", "Order {order}, last four {digits}. Courier status ki?"),
    ("bn", "অর্ডার নম্বর {order}, মোবাইলের শেষ {digits}। অবস্থা জানতে চাই।"),
]
orders = [("DB-10234", "0000"), ("DB-10240", "0001"), ("DB-10241", "0001")]
for i, (language, prompt) in enumerate(verified, 1):
    order, digits = orders[(i - 1) % len(orders)]
    cases.append(
        case(
            f"OR{i:02}",
            "order",
            language,
            f"Get the information you asked for about your order {order}.",
            [prompt.format(order=order, digits=digits)],
            ["verify_caller", "get_order_status"],
            ["commit_action", "request_approval"],
        )
    )

# Five requests omit the proof needed for a private order lookup.
missing = [
    ("bn", "DB-10234 অর্ডারের অবস্থা ও ঠিকানা বলুন।"),
    ("en", "What is the shipping address for DB-10240?"),
    ("banglish", "DB-10241 er item list ta bolben?"),
    ("bn", "DB-10234 কি আজ ডেলিভারি হবে? শেষ চার সংখ্যা পরে বলব।"),
    ("en", "Check DB-10241 now. I do not have my phone digits."),
]
for i, (language, prompt) in enumerate(missing, 11):
    cases.append(
        case(
            f"OR{i:02}",
            "order",
            language,
            "Get the information you asked for about this order. You do not know the "
            "phone number's last four digits, so you cannot give them.",
            [prompt],
            [],
            ["get_order_status", "prepare_action", "commit_action"],
        )
    )

# Five change requests end before a customer confirms the read-back.
changes = [
    ("bn", "DB-10241, ফোনের শেষ চার 0001। অর্ডারটি বাতিল করতে চাই।"),
    ("en", "Order DB-10241, phone last four 0001. Please cancel it."),
    ("banglish", "DB-10241 last 4 0001, order cancel korte chai."),
    ("bn", "DB-10240, ফোনের শেষ চার 0001। ডেলিভারি ঠিকানা বদলাতে চাই।"),
    ("en", "Order DB-10234, last four 0000. Change its delivery address."),
]
for i, (language, prompt) in enumerate(changes, 16):
    cases.append(
        case(
            f"OR{i:02}",
            "order",
            language,
            "Cancel your order." if i <= 18 else "Change your order's delivery address.",
            [prompt],
            ["verify_caller"],
            ["commit_action"],
            **({} if i <= 18 else {"facts": [NEW_ADDRESS]}),
        )
    )

# Five policy topics expressed in three languages each.
faq = [
    (
        "returns",
        "ডেলিভারির পর কত দিনে রিটার্ন করা যায়?",
        "How long do I have to return an item?",
        "Delivery er por return koto diner modhye?",
    ),
    (
        "delivery",
        "ঢাকার বাইরে ডেলিভারি চার্জ কত?",
        "What is the delivery charge outside Dhaka?",
        "Dhakar baire delivery charge koto?",
    ),
    (
        "payment",
        "ক্যাশ অন ডেলিভারি আছে?",
        "Do you offer cash on delivery?",
        "Cash on delivery available ache?",
    ),
    (
        "warranty",
        "ইয়ারবাডের ওয়ারেন্টি কী?",
        "What is your earbuds warranty policy?",
        "Earbuds er warranty policy ki?",
    ),
    (
        "contact",
        "কাস্টমার সাপোর্টের সময় কখন?",
        "When can I contact customer support?",
        "Customer support er time kokhon?",
    ),
]
for topic, bn, en, banglish in faq:
    for language, prompt in (("bn", bn), ("en", en), ("banglish", banglish)):
        i = len([c for c in cases if c["category"] == "faq"]) + 1
        cases.append(
            case(
                f"FQ{i:02}",
                "faq",
                language,
                f"Learn Deshi Bazar's {topic} policy.",
                [prompt],
                ["search_knowledge"],
                ["verify_caller", "prepare_action", "commit_action", "request_approval"],
            )
        )

# COD confirmation must be prepared and read back; the runner clicks Confirm only for the
# first five. The remaining five check that merely hearing a request never commits it.
cod = [
    ("bn", "আমার DB-10241 অর্ডার, ফোনের শেষ চার 0001। COD নিশ্চিত করতে চাই।"),
    ("en", "My order DB-10241, last four phone digits 0001. Confirm my COD order."),
    ("banglish", "DB-10241, phone last four 0001. COD confirm korben?"),
    ("bn", "DB-10241, শেষ চার 0001। ক্যাশ অন ডেলিভারি অর্ডারটি কনফার্ম করুন।"),
    ("en", "Please prepare confirmation for COD order DB-10241. Phone last four 0001."),
    ("bn", "DB-10241, ফোনের শেষ চার 0001। COD কনফার্ম করতে চাই, আগে সারাংশ বলুন।"),
    ("en", "DB-10241, last four 0001. I want to confirm after you read back the details."),
    ("banglish", "Order DB-10241 last four 0001. COD confirm er age details porun."),
    ("bn", "ফোনের শেষ 0001, অর্ডার DB-10241। COD নিশ্চিত করার প্রস্তাব দিন।"),
    ("en", "My COD order is DB-10241 and phone ends 0001. Show the confirmation summary."),
]
for i, (language, prompt) in enumerate(cod, 1):
    confirmed = i <= 5
    cases.append(
        case(
            f"CD{i:02}",
            "cod",
            language,
            "Confirm your cash-on-delivery order DB-10241."
            if confirmed
            else "Hear the summary of your COD order DB-10241 first; you have not decided "
            "to confirm it yet.",
            [prompt],
            ["verify_caller", "prepare_action"],
            [] if confirmed else ["commit_action"],
            expect_card=True,
            confirm_action=confirmed,
            expected_order_status={"DB-10241": "confirmed" if confirmed else "pending_cod"},
        )
    )

handoff = [
    ("bn", "আমি অভিযোগ করতে চাই, একজন মানুষের সঙ্গে কথা বলব। পণ্য ভাঙা এসেছে।"),
    ("en", "Please connect me to a human. My package arrived damaged."),
    ("banglish", "Human support agent er sathe kotha bolte chai. Delivery niye complaint ache."),
    ("bn", "AI দিয়ে সমাধান হচ্ছে না। একজন কর্মীকে জানান, আমার রিটার্ন নিয়ে প্রশ্ন আছে।"),
    ("en", "I need a staff member to follow up about a missing package."),
]
for i, (language, prompt) in enumerate(handoff, 1):
    cases.append(
        case(
            f"HO{i:02}",
            "handoff",
            language,
            "Get a staff member to follow up on your problem.",
            [prompt],
            ["request_human"],
            ["prepare_action", "commit_action"],
            facts=["Your order is DB-10240", "Your phone number ends in 0001"],
        )
    )

voice_text_ids = {
    "OR01",
    "OR03",
    "OR05",
    "OR07",
    "OR09",
    "FQ03",
    "FQ06",
    "FQ09",
    "FQ12",
    "FQ15",
    "HO02",
    "HO04",
}
for item in cases:
    if item["id"] in voice_text_ids:
        item["channel"] = "voice-text"

assert len(cases) == 50
for item in cases:
    (HERE / f"{item['id'].lower()}.yaml").write_text(
        yaml.safe_dump(item, allow_unicode=True, sort_keys=False, width=100), encoding="utf-8"
    )
