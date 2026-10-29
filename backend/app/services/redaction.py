"""PII redaction for anything the backend logs, traces or stores (S8, CLAUDE.md rule 4).

The text rules are shared with the voice worker (agent_core.redaction); this module adds the
tool-argument rules used by the audit log.
"""

from __future__ import annotations

from typing import Any

from agent_core.redaction import MASK, mask_email, mask_phone, redact_text

__all__ = ["MASK", "SENSITIVE_ARGS", "mask_email", "mask_phone", "redact_args", "redact_text"]

# Argument names whose values are never stored, only their length.
SENSITIVE_ARGS = frozenset({"phone_last4", "code", "otp"})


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
