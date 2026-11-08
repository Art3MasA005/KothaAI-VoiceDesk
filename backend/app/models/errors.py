"""Errors the agent can say out loud: a machine code plus one short Bangla and English sentence."""

from __future__ import annotations

from dataclasses import dataclass

from pydantic import BaseModel


@dataclass(frozen=True)
class ErrorSpec:
    http_status: int
    say_bn: str
    say_en: str


ERRORS: dict[str, ErrorSpec] = {
    "OWNER_NOT_CONFIGURED": ErrorSpec(
        503, "Telegram owner account আগে কনফিগার করুন।", "Configure the Telegram owner account first."
    ),
    "OWNER_UNAUTHORIZED": ErrorSpec(
        403,
        "এই Telegram account থেকে admin command নেওয়া হয় না।",
        "This Telegram account is not authorized for owner commands.",
    ),
    "OFFER_NOT_FOUND": ErrorSpec(404, "অফারটি পাওয়া যায়নি।", "This offer was not found."),
    "OFFER_INACTIVE": ErrorSpec(409, "অফারটি আগেই বন্ধ হয়েছে।", "This offer is already inactive."),
    "PRICE_CHANGED": ErrorSpec(
        409,
        "দাম বা অফার বদলেছে। হিসাব আবার দেখে অর্ডার করুন।",
        "Prices or offers changed. Review the updated total and try again.",
    ),
    "ACTION_STALE": ErrorSpec(
        409,
        "অর্ডারটা বদলেছে। নতুন তথ্য দিয়ে পরিবর্তনটা আবার মিলিয়ে নিতে হবে।",
        "The order changed. Please prepare and confirm the change again.",
    ),
    "LAST_ITEM": ErrorSpec(
        409,
        "শেষ পণ্যটি সরাতে পুরো অর্ডার ক্যান্সেল করতে হবে।",
        "To remove the last item, please cancel the order instead.",
    ),
    "INVALID_INPUT": ErrorSpec(
        422,
        "দুঃখিত, তথ্যটা ঠিক বুঝতে পারিনি। আরেকবার বলবেন?",
        "Sorry, I didn't catch that. Could you say it again?",
    ),
    "UNAUTHORIZED": ErrorSpec(
        401,
        "দুঃখিত, এই কথোপকথনটা আর চালু নেই।",
        "Sorry, this conversation is no longer active.",
    ),
    "NOT_VERIFIED": ErrorSpec(
        403,
        "আগে আপনার অর্ডার নম্বর আর ফোন নম্বরের শেষ চার সংখ্যা মিলিয়ে নিতে হবে।",
        "First I need your order number and the last four digits of your phone number.",
    ),
    "ALREADY_VERIFIED": ErrorSpec(
        409,
        "এই কথোপকথনে শুধু একটা অর্ডার নিয়েই সাহায্য করতে পারি। অন্য অর্ডারের জন্য নতুন করে যোগাযোগ করুন।",
        "I can help with one order per conversation. Please start a new one for another order.",
    ),
    "VERIFY_ATTEMPTS_EXCEEDED": ErrorSpec(
        429,
        "অনেকবার মেলানো যায়নি, তাই এখন আর চেষ্টা করা যাবে না। পরে আবার যোগাযোগ করুন।",
        "That didn't match too many times, so I can't try again now. Please contact us later.",
    ),
    "ORDER_LOCKED": ErrorSpec(
        423,
        "নিরাপত্তার জন্য অর্ডারটা কিছুক্ষণ লক করা আছে। ১৫ মিনিট পরে আবার চেষ্টা করুন।",
        "For security this order is locked for a while. Please try again in 15 minutes.",
    ),
    "OTP_REQUIRED": ErrorSpec(
        403,
        "ঠিকানা বদলাতে আপনার ইমেইলে পাঠানো একটা কোড লাগবে।",
        "Changing the address needs a code sent to your email.",
    ),
    "APPROVAL_REQUIRED": ErrorSpec(
        403,
        "রিফান্ড বা ডিসকাউন্ট আমি নিজে দিতে পারি না; একজন কর্মী সিদ্ধান্ত নেবেন।",
        "I can't give refunds or discounts myself; a staff member will decide.",
    ),
    "ORDER_NOT_PENDING_COD": ErrorSpec(
        409,
        "এই অর্ডারটা কনফার্মেশনের অপেক্ষায় নেই।",
        "This order isn't waiting for confirmation.",
    ),
    "ORDER_ALREADY_SHIPPED": ErrorSpec(
        409,
        "অর্ডারটা ইতিমধ্যে শিপ হয়ে গেছে, তাই এখন আর বদলানো যাবে না।",
        "The order has already shipped, so it can't be changed now.",
    ),
    "ORDER_ALREADY_CANCELLED": ErrorSpec(
        409,
        "অর্ডারটা আগেই ক্যান্সেল করা হয়েছে।",
        "This order was already cancelled.",
    ),
    "ACTION_NOT_FOUND": ErrorSpec(
        404,
        "এমন কোনো অপেক্ষমাণ পরিবর্তন পাইনি। পরিবর্তনটা আরেকবার মিলিয়ে নিই?",
        "I couldn't find that pending change. Shall we go over it again?",
    ),
    "OTP_UNAVAILABLE": ErrorSpec(
        503,
        "দুঃখিত, এই মুহূর্তে কোড পাঠানো যাচ্ছে না। একজন কর্মীর সাথে যুক্ত করে দেব?",
        "Sorry, I can't send a code right now. Shall I connect you with a staff member?",
    ),
    "OTP_NOT_REQUESTED": ErrorSpec(
        409,
        "আগে আপনার ইমেইলে একটা কোড পাঠাতে হবে।",
        "First I need to send a code to your email.",
    ),
    "OTP_EXPIRED": ErrorSpec(
        410,
        "কোডটার মেয়াদ শেষ হয়ে গেছে। নতুন একটা কোড পাঠাব?",
        "That code has expired. Shall I send a new one?",
    ),
    "OTP_ATTEMPTS_EXCEEDED": ErrorSpec(
        429,
        "অনেকবার ভুল কোড দেওয়া হয়েছে। নতুন একটা কোড পাঠাতে হবে।",
        "Too many wrong codes. A new code is needed.",
    ),
    "OTP_REQUEST_LIMIT": ErrorSpec(
        429,
        "এই কথোপকথনে আর কোড পাঠানো যাবে না। একজন কর্মীর সাথে যুক্ত করে দেব?",
        "No more codes can be sent in this conversation. Shall I connect you with a staff member?",
    ),
    "KB_UNAVAILABLE": ErrorSpec(
        503,
        "দুঃখিত, এই মুহূর্তে তথ্যটা দেখতে পারছি না। একজন কর্মীর সাথে যুক্ত করে দেব?",
        "Sorry, I can't look that up right now. Shall I connect you with a staff member?",
    ),
    "INTERNAL_ERROR": ErrorSpec(
        500,
        "দুঃখিত, একটা সমস্যা হয়েছে। একটু পরে আবার চেষ্টা করবেন, নাকি একজন কর্মীর সাথে যুক্ত করে দেব?",
        "Sorry, something went wrong. Try again in a moment, or shall I connect you with staff?",
    ),
    "SESSION_LIMIT": ErrorSpec(
        429,
        "এই কথোপকথনের সীমা শেষ হয়েছে। আরও সাহায্য লাগলে নতুন করে যোগাযোগ করুন।",
        "This conversation has reached its limit. Please start a new one if you need more help.",
    ),
    "RATE_LIMITED": ErrorSpec(
        429,
        "একসাথে অনেক অনুরোধ এসেছে। একটু পরে আবার চেষ্টা করুন।",
        "Too many requests at once. Please try again in a moment.",
    ),
    "ACTION_EXPIRED": ErrorSpec(
        410,
        "পরিবর্তনটার সময় পেরিয়ে গেছে। আরেকবার মিলিয়ে নিই?",
        "That change timed out. Shall we go over it again?",
    ),
    "READBACK_REQUIRED": ErrorSpec(
        409,
        "আগে পরিবর্তনটা আপনাকে পড়ে শোনাই, তারপর আপনার সম্মতি নেব।",
        "Let me read the change back to you first, then I need your yes.",
    ),
    # Admin panel (staff, not customers): the sentences are shown on screen, never spoken.
    "STAFF_UNAUTHORIZED": ErrorSpec(
        401,
        "আবার লগইন করুন।",
        "Please sign in again.",
    ),
    "STAFF_FORBIDDEN": ErrorSpec(
        403,
        "এই কাজটা শুধু অ্যাডমিন করতে পারেন।",
        "Only an admin can do this.",
    ),
    # Storefront (shown on the page, never spoken).
    "SIGN_IN_REQUIRED": ErrorSpec(
        401,
        "অর্ডার করতে আগে লগইন করুন।",
        "Please sign in to continue.",
    ),
    "PROFILE_REQUIRED": ErrorSpec(
        409,
        "অর্ডার করার আগে আপনার নাম, ফোন আর শহর দিন।",
        "Please add your name, phone and city before ordering.",
    ),
    "PHONE_IN_USE": ErrorSpec(
        409,
        "এই ফোন নম্বরটা অন্য একটা অ্যাকাউন্টে আছে।",
        "This phone number belongs to another account.",
    ),
    "OUT_OF_STOCK": ErrorSpec(
        409,
        "দুঃখিত, একটা পণ্য যথেষ্ট পরিমাণে স্টকে নেই।",
        "Sorry, one of the products is not in stock in that quantity.",
    ),
    "APPROVAL_NOT_FOUND": ErrorSpec(
        404,
        "এই অনুরোধটা পাওয়া যায়নি।",
        "This request was not found.",
    ),
    "APPROVAL_ALREADY_DECIDED": ErrorSpec(
        409,
        "এই অনুরোধে আগেই সিদ্ধান্ত নেওয়া হয়েছে।",
        "This request has already been decided.",
    ),
}


class ToolError(Exception):
    """Raised by services; becomes an ErrorBody response and an audit row."""

    def __init__(self, code: str) -> None:
        if code not in ERRORS:
            raise ValueError(f"unknown error code {code}")
        super().__init__(code)
        self.code = code

    @property
    def http_status(self) -> int:
        return ERRORS[self.code].http_status

    def body(self) -> ErrorBody:
        spec = ERRORS[self.code]
        return ErrorBody(code=self.code, say_bn=spec.say_bn, say_en=spec.say_en)


class ErrorBody(BaseModel):
    code: str
    say_bn: str
    say_en: str
