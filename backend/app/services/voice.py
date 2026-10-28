"""LiveKit join tokens for browser voice calls.

The token is short-lived and minted here, never in the browser (S12). It names one fresh room
and asks LiveKit to dispatch the voice worker into it, so a caller can only ever reach the
room created for them. The worker opens its own backend session with the shared secret; no
agent credential travels through the browser.
"""

from __future__ import annotations

import secrets
from datetime import timedelta

from livekit import api

from backend.app.config import Settings
from backend.app.models.voice import VoiceToken


class VoiceNotConfigured(Exception):
    pass


def mint_join_token(settings: Settings) -> VoiceToken:
    if not (settings.livekit_url and settings.livekit_api_key and settings.livekit_api_secret):
        raise VoiceNotConfigured
    room = f"call-{secrets.token_hex(8)}"
    identity = f"customer-{secrets.token_hex(4)}"
    token = (
        api.AccessToken(settings.livekit_api_key, settings.livekit_api_secret)
        .with_identity(identity)
        .with_ttl(timedelta(seconds=settings.voice_token_ttl_seconds))
        .with_grants(
            api.VideoGrants(
                room_join=True,
                room=room,
                can_publish=True,
                can_subscribe=True,
                # Data lets the page send typed text (order numbers) to the agent; the room
                # holds only this customer and the agent, and the worker caps typed input.
                can_publish_data=True,
            )
        )
        .with_room_config(
            api.RoomConfiguration(
                name=room,
                empty_timeout=30,
                max_participants=2,  # the customer and the agent
                agents=[api.RoomAgentDispatch(agent_name=settings.livekit_agent_name)],
            )
        )
        .to_jwt()
    )
    return VoiceToken(url=settings.livekit_url, token=token, room=room)
