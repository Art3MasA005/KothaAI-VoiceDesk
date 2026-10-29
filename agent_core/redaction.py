"""PII redaction shared by the backend and the voice worker (PRD S8, CLAUDE.md rule 4).

Phone numbers, emails and OTP-like codes are masked in anything stored or logged. The logging
hook redacts every record from every logger (ours and third-party), including `extra` fields:
LiveKit logs tool arguments under `lk.pii.*` keys, which can hold phone digits or codes.
"""

from __future__ import annotations

import logging
import re

MASK = "•"

# \d matches Bangla digits too (str patterns are Unicode-aware), so "০১৭১২৩৪৫৬৭৮" is caught.
_PHONE = re.compile(r"(?<!\d)(?:\+?(?:88|৮৮))?([0০][1১]\d{9})(?!\d)")
_EMAIL = re.compile(r"\b([A-Za-z0-9._%+-])[A-Za-z0-9._%+-]*(@[A-Za-z0-9.-]+\.[A-Za-z]{2,})\b")
_OTP = re.compile(r"(?<!\d)\d{6}(?!\d)")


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


# --- logging --------------------------------------------------------------------------------

_STANDARD_ATTRS = set(vars(logging.LogRecord("x", 0, "x", 0, "x", None, None))) | {"message"}
# Extra fields whose whole value is dropped: they carry raw tool arguments or transcripts.
_DROP_EXTRA = ("pii", "arguments")


def redact_record(record: logging.LogRecord) -> None:
    if isinstance(record.msg, str):
        record.msg = redact_text(record.msg)
    if isinstance(record.args, tuple):
        record.args = tuple(redact_text(a) if isinstance(a, str) else a for a in record.args)
    elif isinstance(record.args, dict):
        record.args = {
            k: redact_text(v) if isinstance(v, str) else v for k, v in record.args.items()
        }
    for key, value in list(vars(record).items()):
        if key in _STANDARD_ATTRS:
            continue
        if any(part in key.lower() for part in _DROP_EXTRA):
            setattr(record, key, "[redacted]")
        elif isinstance(value, str):
            setattr(record, key, redact_text(value))


_installed = False


def install_log_redaction() -> None:
    """Redact every log record at creation, after `extra` fields are attached.

    Patching Logger.makeRecord covers loggers created before this call (third-party libraries
    create theirs at import time) and needs no knowledge of which handlers exist."""
    global _installed
    if _installed:
        return
    original = logging.Logger.makeRecord

    def make_record(self, *args, **kwargs):
        record = original(self, *args, **kwargs)
        redact_record(record)
        return record

    logging.Logger.makeRecord = make_record
    _installed = True
