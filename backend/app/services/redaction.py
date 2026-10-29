"""PII redaction for anything logged, traced or stored (S8, CLAUDE.md rule 4).

M1 covers phone numbers, emails, OTP-like codes and the sensitive tool arguments. M3 extends
this for transcripts, Langfuse and Sentry.
"""

from __future__ import annotations

import re
from typing import Any

MASK = "•"

# \d matches Bangla digits too (str patterns are Unicode-aware), so "০১৭১২৩৪৫৬৭৮" is caught.
_PHONE = re.compile(r"(?<!\d)(?:\+?(?:88|৮৮))?([0০][1১]\d{9})(?!\d)")
_EMAIL = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_OTP = re.compile(r"(?<!\d)\d{6}(?!\d)")

# Argument names whose values are never stored, only their length.
SENSITIVE_ARGS = frozenset({"phone_last4", "code", "otp"})


def mask_phone(phone: str) -> str:
    """01712345645 -> 01•••••••45"""
    return phone[:2] + MASK * (len(phone) - 4) + phone[-2:]


def mask_email(email: str) -> str:
    """rahim@example.com -> r•••@example.com"""
    local, _, domain = email.partition("@")
    return f"{local[:1]}{MASK * 3}@{domain}" if domain else MASK * 3


def redact_text(text: str) -> str:
    text = _PHONE.sub(lambda m: mask_phone(m.group(1)), text)
    text = _EMAIL.sub(lambda m: f"{m.group(1)}{MASK * 3}{m.group(2)}", text)
    return _OTP.sub(MASK * 6, text)


def redact_args(args: Any) -> dict[str, Any]:
    if not isinstance(args, dict):
        return {} if args is None else {"_raw_type": type(args).__name__}
    return {key: _redact_value(key, value) for key, value in args.items()}


def _redact_value(key: str, value: Any) -> Any:
    if key in SENSITIVE_ARGS:
        return MASK * len(str(value))
    if isinstance(value, str):
        return redact_text(value)
    if isinstance(value, dict):
        return redact_args(value)
    if isinstance(value, list):
        return [_redact_value(key, v) for v in value]
    return value
