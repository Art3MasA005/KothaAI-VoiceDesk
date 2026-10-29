"""Agent text sent to a browser (S14). The widget must render it as plain text; this is the
backend's second layer: no markup, and no links except to the shop's own domain."""

from __future__ import annotations

import re

_TAG = re.compile(r"<[^>]{0,200}>")
_URL = re.compile(r"\b(?:https?://|www\.)[^\s<>\"']+", re.IGNORECASE)


def sanitize_agent_text(text: str, shop_domain: str = "") -> str:
    text = _TAG.sub("", text)

    def keep_shop_links(match: re.Match) -> str:
        url = match.group(0)
        host = re.sub(r"^(?:https?://)?(?:www\.)?", "", url, flags=re.IGNORECASE).split("/")[0]
        host = host.split(":")[0].lower()
        shop = shop_domain.lower().removeprefix("www.")
        if shop and (host == shop or host.endswith("." + shop)):
            return url
        return "[link removed]"

    return _URL.sub(keep_shop_links, text)
