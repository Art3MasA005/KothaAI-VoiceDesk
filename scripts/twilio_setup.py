"""Private local Twilio configuration and call-free account/trunk checks.

Run: .venv/Scripts/python.exe scripts/twilio_setup.py --help
Only link-livekit can create a resource. It never buys a number or places a phone call.
"""

import argparse
import asyncio
import getpass
import json
import logging
import re
import sys
from pathlib import Path

from dotenv import set_key

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

from livekit import api  # noqa: E402

from backend.app.config import Settings  # noqa: E402
from backend.app.services.telephony_setup import (  # noqa: E402
    LIVEKIT_FIELDS,
    SetupError,
    inspect_twilio,
    link_livekit,
    missing_fields,
)


def save_values(values: dict[str, str]) -> None:
    if any(any(c in value for c in ("\n", "\r", "\x00")) for value in values.values()):
        raise SetupError("INVALID_CONFIGURATION_VALUE")
    for key, value in values.items():
        set_key(ROOT / ".env", key, value)


def configure_account() -> None:
    sid = input("Twilio Account SID (AC...): ").strip()
    token = getpass.getpass("Twilio Auth Token (hidden): ").strip()
    if not re.fullmatch(r"AC[0-9a-fA-F]{32}", sid) or not token:
        raise SetupError("INVALID_ACCOUNT_CONFIGURATION")
    save_values(
        {"CALLING_PROVIDER": "twilio", "TWILIO_ACCOUNT_SID": sid, "TWILIO_AUTH_TOKEN": token}
    )
    print("Saved account credentials to the private root .env. Values were not printed.")


def configure_trunk() -> None:
    tk = input("Twilio Trunk SID (TK...): ").strip()
    phone = input("Twilio-authorized From number (+country...): ").strip()
    username = input("SIP Credential List username: ").strip()
    password = getpass.getpass("SIP password (hidden, different from Auth Token): ").strip()
    if (
        not re.fullmatch(r"TK[0-9a-fA-F]{32}", tk)
        or not re.fullmatch(r"\+[1-9][0-9]{6,14}", phone)
        or not username
        or not password
    ):
        raise SetupError("INVALID_TRUNK_CONFIGURATION")
    save_values(
        {
            "TWILIO_TRUNK_SID": tk,
            "TWILIO_FROM_NUMBER": phone,
            "TWILIO_SIP_USERNAME": username,
            "TWILIO_SIP_PASSWORD": password,
        }
    )
    print("Saved trunk settings privately. Next run check; no call has been placed.")


async def check_setup(*, create: bool = False) -> dict:
    import httpx

    settings = Settings(_env_file=ROOT / ".env")
    async with httpx.AsyncClient() as client:
        checked = await inspect_twilio(client, settings)
    if checked.status != "TWILIO_SETUP_CHECKED":
        return checked.public()
    missing = missing_fields(settings, LIVEKIT_FIELDS)
    if missing:
        checked.status = "MISSING_CONFIGURATION"
        checked.missing = missing
        return checked.public()
    lk = api.LiveKitAPI(settings.livekit_url, settings.livekit_api_key, settings.livekit_api_secret)
    try:
        checked = await link_livekit(lk.sip, settings, checked, create=create)
    finally:
        await lk.aclose()
    if create and checked.livekit_linked:
        save_values({"LIVEKIT_OUTBOUND_TRUNK_ID": checked.livekit_trunk_id})
    return checked.public()


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=("configure-account", "configure-trunk", "check", "link-livekit"),
        help="check is read-only; link-livekit reuses or creates one outbound trunk without a call",
    )
    args = parser.parse_args()
    # Third-party HTTP/SDK logs can contain full URLs or phone attributes. Only our sanitized
    # result is printed, including on failures. Do not enable debug logging for this command.
    logging.disable(logging.CRITICAL)
    try:
        if args.command == "configure-account":
            configure_account()
        elif args.command == "configure-trunk":
            configure_trunk()
        else:
            result = asyncio.run(check_setup(create=args.command == "link-livekit"))
            print(json.dumps(result, ensure_ascii=False, indent=2))
            return 0 if result["status"] == "SETUP_LINKED" else 2
    except SetupError as exc:
        print(json.dumps({"status": str(exc), "customer_calls_enabled": False}))
        return 2
    except (EOFError, KeyboardInterrupt):
        print("Configuration cancelled.")
        return 2
    except Exception:
        print(json.dumps({"status": "SETUP_CHECK_FAILED", "customer_calls_enabled": False}))
        return 2
    return 0


if __name__ == "__main__":
    raise SystemExit(main())
