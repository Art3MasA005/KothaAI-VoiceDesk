"""One authorized trial keypad call; no order access, purchases, upgrades or retries.

prepare -> serve (separate process) -> configure-url -> verify-public -> call -> status/refresh
Only the explicit `call` command dials. Keep this process separate from the shop backend.
"""

import argparse
import asyncio
import json
import logging
import sys
from pathlib import Path

ROOT = Path(__file__).resolve().parents[1]
sys.path.insert(0, str(ROOT))

import httpx  # noqa: E402

from backend.app.config import Settings  # noqa: E402
from backend.app.services.telephony_setup import SetupError, _base, _get  # noqa: E402
from backend.app.trial_probe import (  # noqa: E402
    AUDIO_NAMES,
    ProbeStore,
    create_probe_app,
    endpoint,
    place_one_trial_call,
)

FOLDER = ROOT / ".local" / "twilio-keypad-demo"


async def prepare(store: ProbeStore) -> dict:
    import edge_tts

    from agent.config import AgentSettings
    from agent_core.prompts.keypad_demo import KEYPAD_DEMO_AUDIO

    audio = store.folder / "audio"
    audio.mkdir(parents=True, exist_ok=True)
    voice = AgentSettings(_env_file=ROOT / ".env").edge_tts_voice
    for name, text in KEYPAD_DEMO_AUDIO.items():
        target = audio / f"{name}.mp3"
        if target.is_file() and target.stat().st_size > 0:
            continue
        temporary = target.with_suffix(".part")
        await edge_tts.Communicate(text, voice).save(str(temporary))
        if temporary.stat().st_size == 0:
            raise SetupError("EMPTY_AUDIO")
        temporary.replace(target)
    store.initialize()
    return {"audio_prepared": len(AUDIO_NAMES), "order_writes": False, **store.public()}


async def verify_public(client: httpx.AsyncClient, store: ProbeStore) -> dict:
    row = store.read()
    if not row["public_url"]:
        raise SetupError("PUBLIC_URL_REQUIRED")
    health = await client.get(row["public_url"] + "/health", timeout=15)
    if health.status_code != 200 or health.json().get("mode") != "isolated-keypad-demo":
        raise SetupError("PUBLIC_HEALTH_FAILED")
    for name in AUDIO_NAMES:
        response = await client.get(endpoint(row, f"audio/{name}.mp3"), timeout=15)
        if (
            response.status_code != 200
            or len(response.content) < 1000
            or "audio/mpeg" not in response.headers.get("content-type", "")
        ):
            raise SetupError("PUBLIC_AUDIO_FAILED")
    unsigned = await client.post(endpoint(row, "voice"), data={}, timeout=15)
    if unsigned.status_code != 403:
        raise SetupError("SIGNATURE_GATE_FAILED")
    return {"public_health": True, "public_audio": True, "unsigned_webhook_rejected": True}


async def refresh(client: httpx.AsyncClient, settings: Settings, store: ProbeStore) -> dict:
    row = store.read()
    if not row["call_sid"]:
        return store.public()
    base = _base(settings.twilio_api_base_url, "api.twilio.com")
    call = await _get(
        client,
        settings,
        f"{base}/Accounts/{settings.twilio_account_sid}/Calls/{row['call_sid']}.json",
    )
    if call.get("sid") != row["call_sid"] or call.get("account_sid") != settings.twilio_account_sid:
        raise SetupError("CALL_SCOPE_MISMATCH")
    store.bind(row["call_sid"], status=call.get("status", ""))
    public = store.public()
    public["duration_seconds"] = call.get("duration")
    public["provider_error_code"] = call.get("error_code")
    return public


async def run(command: str, store: ProbeStore, settings: Settings) -> dict:
    if command == "prepare":
        return await prepare(store)
    if command == "status":
        return store.public()
    async with httpx.AsyncClient() as client:
        if command == "verify-public":
            return await verify_public(client, store)
        if command == "call":
            await verify_public(client, store)
            return await place_one_trial_call(client, settings, store)
        return await refresh(client, settings, store)


def main() -> int:
    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument(
        "command",
        choices=("prepare", "serve", "configure-url", "verify-public", "call", "status", "refresh"),
    )
    parser.add_argument("--url", default="", help="Temporary HTTPS origin; never a secret/token")
    args = parser.parse_args()
    # Libraries must not log authenticated URLs, callback tokens or phone numbers.
    logging.disable(logging.CRITICAL)
    settings = Settings(_env_file=ROOT / ".env")
    store = ProbeStore(FOLDER)
    try:
        if args.command == "serve":
            import uvicorn

            uvicorn.run(
                create_probe_app(settings, store),
                host="127.0.0.1",
                port=8011,
                access_log=False,
                log_level="critical",
                proxy_headers=False,
            )
            return 0
        if args.command == "configure-url":
            store.set_url(args.url)
            result = {"public_url_configured": True}
        else:
            result = asyncio.run(run(args.command, store, settings))
        print(json.dumps(result, ensure_ascii=True))
        return 0
    except SetupError as exc:
        print(json.dumps({"status": str(exc)}))
        return 1
    except Exception as exc:
        # Exception messages from HTTP/TTS libraries can include secrets or PII.
        print(json.dumps({"status": "PROBE_FAILED", "error_type": type(exc).__name__}))
        return 1


if __name__ == "__main__":
    raise SystemExit(main())
