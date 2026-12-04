"""Offline wire codec for the independently reviewed native claim client.

No HTTP, credentials, registration, configuration changes or cognition writes.
The caller must already have a trusted snapshot and separate authorization.
The existing contract remains authoritative; this is only wire serialization.
"""
from __future__ import annotations
import json
import math

ENDPOINT = "https://api.deepseek.com/beta/chat/completions"
MODEL = "deepseek-flash"
MAX_RESPONSE_BYTES = 128000


def encode_request(raw, case, *, prompt_variant="v1"):
    from .native_transport_contract_review import check_request
    payload = check_request(raw, case, prompt_variant=prompt_variant)
    # Transform only provider-specific framing, never the admitted claim schema.
    wire = {**payload, "model": MODEL, "stream": False,
            "thinking": {"type": "disabled"}}
    return json.dumps(wire, ensure_ascii=False, allow_nan=False,
                      separators=(",", ":")).encode("utf-8")


def parse_completed_response(raw):
    """Return parsed data or None for an invalid completed response.

    Transport failures must be handled outside this codec. The existing native
    decoder validates proposal semantics and the ledger owns retry decisions.
    """
    if type(raw) is not bytes or not 1 <= len(raw) <= MAX_RESPONSE_BYTES:
        return None

    def unique(pairs):
        value = {}
        for key, item in pairs:
            if key in value:
                raise ValueError("duplicate response key")
            value[key] = item
        return value

    def invalid_constant(_):
        raise ValueError("nonfinite response constant")

    def finite_float(text):
        value = float(text)
        if not math.isfinite(value):
            raise ValueError("nonfinite response number")
        return value

    try:
        value = json.loads(raw.decode("utf-8"), object_pairs_hook=unique,
                           parse_constant=invalid_constant, parse_float=finite_float)
    except (ValueError, UnicodeError, RecursionError):
        return None
    return value if isinstance(value, dict) else None
