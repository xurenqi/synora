"""Synora business MCP tools; no deployment, shell, credentials or direct database access.

The embedding host must supply an authenticated, per-call application API
transport. Never accept identity or credentials from a tool argument. This
factory does not mount a public endpoint or configure authorization.
"""
from typing import Optional, Literal
import re
from urllib.parse import urlencode

from mcp.server import MCPServer
from mcp.server.mcpserver.exceptions import ToolError
from mcp.types import ToolAnnotations


def _id(value):
    if not isinstance(value, str) or not re.fullmatch(r"[0-9a-f]{32}", value):
        raise ValueError("invalid Synora ID")
    return value


def _seq(value):
    if type(value) is not int or value < 1:
        raise ValueError("positive message sequence required")
    return value


def build_server(request):
    """Trusted request(method, fixed_path, body) -> decoded successful API result.

    The host must bind the current verified human and enforce original API
    authorization on every call. Reject non-success HTTP responses, never
    retry writes automatically, and sanitize transport errors.
    """
    if not callable(request):
        raise TypeError("authenticated application transport required")
    mcp = MCPServer("Synora")
    ro = ToolAnnotations(read_only_hint=True, destructive_hint=False,
                         idempotent_hint=True, open_world_hint=False)
    write = ToolAnnotations(read_only_hint=False, destructive_hint=False,
                            idempotent_hint=False, open_world_hint=False)
    change = ToolAnnotations(read_only_hint=False, destructive_hint=True,
                             idempotent_hint=False, open_world_hint=False)

    def call(method, path, body=None):
        try:
            return request(method, path, body)
        except PermissionError:
            raise ToolError("Synora authorization required") from None
        except Exception:
            # No raw upstream exception, credentials or response body.
            raise ToolError("Synora request failed; check the original request before retrying") from None

    @mcp.tool(annotations=ro)
    def synora_status() -> dict:
        """Read the authenticated user's application identity and enabled capabilities."""
        return call("GET", "/api/me")

    @mcp.tool(annotations=ro)
    def synora_rooms() -> list:
        """List the current user's rooms."""
        return call("GET", "/api/rooms")

    @mcp.tool(annotations=ro)
    def synora_members(room: str) -> list:
        """List members and AI availability in an authorized room."""
        return call("GET", "/api/members?" + urlencode({"room": _id(room)}))

    @mcp.tool(annotations=ro)
    def synora_history(room: str, after: Optional[int] = None,
                       before: Optional[int] = None) -> list:
        """Read a bounded history page. Use after OR before, not both."""
        if after is not None and before is not None:
            raise ValueError("choose one history boundary")
        query = {"room": _id(room)}
        if after is not None:
            query["after"] = _seq(after)
        if before is not None:
            query["before"] = _seq(before)
        return call("GET", "/api/messages?" + urlencode(query))

    @mcp.tool(annotations=write)
    def synora_send(room: str, target: str, body: str, request_id: str,
                    use_cognition: bool, reply_to: Optional[int] = None) -> dict:
        """Send an explicitly requested message. Preserve request_id on uncertainty.
        use_cognition explicitly selects existing permitted cognition lookup.
        Returns the stored message, not a completed AI answer.
        """
        if not body.strip() or len(body.encode("utf-8")) > 8192:
            raise ValueError("bounded message required")
        if type(use_cognition) is not bool:
            raise ValueError("explicit cognition choice required")
        payload = {"room": _id(room), "target": _id(target), "body": body,
                   "request": _id(request_id), "use_cognition": use_cognition}
        if reply_to is not None:
            payload["reply_to"] = _seq(reply_to)
        return call("POST", "/api/messages", payload)

    @mcp.tool(annotations=ro)
    def synora_cognition_status(room: str) -> list:
        """Read cognition decisions and processing stages in the authorized private room."""
        return call("GET", "/api/cognition/status?" + urlencode({"room": _id(room)}))

    @mcp.tool(annotations=change)
    def synora_cognition_choice(room: str, message_seq: int, revoke: bool) -> dict:
        """Select or revoke an existing own message for cognition, only on explicit user request."""
        if type(revoke) is not bool:
            raise ValueError("explicit choice required")
        return call("POST", "/api/cognition/choice",
                    {"room": _id(room), "message_seq": _seq(message_seq), "revoke": revoke})

    @mcp.tool(annotations=ro)
    def synora_review() -> dict:
        """Read the current owner-authorized cognition proposal; never approve automatically."""
        return call("GET", "/api/settings/cognition")

    @mcp.tool(annotations=change)
    def synora_review_decide(chat_event: int, review_digest: str,
                             decision: Literal["approve", "reject"]) -> dict:
        """Apply the owner's explicit decision for the exact current review digest.
        Original review authorization, source checks and hard blocks remain mandatory.
        """
        if not re.fullmatch(r"[0-9a-f]{64}", review_digest):
            raise ValueError("exact review digest required")
        if decision not in ("approve", "reject"):
            raise ValueError("explicit review decision required")
        return call("POST", "/api/settings/cognition",
                    {"chat_event": _seq(chat_event), "review_digest": review_digest,
                     "decision": decision})

    return mcp
