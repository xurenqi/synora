"""Pure contract checks for a future owner-reviewed native capability.

This is not an endpoint, transport, permission check, or executable tool.
It never obtains credentials, registers a capability, invokes a provider,
or writes cognitive state. The caller must already possess a trusted,
authorized source snapshot; this module does not establish that authority.
"""
from __future__ import annotations
import json
from .claim_native_contract import request_payload, decode_result
from .claim_proposal import _unique
from .store import Conflict

MAX_REQUEST_BYTES=32768

def check_request(raw,case,*,prompt_variant="v1"):
    """Compare a candidate frame to the existing fixed trusted request.

    Return the locally reconstructed payload, never caller-supplied objects.
    Case and prompt variant are supplied by trusted review code, not extracted
    from the untrusted frame. JSON object order is immaterial; types, arrays,
    content, budgets, schema, and every other field must match exactly.
    """
    if type(raw) is not bytes or not 1<=len(raw)<=MAX_REQUEST_BYTES:
        raise ValueError("bounded native request frame required")
    def reject_constant(_):
        raise ValueError("nonfinite JSON number")
    try:
        actual=json.loads(raw.decode("utf-8"),object_pairs_hook=_unique,
                          parse_constant=reject_constant)
        expected=request_payload(case,prompt_variant=prompt_variant)
        # Canonical comparison avoids Python True == 1 and False == 0.
        def canonical(value):
            return json.dumps(value,sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":"))
        if canonical(actual)!=canonical(expected):
            raise Conflict("native request differs from trusted snapshot")
    except (UnicodeError,RecursionError,TypeError) as exc:
        raise ValueError("invalid native request frame") from exc
    return expected

def inspect_result(result,case,source_event):
    """Reuse the native decoder; expose only its bounded proposal and usage.

    No transport, authorization or write decision is made here. A successful
    preview is not proof of semantic correctness. Invalid output must stay
    distinct from a legitimate no_change.
    """
    decoded=decode_result(result,case,source_event)
    proposal=None
    if decoded["status"] in ("preview","no_change"):
        p=decoded["proposal"]
        proposal={"edits":p["edits"],"nonpersistent":p["nonpersistent"]}
    return {"status":decoded["status"],"proposal":proposal,
            "usage":decoded["usage"],"applied":False,
            "semantic_quality":"not_evaluated"}
