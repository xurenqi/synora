"""Structured host lifecycle for independently approved new installations.

Never used as a fallback for migration. Requires genuine fresh initialization
evidence and a separately issued root-controlled release decision. Existing
migration startup, ordinary activation, and per-capability grants are retained.
No service installation, credential copying, or grant creation is provided.
"""
from pathlib import Path
import json
import re

from .chat_activation import Activation, CONSUMER
from .chat_live import LiveChat
from .chat_worker import read_source_policy
from .cognition import CognitiveSpaces
from .events import EventConsumer
from .fresh_install_initialize import _config
from .fresh_install_review import _private
from .claim_proposal import _digest
from .independent_native_release import IndependentNativeRelease
from .model_setup import ModelSetup
from .store import Conflict
from .structured_startup import StructuredHost, load_host

_KEYS = {"contract", "initialization_sha256", "host_policy_sha256",
         "config_fingerprint", "ordinary_grant"}


def _release(path):
    p = read_source_policy(path, protected=True)
    if not isinstance(p, dict) or set(p) != _KEYS or p["contract"] != "fresh-structured-release-v1":
        raise PermissionError("separate fresh structured release decision required")
    for key in ("initialization_sha256", "host_policy_sha256", "config_fingerprint"):
        if not isinstance(p[key], str) or not re.fullmatch(r"[0-9a-f]{64}", p[key]):
            raise ValueError("explicit release fingerprint required")
    if not isinstance(p["ordinary_grant"], str) or not Path(p["ordinary_grant"]).is_absolute():
        raise ValueError("explicit ordinary grant required")
    return p


class FreshNativeRelease(IndependentNativeRelease):
    def __init__(self, host):
        self.host = host
        super().__init__(host.queue, host.setup, host.policy["native_release"])

    def allowed(self, identity, chat_event):
        return self.host.release_valid() and super().allowed(identity, chat_event)


class FreshStructuredHost(StructuredHost):
    def __init__(self, chat, config, live, setup, path, release_path):
        if not isinstance(live, LiveChat) or not isinstance(setup, ModelSetup):
            raise PermissionError("authenticated ordinary live activation required")
        if live.config != config or live.store.path.resolve() != chat.store.path.resolve():
            raise PermissionError("matching ordinary live configuration required")
        self.path, self.release_path = Path(path), Path(release_path)
        self.policy, self.release = load_host(self.path), _release(self.release_path)
        self.live, self.setup = live, setup
        p = self.policy
        intake, ident = p["intake"], p["identity"]
        root = chat.store.path.parent.resolve(strict=True)
        _private(root, directory=True)
        _private(root / "chat.db")
        if chat.store.path.resolve() != root / "chat.db" or setup._root.resolve() != root / "model-setup":
            raise Conflict("fresh data and owner setup must share the reviewed root")
        _config(config, root, ident)
        if not setup.authorized({"kind": "human", "id": intake["human"]}):
            raise PermissionError("matching owner required")
        if intake["after_chat_event"] != 0:
            raise Conflict("fresh installation starts at event zero")
        if (self.release["host_policy_sha256"] != _digest(p)
                or self.release["config_fingerprint"] != Activation.fingerprint(config)
                or self.release["ordinary_grant"] != str(live.grant)):
            raise Conflict("fresh release policy differs from reviewed configuration")
        self.root, self.chat = root, chat
        with chat.store.transaction(write=False) as db:
            if not db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='fresh_install_initialized_v1'").fetchone():
                raise Conflict("fresh initialization evidence required")
            row = db.execute("SELECT receipt,sha256 FROM fresh_install_initialized_v1 WHERE singleton=1").fetchone()
            if row is None:
                raise Conflict("missing fresh initialization evidence")
            record = json.loads(row["receipt"])
            if row["sha256"] != self.release["initialization_sha256"] or _digest(record) != row["sha256"]:
                raise Conflict("fresh initialization evidence differs")
            d, review = record["decision"], record["review"]
            if (record["contract"] != "fresh-initialization-receipt-v1"
                    or record["activation"] != {"baseline": 0, "created": True}
                    or d["contract"] != "fresh-initialize-v1"
                    or (d["root"], d["human"], d["identity"], d["room"], d["target"]) !=
                    (str(root), intake["human"], ident, intake["room"], intake["target"])
                    or d["config_fingerprint"] != self.release["config_fingerprint"]
                    or d["review_digest"] != review["review_digest"]
                    or _digest({k: v for k, v in review.items() if k != "review_digest"}) != review["review_digest"]
                    or review["state"] != "review_only" or review["release_authorized"] is not False
                    or review["chat_boundary"] != 0
                    or d["vocabulary_head"] != review["vocabulary_head_sha256"]):
                raise Conflict("fresh initialization scope mismatch")
            chat._owner(db, intake["room"], intake["human"])
            chat._human(db, intake["human"])
            if {r[0] for r in db.execute("SELECT member FROM chat_memberships WHERE room=?", (intake["room"],))} != {intake["human"], ident}:
                raise PermissionError("reviewed private room required")
        if Activation(chat.store).require(EventConsumer(chat.store, CONSUMER), config)["baseline"] != 0:
            raise Conflict("fresh activation baseline differs")
        spaces = CognitiveSpaces(chat, config["cognition"]["root"])
        with spaces._open(ident).transaction(write=False) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name IN ('structured_cutover_v1','legacy_chat_observation_intake_v1')").fetchone():
                raise Conflict("legacy migration data not permitted in fresh startup")
            head = db.execute("SELECT identity,genesis_sha256 FROM scope_vocabulary_head_v1 WHERE singleton=1").fetchone()
            if head is None or tuple(head) != (ident, d["vocabulary_head"]):
                raise Conflict("initial vocabulary lineage differs")
        if not self.release_valid():
            raise PermissionError("fresh release decision changed")
        self._bind_components(chat, spaces)

    def release_valid(self):
        try:
            return (_release(self.release_path) == self.release
                    and load_host(self.path) == self.policy)
        except (OSError, ValueError, PermissionError, TypeError):
            return False

    def _granted(self, key):
        return self.release_valid() and super()._granted(key)

    def bind_worker(self, router):
        if router.live is not self.live or not self.release_valid():
            raise PermissionError("matching independently approved live worker required")
        release = FreshNativeRelease(self)
        router.bind_structured(self.queue, authorize=self.reply_authorize)
        self.live.source_policy = self.choices.policy_hash
        self.live.autonomy_capable = True
        return release
