"""Isolated Twilio trial keypad probe: signed callbacks, one dial attempt, no order access."""

import base64
import hashlib
import hmac
import re
import secrets
import sqlite3
import time
from collections.abc import Iterator
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qs, urlsplit
from xml.etree.ElementTree import Element, SubElement, tostring

import httpx
from fastapi import FastAPI, HTTPException, Request
from fastapi.responses import FileResponse, Response

from backend.app.config import Settings
from backend.app.services.telephony_setup import SetupError, _base, _get

TTL_SECONDS = 3600
CALL_SECONDS = 60
AUDIO_NAMES = ("greeting", "confirmed", "declined", "noinput")
CALL_STATUSES = {
    "queued",
    "initiated",
    "ringing",
    "in-progress",
    "completed",
    "busy",
    "failed",
    "no-answer",
    "canceled",
}
TERMINAL = {"completed", "busy", "failed", "no-answer", "canceled"}


def twilio_signature(token: str, url: str, params: dict[str, str]) -> str:
    text = url + "".join(key + params[key] for key in sorted(params))
    return base64.b64encode(hmac.new(token.encode(), text.encode(), hashlib.sha1).digest()).decode()


class ProbeStore:
    """Private local state survives process restarts; claiming cannot cause a second dial."""

    def __init__(self, folder: Path):
        self.folder = folder
        self.db = folder / "probe.sqlite3"

    @contextmanager
    def connect(self) -> Iterator[sqlite3.Connection]:
        conn = sqlite3.connect(self.db, timeout=5)
        conn.row_factory = sqlite3.Row
        try:
            with conn:
                yield conn
        finally:
            conn.close()

    def initialize(self) -> None:
        self.folder.mkdir(parents=True, exist_ok=True)
        with self.connect() as conn:
            conn.execute(
                "create table if not exists probe (id integer primary key check(id=1), "
                "nonce text not null,created real not null,public_url text not null default '', "
                "attempted integer not null default 0,call_sid text not null default '', "
                "call_status text not null default 'prepared',result text not null default '', "
                "voice_hits integer not null default 0,digit_hits integer not null default 0, "
                "http_status integer, error_code integer,error_message text)"
            )
            conn.execute(
                "insert or ignore into probe(id,nonce,created) values(1,?,?)",
                (secrets.token_urlsafe(32), time.time()),
            )

    def read(self) -> dict:
        with self.connect() as conn:
            return dict(conn.execute("select * from probe where id=1").fetchone())

    def public(self) -> dict:
        row = self.read()
        return {
            k: row[k]
            for k in (
                "attempted",
                "call_status",
                "result",
                "voice_hits",
                "digit_hits",
                "http_status",
                "error_code",
                "error_message",
            )
        }

    def set_url(self, url: str) -> None:
        parsed = urlsplit(url)
        if (
            parsed.scheme != "https"
            or not parsed.hostname
            or parsed.username
            or parsed.password
            or parsed.path not in ("", "/")
            or parsed.query
            or parsed.fragment
        ):
            raise SetupError("INVALID_PUBLIC_URL")
        with self.connect() as conn:
            if (
                conn.execute(
                    "update probe set public_url=? where id=1 and attempted=0", (url.rstrip("/"),)
                ).rowcount
                != 1
            ):
                raise SetupError("PROBE_ALREADY_ATTEMPTED")

    def claim(self) -> dict:
        with self.connect() as conn:
            conn.execute("begin immediate")
            row = dict(conn.execute("select * from probe where id=1").fetchone())
            if time.time() - row["created"] > TTL_SECONDS:
                raise SetupError("PROBE_EXPIRED")
            if not row["public_url"]:
                raise SetupError("PUBLIC_URL_REQUIRED")
            if row["attempted"]:
                raise SetupError("PROBE_ALREADY_ATTEMPTED")
            conn.execute("update probe set attempted=1,call_status='submitting' where id=1")
            return row

    def bind(self, sid: str, **updates) -> None:
        if not re.fullmatch(r"CA[0-9a-fA-F]{32}", sid):
            raise SetupError("INVALID_CALL_SID")
        with self.connect() as conn:
            conn.execute("begin immediate")
            row = dict(conn.execute("select * from probe where id=1").fetchone())
            if not row["attempted"] or row["call_sid"] not in ("", sid):
                raise SetupError("CALL_SCOPE_MISMATCH")
            status = updates.get("status", row["call_status"])
            if status not in CALL_STATUSES:
                status = row["call_status"]
            if row["call_status"] in TERMINAL:
                status = row["call_status"]
            result = row["result"] or updates.get("result", "")
            conn.execute(
                "update probe set call_sid=?,call_status=?,result=?, "
                "voice_hits=voice_hits+?,digit_hits=digit_hits+? where id=1",
                (
                    sid,
                    status,
                    result,
                    int(updates.get("voice", False)),
                    int(updates.get("digit", False)),
                ),
            )

    def record_http(self, status: int | None, code=None, message=None) -> None:
        with self.connect() as conn:
            conn.execute(
                "update probe set http_status=?,error_code=?,error_message=? where id=1",
                (status, code, message),
            )
            if status is not None and status >= 400:
                conn.execute("update probe set call_status='api-rejected' where id=1")


def endpoint(row: dict, suffix: str) -> str:
    return f"{row['public_url']}/probe/{row['nonce']}/{suffix}"


def create_probe_app(settings: Settings, store: ProbeStore) -> FastAPI:
    app = FastAPI(docs_url=None, redoc_url=None, openapi_url=None)

    def state(nonce: str) -> dict:
        row = store.read()
        if (
            not hmac.compare_digest(nonce, row["nonce"])
            or time.time() - row["created"] > TTL_SECONDS
        ):
            raise HTTPException(404)
        return row

    async def authenticated(request: Request, nonce: str) -> dict[str, str]:
        row = state(nonce)
        if not row["public_url"] or not settings.twilio_auth_token:
            raise HTTPException(503)
        raw = await request.body()
        if len(raw) > 8192:
            raise HTTPException(400)
        try:
            pairs = parse_qs(raw.decode("utf-8"), keep_blank_values=True, max_num_fields=100)
        except (ValueError, UnicodeDecodeError):
            raise HTTPException(400) from None
        if any(len(values) != 1 for values in pairs.values()):
            raise HTTPException(400)
        params = {key: values[0] for key, values in pairs.items()}
        # Use our configured public origin, not spoofable forwarded Host/Proto headers.
        url = row["public_url"] + request.url.path
        if request.url.query:
            url += "?" + request.url.query
        expected = twilio_signature(settings.twilio_auth_token, url, params)
        if not hmac.compare_digest(expected, request.headers.get("X-Twilio-Signature", "")):
            raise HTTPException(403)
        if (
            params.get("AccountSid") != settings.twilio_account_sid
            or params.get("To") != settings.twilio_trial_to_number
            or params.get("From") != settings.twilio_trial_from_number
        ):
            raise HTTPException(403)
        return params

    @app.get("/health")
    async def health():
        return {"status": "ok", "mode": "isolated-keypad-demo", "order_writes": False}

    @app.get("/probe/{nonce}/audio/{name}.mp3")
    async def audio(nonce: str, name: str):
        state(nonce)
        if name not in AUDIO_NAMES:
            raise HTTPException(404)
        path = store.folder / "audio" / f"{name}.mp3"
        if not path.is_file():
            raise HTTPException(404)
        return FileResponse(path, media_type="audio/mpeg")

    @app.post("/probe/{nonce}/voice")
    async def voice(request: Request, nonce: str):
        params = await authenticated(request, nonce)
        try:
            store.bind(params.get("CallSid", ""), voice=True)
        except SetupError:
            raise HTTPException(409) from None
        row = store.read()
        root = Element("Response")
        gather = SubElement(
            root,
            "Gather",
            input="dtmf",
            numDigits="1",
            timeout="8",
            action=endpoint(row, "digits"),
            method="POST",
            actionOnEmptyResult="true",
        )
        SubElement(gather, "Play").text = endpoint(row, "audio/greeting.mp3")
        SubElement(root, "Hangup")
        return Response(tostring(root, encoding="unicode"), media_type="application/xml")

    @app.post("/probe/{nonce}/digits")
    async def digits(request: Request, nonce: str):
        params = await authenticated(request, nonce)
        value = params.get("Digits", "")
        if not re.fullmatch(r"[0-9*#]?", value):
            raise HTTPException(400)
        result = "confirmed" if value == "1" else "declined" if value else "noinput"
        try:
            if store.read()["voice_hits"] < 1:
                raise SetupError("VOICE_STEP_REQUIRED")
            store.bind(params.get("CallSid", ""), digit=True, result=result)
        except SetupError:
            raise HTTPException(409) from None
        row = store.read()
        root = Element("Response")
        SubElement(root, "Play").text = endpoint(row, f"audio/{row['result']}.mp3")
        SubElement(root, "Hangup")
        return Response(tostring(root, encoding="unicode"), media_type="application/xml")

    @app.post("/probe/{nonce}/status")
    async def status(request: Request, nonce: str):
        params = await authenticated(request, nonce)
        if params.get("CallStatus") not in CALL_STATUSES:
            raise HTTPException(400)
        try:
            store.bind(params.get("CallSid", ""), status=params["CallStatus"])
        except SetupError:
            raise HTTPException(409) from None
        return Response(status_code=204)

    return app


async def place_one_trial_call(
    client: httpx.AsyncClient, settings: Settings, store: ProbeStore
) -> dict:
    if (
        not re.fullmatch(r"AC[0-9a-fA-F]{32}", settings.twilio_account_sid)
        or not settings.twilio_auth_token
        or not re.fullmatch(r"\+8801[3-9][0-9]{8}", settings.twilio_trial_to_number)
        or not re.fullmatch(r"\+[1-9][0-9]{6,14}", settings.twilio_trial_from_number)
    ):
        raise SetupError("INVALID_TRIAL_CALL_CONFIGURATION")
    if any(not (store.folder / "audio" / f"{name}.mp3").is_file() for name in AUDIO_NAMES):
        raise SetupError("AUDIO_NOT_PREPARED")
    base = _base(settings.twilio_api_base_url, "api.twilio.com")
    account = await _get(client, settings, f"{base}/Accounts/{settings.twilio_account_sid}.json")
    if account.get("sid") != settings.twilio_account_sid or account.get("status") != "active":
        raise SetupError("ACCOUNT_NOT_ACTIVE")
    if account.get("type") != "Trial":
        raise SetupError("TRIAL_ONLY_NO_PAID_CALLS")
    row = (
        store.claim()
    )  # Persist before POST: no automatic retries, even after an ambiguous timeout.
    try:
        response = await client.post(
            f"{base}/Accounts/{settings.twilio_account_sid}/Calls.json",
            auth=(settings.twilio_account_sid, settings.twilio_auth_token),
            data={
                "To": settings.twilio_trial_to_number,
                "From": settings.twilio_trial_from_number,
                "Url": endpoint(row, "voice"),
                "StatusCallback": endpoint(row, "status"),
                "TimeLimit": str(CALL_SECONDS),
                "Timeout": "20",
            },
            timeout=15,
            follow_redirects=False,
        )
    except httpx.HTTPError:
        store.record_http(None, message="Network result unknown; no automatic retry.")
        raise SetupError("CALL_SUBMISSION_UNKNOWN_NO_RETRY") from None
    try:
        data = response.json()
    except ValueError:
        data = {}
    if not isinstance(data, dict):
        data = {}
    if response.status_code != 201:
        text = str(data.get("message", "Call API did not accept the probe."))
        for secret in (
            settings.twilio_auth_token,
            settings.twilio_account_sid,
            settings.twilio_trial_to_number,
            settings.twilio_trial_from_number,
        ):
            text = text.replace(secret, "[redacted]")
        text = re.sub(r"\+?\d{7,}", "[number]", text)[:400]
        code = data.get("code") if type(data.get("code")) is int else None
        store.record_http(response.status_code, code, text)
        return store.public()
    store.record_http(response.status_code)
    store.bind(data.get("sid", ""), status=data.get("status", "queued"))
    return store.public()
