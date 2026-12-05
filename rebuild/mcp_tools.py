"""Synora v1 business tools; no server management or model configuration.

The host supplies a per-call authenticated request function. No endpoint is
mounted here, no grant is issued, and no tool takes an identity or credential.
"""
from __future__ import annotations

import re

_ID = re.compile(r"[0-9a-f]{32}")


def _id(value):
    if not isinstance(value, str) or not _ID.fullmatch(value):
        raise ValueError("invalid Synora ID")
    return value


def _provider(value):
    if value not in ("DeepSeek", "Qwen"):
        raise ValueError("choose a configured provider")
    return value


class ChatTools:
    """Fixed application API mapping. Auth and ownership stay in the host/API."""
    def __init__(self, request):
        if not callable(request):
            raise TypeError("authenticated application transport required")
        self._request = request

    def sessions(self):
        return self._request("GET", "/api/sessions", None)

    def create(self, title="Mio 对话"):
        if not isinstance(title, str) or not title.strip() or len(title) > 100:
            raise ValueError("invalid title")
        return self._request("POST", "/api/sessions", {"title": title})

    def history(self, session):
        return self._request("GET", "/api/history/" + _id(session), None)

    def send(self, session, request_id, provider, text):
        if not isinstance(text, str) or not text.strip() or len(text) > 8000:
            raise ValueError("invalid message")
        return self._request("POST", "/api/send", {
            "session": _id(session), "id": _id(request_id),
            "provider": _provider(provider), "text": text})

    def feedback(self):
        return self._request("GET", "/api/feedback", None)

    def reflect(self, session, turn, provider):
        return self._request("POST", "/api/feedback", {
            "session": _id(session), "turn": _id(turn),
            "provider": _provider(provider)})


def build_server(request):
    """Optional MCP SDK adapter; requires a trusted authorized transport."""
    from mcp.server import MCPServer
    from mcp.server.mcpserver.exceptions import ToolError
    from mcp.types import ToolAnnotations

    tools = ChatTools(request)
    mcp = MCPServer("Synora")
    ro = ToolAnnotations(read_only_hint=True, destructive_hint=False,
                         idempotent_hint=True, open_world_hint=False)
    wr = ToolAnnotations(read_only_hint=False, destructive_hint=False,
                         idempotent_hint=False, open_world_hint=False)

    def call(fn, *args):
        try:
            return fn(*args)
        except PermissionError:
            raise ToolError("Synora authorization required") from None
        except Exception:
            raise ToolError("Synora request failed; inspect the original request before retrying") from None

    @mcp.tool(annotations=ro)
    def synora_sessions() -> dict:
        """List authenticated user's sessions and configured model names."""
        return call(tools.sessions)

    @mcp.tool(annotations=wr)
    def synora_create(title: str = "Mio 对话") -> dict:
        """Create a new conversation for the authenticated owner."""
        return call(tools.create, title)

    @mcp.tool(annotations=ro)
    def synora_history(session: str) -> list:
        """Read recent messages in an authorized session."""
        return call(tools.history, session)

    @mcp.tool(annotations=wr)
    def synora_send(session: str, request_id: str, provider: str, text: str) -> dict:
        """Send one explicitly requested message. Retain request_id if uncertain."""
        return call(tools.send, session, request_id, provider, text)

    @mcp.tool(annotations=ro)
    def synora_feedback() -> dict:
        """Read the latest shared interpretation; it is not an external fact."""
        return call(tools.feedback)

    @mcp.tool(annotations=wr)
    def synora_reflect(session: str, turn: str, provider: str) -> dict:
        """Generate one interpretation of a completed turn on explicit request."""
        return call(tools.reflect, session, turn, provider)

    return mcp
