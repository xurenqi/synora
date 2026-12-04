"""Independent native client adapter, with transport supplied by trusted host.

No credential access, network implementation, tool registration or scheduling.
The existing NativeApplication owns admission, durable deduplication and
review. This adapter is deliberately not a substitute for those checks.
"""
from __future__ import annotations
from copy import deepcopy
import json
from .claim_native_contract import request_payload
from .independent_native_wire import encode_request, parse_completed_response


def bind_completion(case, exchange, *, authorize, prompt_variant="v1"):
    """Bind a trusted source snapshot to the existing completion callback.

    exchange accepts encoded request bytes and returns completed response bytes.
    A separately reviewed host must supply it; transport exceptions propagate
    to the existing ledger. No retry, fallback, or automatic application.
    """
    if not callable(exchange) or not callable(authorize) or authorize() is not True:
        raise PermissionError("explicit independent transport authorization required")
    snapshot = deepcopy(case)
    request_payload(snapshot, prompt_variant=prompt_variant)

    def complete(payload):
        if authorize() is not True:
            raise PermissionError("independent transport authorization revoked")
        raw = json.dumps(payload, ensure_ascii=False, allow_nan=False).encode("utf-8")
        wire = encode_request(raw, snapshot, prompt_variant=prompt_variant)
        if authorize() is not True:
            raise PermissionError("independent transport authorization revoked")
        return parse_completed_response(exchange(wire))

    return complete
