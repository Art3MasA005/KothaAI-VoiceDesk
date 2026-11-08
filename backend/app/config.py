"""All provider names, model ids, URLs and secrets come from the environment (CLAUDE.md rule 6)."""

from __future__ import annotations

from functools import lru_cache

from pydantic import Field
from pydantic_settings import BaseSettings, SettingsConfigDict


class Settings(BaseSettings):
    model_config = SettingsConfigDict(env_file=".env", extra="ignore")

    openrouter_api_key: str = ""
    openrouter_base_url: str = ""
    llm_model: str = ""
    llm_reasoning: str = ""  # "off" disables the model's thinking step
    embedding_model: str = ""
    # Scenario suite only (eval/run_eval.py): the simulated customer and the language/politeness
    # judge. Empty = fall back to LLM_MODEL; a different judge avoids self-grading.
    eval_customer_model: str = ""
    eval_judge_model: str = ""
    stt_provider: str = "soniox"
    tts_provider: str = "edge"
    supabase_url: str = ""
    # Public key; the admin API sends it with a staff member's token to Supabase Auth to check
    # who they are. Empty = every admin request is refused.
    supabase_anon_key: str = ""
    database_url: str = ""
    backend_url: str = ""
    n8n_webhook_url: str = ""
    n8n_webhook_secret: str = ""
    # Shared by the backend and trusted server-side callers (voice worker, textmode) to open
    # agent sessions. Empty means session creation is refused.
    agent_shared_secret: str = ""
    livekit_url: str = ""
    livekit_api_key: str = ""
    livekit_api_secret: str = ""
    # Must match the name the voice worker registers with (agent/main.py reads the same key).
    livekit_agent_name: str = "kothabot"
    voice_token_ttl_seconds: int = 600
    # Secure cookies need HTTPS; browsers also accept them on http://localhost.
    chat_cookie_secure: bool = True
    # Browser origins allowed to call the API with cookies (comma-separated). Empty = same
    # origin only.
    cors_origins: str = ""
    # Links the agent may send in chat; every other URL is removed (S14).
    shop_domain: str = ""
    # Trust X-Forwarded-For for the client IP. Only behind a proxy that sets it (Render).
    trust_proxy_headers: bool = False
    # Per-IP request limits (S14). Off only for local testing, where every call shares one IP.
    rate_limits: bool = True
    # Key for hashing one-time codes (S3). Empty = OTP refused (fail closed).
    otp_secret: str = ""
    # n8n (M4) | dev_console (prints codes on the backend terminal; local testing only)
    otp_delivery: str = "n8n"
    # Background loop (M4): closes idle sessions, writes summaries, delivers n8n events.
    # Off in tests and on a second instance that should only serve requests.
    background_jobs: bool = True
    # A session with no turn or tool call for this long is closed (chats have no hang-up).
    session_idle_minutes: int = 15
    # Minimum cosine similarity for a confident KB answer; chosen by eval/kb_eval.py.
    kb_min_score: float = 0.5
    # Owner commerce controls are independent from summaries/customer email jobs.
    commerce_jobs: bool = False
    telegram_owner_user_id: int = 0
    telegram_owner_chat_id: int = 0
    owner_poll_seconds: int = 60
    # Twilio setup only; outbound customer-call execution is a separate implementation gate.
    calling_provider: str = ""
    twilio_account_sid: str = ""
    twilio_auth_token: str = Field(default="", repr=False)
    twilio_api_base_url: str = ""
    twilio_trunking_base_url: str = ""
    twilio_trunk_sid: str = ""
    twilio_from_number: str = ""
    twilio_sip_username: str = Field(default="", repr=False)
    twilio_sip_password: str = Field(default="", repr=False)
    livekit_outbound_trunk_id: str = ""
    # One-shot, 60-second keypad capability probe. Never used by customer checkout/orders.
    twilio_trial_to_number: str = Field(default="", repr=False)
    twilio_trial_from_number: str = Field(default="", repr=False)


@lru_cache
def get_settings() -> Settings:
    return Settings()
