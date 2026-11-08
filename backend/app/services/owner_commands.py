"""Trusted Telegram owner channel. Customer agent tools never import these operations."""

import re
from uuid import UUID

import asyncpg
from pydantic import ValidationError

from backend.app.config import Settings
from backend.app.models.agent import ascii_digits
from backend.app.models.commerce import OfferRequest, OwnerUpdate
from backend.app.models.errors import ToolError
from backend.app.services import offers, order_decisions
from backend.app.services.events import enqueue
from backend.app.services.telephony_setup import local_check
from backend.app.services.tools import get_shop

HELP = (
    "দেশি বাজার — owner commands\n"
    "/products — পণ্যের ID ও নাম\n"
    "/offers — চালু অফার\n"
    "/discount all 10 — সব পণ্যে 10% ছাড়\n"
    "/discount 3,10 15 — পণ্য 3 ও 10-এ 15% ছাড়\n"
    "/free_delivery all — সব অর্ডারে ফ্রি ডেলিভারি\n"
    "/free_delivery 3 — পণ্য 3 থাকলে অর্ডারের ডেলিভারি ফ্রি\n"
    "/discount all 10 for 24h — 24 ঘণ্টার অফার\n"
    "/stop OFFER_ID — অফার বন্ধ করুন\n"
    "সব ছাড় বন্ধ / T-shirt er discount sorao — নাম বা সব লিখে অফার বন্ধ\n"
    "/confirm — pending COD অর্ডারের তালিকা, tap করে confirm/reject\n"
    "/confirm_10251 — অর্ডার confirm, customer-কে email\n"
    "/reject_10251 কারণ — অর্ডার বাতিল, customer-কে email (কারণ ঐচ্ছিক)\n"
    "(অর্ডারের Telegram message-এ reply করে শুধু ok বা reject লিখলেও হবে)\n"
    "/call DB-10251 — confirmation call (calling এখনো চালু হয়নি)\n"
    "/calling_status — calling setup-এর অবস্থা\n\n"
    "বাংলা/English/Banglish-এও পণ্যের নাম, % এবং all/সব লিখতে পারেন। "
    "সময় না দিলে অফার বন্ধ করা পর্যন্ত চলবে।"
)


class CommandInputError(Exception):
    pass


def _compact(value: str) -> str:
    return re.sub(r"[\s\-_/.,'’()%#]+", "", value.lower())


def _target(text: str, products: list[dict]) -> tuple[bool, list[int]]:
    if re.search(r"(?:^|\s)(?:all|sob|shob|সব|সকল|সবগুলো|সবগুলা)(?:\s|$)", text):
        return True, []
    explicit = re.search(r"(?:product(?:s)?|id|পণ্য)\s*#?\s*(\d+(?:\s*,\s*\d+)*)", text)
    if explicit:
        return False, [int(v.strip()) for v in explicit[1].split(",")]
    words = re.match(r"^/(?:discount|free_delivery)\s+(\d+(?:,\d+)*)\b", text)
    if words:
        return False, [int(v) for v in words[1].split(",")]
    compact = _compact(text)
    matches = []
    for p in products:
        names = [p["name_en"], p["name_bn"]]
        tokens = [w for name in names for w in re.split(r"[\s-]+", name)]
        tokens += [w for name in names for w in name.split()]
        score = max(
            (
                len(_compact(w))
                for w in [*names, *tokens]
                if len(_compact(w)) >= 4 and _compact(w) in compact
            ),
            default=0,
        )
        if score:
            matches.append((p["id"], score))
    best = max((score for _, score in matches), default=0)
    candidates = [pid for pid, score in matches if score == best]
    if len(candidates) != 1:
        raise CommandInputError("কোন পণ্য বোঝাচ্ছেন স্পষ্ট নয়। /products থেকে ID নিয়ে লিখুন।")
    return False, candidates


def parse_offer(text: str, products: list[dict]) -> OfferRequest:
    text = ascii_digits(text).lower().strip()
    if re.search(r"(?:^|\s)(?:not|dont|don't|na|না|বন্ধ|bondho)(?:\s|$)", text):
        raise CommandInputError("এই message থেকে অফার বদলাইনি। বন্ধ করতে /stop OFFER_ID দিন।")
    hours = re.search(r"(?:for\s+)?(\d+)\s*(?:hours?|h|ঘণ্টা)(?:\s|$)", text)
    duration = int(hours[1]) if hours else None
    if hours:
        text = text[: hours.start()] + text[hours.end() :]
    if text.startswith("/discount") and not re.fullmatch(
        r"/discount\s+(?:all|sob|shob|সব|\d+(?:\s*,\s*\d+)*)\s+\d{1,3}%?\s*", text
    ):
        raise CommandInputError("লিখুন: /discount all 10 অথবা /discount 3,10 15")
    rates = re.findall(r"-?\d+(?:[.,]\d+)?\s*%", text)
    if len(rates) > 1 or any(not re.fullmatch(r"\d+\s*%", rate) for rate in rates):
        raise CommandInputError("একটি পূর্ণসংখ্যা percentage দিন, যেমন 10%।")
    free = bool(
        re.search(r"free[_\s-]*delivery|delivery\s*(?:free|ফ্রি)|ফ্রি\s*ডেলিভারি|ডেলিভারি\s*ফ্রি", text)
    )
    percent = re.search(r"(?<!\d)(\d{1,3})\s*%", text)
    if percent is None and text.startswith("/discount"):
        percent = re.search(r"(\d{1,3})\s*$", text)
    if free and percent:
        raise CommandInputError("Discount ও free delivery আলাদা দুটি message-এ দিন।")
    if not free and percent is None:
        raise CommandInputError("Command বুঝতে পারিনি। উদাহরণ: /discount all 10 বা /free_delivery all")
    all_products, ids = _target(text, products)
    try:
        return OfferRequest(
            type="free_delivery" if free else "discount",
            percent=int(percent[1]) if percent else None,
            all_products=all_products,
            product_ids=ids,
            duration_hours=duration,
        )
    except ValidationError as exc:
        raise CommandInputError("ছাড় 1–100% হতে হবে। পণ্যের ID ও সময় ঠিক করে দিন।") from exc


async def _run(conn: asyncpg.Connection, update: OwnerUpdate, settings: Settings) -> dict:
    text = expand_tap(ascii_digits(update.text).strip())
    lower = text.lower()
    actor = f"telegram:{update.sender_id}"
    if re.fullmatch(r"/(?:confirm|reject)(?:@\w+)?", lower) and not update.reply_order_id:
        return await _pending_orders(conn)
    if lower == "/calling_status":
        check = local_check(settings)
        missing = ", ".join(check.missing) or "account/trunk এখনও remote check করা হয়নি"
        return {
            "ok": True,
            "text": f"Calling setup: {check.status}\n{missing}\n"
            "Twilio setup script দিয়ে account ও SIP trunk যাচাই করুন। "
            "Customer-এর outbound call worker এখনো চালু হয়নি।",
        }
    if lower in ("/start", "/help", "help", "সাহায্য"):
        return {"ok": True, "text": HELP}
    if lower in ("/products", "products", "product list", "পণ্যের তালিকা"):
        rows = await conn.fetch("select id,name_en,price_bdt from products order by id")
        return {
            "ok": True,
            "text": "Product IDs (base prices):\n"
            + "\n".join(f"{r['id']}. {r['name_en']} — BDT {r['price_bdt']}" for r in rows),
        }
    if lower in ("/offers", "offers", "অফার", "চালু অফার"):
        rules = await offers.active_offers(conn)
        lines = [
            f"{r.id}\n{r.percent or ''}{'%' if r.type == 'discount' else 'free delivery'} · "
            f"{'all products' if r.all_products else r.product_ids} · "
            f"ends: {r.ends_at.isoformat() if r.ends_at else 'until stopped'}"
            for r in rules
        ]
        return {"ok": True, "text": "Active offers:\n" + ("\n\n".join(lines) or "কোনো অফার চালু নেই।")}
    stop = re.fullmatch(r"/(?:stop|offer_off)\s+([0-9a-f]{8}-?[0-9a-f-]{20,32})", lower)
    if stop:
        try:
            offer_id = UUID(stop[1])
        except ValueError as exc:
            raise CommandInputError("/offers থেকে সঠিক OFFER_ID দিয়ে /stop লিখুন।") from exc
        await offers.stop_offer(conn, offer_id, actor)
        return {"ok": True, "text": f"অফার {offer_id} বন্ধ হয়েছে।"}
    products = [dict(r) for r in await conn.fetch("select id,name_en,name_bn from products")]
    if _is_stop_request(lower):
        return await _stop_matching(conn, lower, products, actor)
    decision = parse_decision(text, update.reply_order_id)
    if decision is not None and decision[0] != "call":
        kind, oid, reason = decision
        try:
            reply, changed = await order_decisions.decide(conn, oid, kind, actor, reason)
        except order_decisions.DecisionError as exc:
            raise CommandInputError(str(exc)) from exc
        return {"ok": True, "order_id": oid, "changed": changed, "text": reply}
    if decision is not None:
        oid = decision[1]
        order = await get_shop(conn).get_order(oid)
        if order is None:
            raise CommandInputError("অর্ডারটি পাওয়া যায়নি।")
        if order.status != "pending_cod" or order.payment_method != "cod":
            raise CommandInputError("শুধু pending COD অর্ডারের জন্য confirmation call চাওয়া যায়।")
        # Provider setup is a separate gate from the outbound worker and customer consent.
        # Never report a fictitious call or confirm merely because its owner requested one.
        return {
            "ok": False,
            "code": "CALLING_NOT_CONFIGURED",
            "text": f"{oid}: ফোনকল করা হয়নি। Twilio/LiveKit setup ও outbound calling worker "
            "আগে চালু করতে হবে। অর্ডার pending-ই আছে।",
        }
    req = parse_offer(text, sorted(products, key=lambda p: p["id"]))
    rule = await offers.create_offer(conn, req, actor)
    target = "সব পণ্যে" if rule.all_products else f"পণ্য {', '.join(map(str, rule.product_ids))}-এ"
    kind = f"{rule.percent}% ছাড়" if rule.type == "discount" else "ফ্রি ডেলিভারি"
    return {
        "ok": True,
        "offer_id": str(rule.id),
        "text": f"{target} {kind} চালু হয়েছে।\nID: {rule.id}\n"
        f"মেয়াদ: {rule.ends_at.isoformat() if rule.ends_at else 'বন্ধ করা পর্যন্ত'}। "
        "নতুন checkout-এ প্রযোজ্য; আগের অর্ডার বদলায়নি।",
    }


CONFIRM_WORDS = {"/confirm", "confirm", "approve", "accept", "ok", "okay", "কনফার্ম", "নিশ্চিত"}
REJECT_WORDS = {"/reject", "reject", "decline", "cancel", "batil", "বাতিল", "রিজেক্ট"}
CALL_WORDS = {"/call", "call", "ফোন"}
NEGATIONS = {"na", "না", "not", "dont", "don't", "no"}
STOP_WORDS = {
    "stop", "off", "bondho", "bondo", "বন্ধ", "sorao", "soriye", "সরাও", "সরিয়ে", "remove",
    "uthao", "uthiye", "তুলে", "cancel", "batil", "বাতিল",
}  # fmt: skip
OFFER_WORDS = re.compile(r"discount|offer|sale|ছাড়|অফার|ডিসকাউন্ট|free[_\s-]*delivery|ফ্রি")
ORDER_ID = re.compile(r"DB-\d{5}")
# Telegram sends a tapped command only up to the first space, so alerts offer
# "/confirm_10252" (optionally "@BotName" in groups) and it is expanded here.
TAP = re.compile(r"/(confirm|reject|call)_(?:db-?)?(\d{5})(?:@\w+)?(?=\s|$)", re.IGNORECASE)
ALL_WORDS = re.compile(r"(?:^|\s)(?:all|sob|shob|সব|সকল)(?:\s|$)")


def expand_tap(text: str) -> str:
    """'/confirm_10252 x' -> '/confirm DB-10252 x'; anything else is returned unchanged."""
    m = TAP.match(text)
    return f"/{m[1].lower()} DB-{m[2]}{text[m.end() :]}" if m else text


async def _pending_orders(conn: asyncpg.Connection) -> dict:
    """A bare /confirm or /reject lists what can be decided, with one-tap commands."""
    rows = await conn.fetch(
        "select id, total_bdt, count(*) over () as total from orders "
        "where status = 'pending_cod' and payment_method = 'cod' "
        "order by created_at desc, id desc limit 5"
    )
    if not rows:
        return {"ok": True, "text": "কোনো pending COD অর্ডার নেই।"}
    lines = [
        f"{r['id']} · BDT {r['total_bdt']}\n/confirm_{r['id'][3:]}   /reject_{r['id'][3:]}"
        for r in rows
    ]
    head = f"Pending COD অর্ডার: মোট {rows[0]['total']}টি, নতুন {len(rows)}টি দেখানো হলো\n\n"
    return {"ok": True, "text": head + "\n\n".join(lines)}


def _words(lower: str) -> set[str]:
    return set(re.findall(r"[/\w\u0980-\u09ff'-]+", lower))


def parse_decision(text: str, reply_order_id: str | None) -> tuple[str, str, str | None] | None:
    """('confirmed'|'rejected'|'call', order id, reason) or None when this is not about an
    order. The order id must be in the text or come from replying to the order's alert."""
    first = ORDER_ID.search(text.upper())
    # The words up to the order id are the command; what follows is a free-text reason.
    lower = (text[: first.end()] if first else text).lower()
    words = _words(lower)
    has_reason = bool(first)
    if not words & (CONFIRM_WORDS | REJECT_WORDS | CALL_WORDS):
        lower, has_reason = text.lower(), False  # "DB-10241 confirm koro": id first
        words = _words(lower)
    ids = set(ORDER_ID.findall(text.upper()))
    if reply_order_id:
        ids.add(reply_order_id)
    confirm, reject, call = words & CONFIRM_WORDS, words & REJECT_WORDS, words & CALL_WORDS
    if not (confirm or reject or call):
        return None
    if not ids and not lower.startswith(("/confirm", "/reject", "/call")):
        return None  # e.g. an offer message that happens to contain "ok"
    if len(ids) != 1:
        raise CommandInputError(
            "একটি অর্ডার দিন, যেমন /confirm_10251 বা /reject_10251। তালিকা: /confirm"
        )
    if sum(map(bool, (confirm, reject, call))) > 1 or words & NEGATIONS:
        raise CommandInputError("স্পষ্ট করে লিখুন: /confirm_10251 বা /reject_10251 কারণ")
    oid = ids.pop()
    if call:
        return "call", oid, None
    if confirm:
        return "confirmed", oid, None
    after = re.split(r"DB-\d{5}", text, maxsplit=1, flags=re.IGNORECASE)
    reason = after[1].strip(" :-—") if has_reason and len(after) == 2 else ""
    return "rejected", oid, reason or None


def _is_stop_request(lower: str) -> bool:
    if ORDER_ID.search(lower.upper()):
        return False
    if lower.startswith("/stop"):
        return True
    return bool(_words(lower) & STOP_WORDS and OFFER_WORDS.search(lower))


def _mentions_product(lower: str, products: list[dict]) -> bool:
    compact = _compact(lower)
    for p in products:
        for name in (p["name_en"], p["name_bn"]):
            for w in [name, *re.split(r"[\s-]+", name)]:
                if len(_compact(w)) >= 4 and _compact(w) in compact:
                    return True
    return bool(re.search(r"(?:product(?:s)?|id|পণ্য)\s*#?\s*\d", lower))


async def _stop_matching(
    conn: asyncpg.Connection, lower: str, products: list[dict], actor: str
) -> dict:
    """Stop live offers by what the owner names (all, a product, discount or free delivery)
    instead of a UUID. Naming nothing specific stops all offers of the mentioned kind."""
    free = bool(re.search(r"free[_\s-]*delivery|ফ্রি", lower))
    discount = bool(re.search(r"discount|ছাড়|ডিসকাউন্ট", lower))
    if free and not discount:
        kinds = {"free_delivery"}
    elif discount and not free:
        kinds = {"discount"}
    else:
        kinds = {"discount", "free_delivery"}
    ids: list[int] = []
    numbered = re.fullmatch(r"/stop\s+(\d+(?:\s*,\s*\d+)*)\s*", lower)
    if numbered:
        ids = [int(v) for v in re.findall(r"\d+", numbered[1])]
    elif _mentions_product(lower, products) and not ALL_WORDS.search(lower):
        _all, ids = _target(lower, products)
    elif not ALL_WORDS.search(lower) and not OFFER_WORDS.search(lower):
        raise CommandInputError("কোন অফার বন্ধ করবেন? লিখুন: /stop all, সব ছাড় বন্ধ, বা পণ্যের নাম।")
    live = [r for r in await offers.active_offers(conn) if r.type in kinds]
    wide = [r for r in live if r.all_products]
    chosen = [r for r in live if not ids or (not r.all_products and set(r.product_ids) & set(ids))]
    if not chosen:
        hint = " সব পণ্যের অফার চালু আছে; বন্ধ করতে 'সব ছাড় বন্ধ' লিখুন।" if ids and wide else ""
        raise CommandInputError("মিলে যাওয়া কোনো চালু অফার নেই।" + hint)
    for rule in chosen:
        await offers.stop_offer(conn, rule.id, actor)
    lines = [f"- {r.percent}% ছাড়" if r.type == "discount" else "- ফ্রি ডেলিভারি" for r in chosen]
    note = "\nসব পণ্যের একটি অফার এখনো চালু আছে।" if ids and wide else ""
    return {
        "ok": True,
        "stopped": [str(r.id) for r in chosen],
        "text": f"{len(chosen)}টি অফার বন্ধ হয়েছে:\n" + "\n".join(lines) + note,
    }


async def handle_update(conn: asyncpg.Connection, settings: Settings, update: OwnerUpdate) -> dict:
    if not settings.telegram_owner_user_id or not settings.telegram_owner_chat_id:
        raise ToolError("OWNER_NOT_CONFIGURED")
    if (
        update.sender_id != settings.telegram_owner_user_id
        or update.chat_id != settings.telegram_owner_chat_id
        or update.forwarded
    ):
        raise ToolError("OWNER_UNAUTHORIZED")
    async with conn.transaction():
        await conn.execute(
            "select pg_advisory_xact_lock(hashtextextended($1,0))",
            f"owner-update:{update.update_id}",
        )
        earlier = await conn.fetchval(
            "select result from owner_commands where update_id=$1", update.update_id
        )
        if earlier is not None:
            return {**earlier, "replayed": True}
        try:
            async with conn.transaction():
                result = await _run(conn, update, settings)
        except CommandInputError as exc:
            result = {"ok": False, "code": "INVALID_INPUT", "text": str(exc)}
        except ToolError as exc:
            result = {"ok": False, "code": exc.code, "text": exc.body().say_bn}
        result["text"] = result["text"][:3900]
        await conn.execute(
            "insert into owner_commands (update_id,sender_id,chat_id,result) values ($1,$2,$3,$4)",
            update.update_id,
            update.sender_id,
            update.chat_id,
            result,
        )
        await enqueue(conn, "owner.reply", f"telegram:{update.update_id}", {"text": result["text"]})
        return {**result, "replayed": False}
