"""Protected, separately scoped activation for the independent native client.

Trusted host integration only. No automatic activation, old task replay,
public inference route, credential transfer, or changes to the legacy queue.
"""
from __future__ import annotations
import re
import time
from pathlib import Path
from .chat_worker import read_source_policy
from .shared_model_gateway import grant_active
from .claim_chat_intake import ClaimChatIntake
from .model_setup import ModelSetup
from .independent_native_entry import infer_independent

GRANT_NAME = "synora-independent-native.enabled"
_KEYS = {"owner", "room", "identity", "target", "policy_hash",
         "after_chat_event", "expires", "grant"}


def load_release(path):
    path = Path(path)
    # Reuse the existing root-protected, bounded policy-file reader.
    value = read_source_policy(path, protected=True)
    if not isinstance(value, dict) or set(value) != _KEYS:
        raise ValueError("explicit independent release scope required")
    for name in ("owner", "room", "identity", "target"):
        if not isinstance(value[name], str) or not re.fullmatch(r"[0-9a-f]{32}", value[name]):
            raise ValueError("invalid independent release identity")
    if not isinstance(value["policy_hash"], str) or not re.fullmatch(
            r"claim-v1:[0-9a-f]{64}", value["policy_hash"]):
        raise ValueError("structured intake policy required")
    if (type(value["after_chat_event"]) is not int or value["after_chat_event"] < 0
        or type(value["expires"]) is not int or value["expires"] <= 0):
        raise ValueError("explicit release boundary and expiry required")
    if not isinstance(value["grant"], str):
        raise ValueError("dedicated grant required")
    grant = Path(value["grant"])
    if not grant.is_absolute() or grant.name != GRANT_NAME:
        raise ValueError("dedicated independent grant required")
    return value


class IndependentNativeRelease:
    """Bind a fresh, separately authorized release to an existing intake.

    This class does not construct or migrate a production queue. The host
    must use an already reviewed structured queue, not the legacy intake.
    """
    def __init__(self, queue, setup, policy_path):
        if not isinstance(queue, ClaimChatIntake) or queue.native is None:
            raise PermissionError("existing structured native intake required")
        if not isinstance(setup, ModelSetup):
            raise TypeError("independent model configuration required")
        self.queue, self.setup = queue, setup
        self.path = Path(policy_path)
        self.policy = load_release(self.path)
        if not self._matches():
            raise PermissionError("independent release scope mismatch")

    def _matches(self):
        p, q = self.policy, self.queue
        return (p["owner"] == q.human and p["room"] == q.room
                and p["identity"] == q.identity and p["target"] == q.app.target
                and p["policy_hash"] == q.policy_hash
                and p["after_chat_event"] >= q.after
                and self.setup.authorized({"kind": "human", "id": p["owner"]}))

    def allowed(self, identity, chat_event):
        if (not isinstance(identity, dict) or not self.setup.authorized(identity)
            or identity.get("id") != self.policy["owner"]
            or type(chat_event) is not int
            or chat_event <= self.policy["after_chat_event"]):
            return False
        try:
            return (self._matches() and load_release(self.path) == self.policy
                    and time.time() < self.policy["expires"]
                    and grant_active(self.policy["grant"]))
        except (OSError, ValueError, PermissionError, TypeError):
            return False

    def infer(self, chat_event, *, identity, allow_network=False):
        if allow_network is not True or not self.allowed(identity, chat_event):
            raise PermissionError("independent release not authorized")
        return infer_independent(
            self.queue, chat_event, self.setup, identity=identity,
            authorize=lambda: self.allowed(identity, chat_event),
            allow_network=True)
