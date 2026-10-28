"""How the brain runs a tool. The voice worker uses HTTP; the chat endpoint runs in-process.
Both end in the backend's run_tool, with the same session-scoped authorization."""

from __future__ import annotations

from dataclasses import dataclass
from typing import Any, Protocol


@dataclass(frozen=True)
class ToolResult:
    ok: bool
    body: dict[str, Any]

    @property
    def code(self) -> str:
        return "ok" if self.ok else str(self.body.get("code", "ERROR"))


class ToolExecutor(Protocol):
    async def call(self, name: str, args: Any) -> ToolResult: ...
