"""New-install initialization, separate from legacy migration and live release.

Only for a stopped, pristine, independently provisioned installation.
Requires a separate protected operator decision binding the exact review and
worker config. Does not start a service, bind a StructuredHost, create a
migration receipt, install grants, access a provider or release network use.
An interrupted initialization is left for inspection, not silently retried.
"""
import re
from pathlib import Path

from .activation_migration import activation_lock
from .chat_activation import Activation, CONSUMER
from .chat_worker import read_source_policy
from .events import EventConsumer
from .fresh_install_review import preview_fresh_install, _private
from .shared_model_gateway import SharedGatewayProvider
from .store import Conflict, Store, encode
from .claim_proposal import _digest

_KEYS = {"contract", "root", "human", "identity", "room", "target",
         "vocabulary_head", "review_digest", "config_fingerprint"}


def _decision(path):
    data = read_source_policy(path, protected=True)
    if not isinstance(data, dict) or set(data) != _KEYS or data["contract"] != "fresh-initialize-v1":
        raise PermissionError("independent fresh initialization decision required")
    for key in ("human", "identity", "room", "target"):
        if not isinstance(data[key], str) or not re.fullmatch(r"[0-9a-f]{32}", data[key]):
            raise ValueError("explicit installation identity required")
    for key in ("vocabulary_head", "review_digest", "config_fingerprint"):
        if not isinstance(data[key], str) or not re.fullmatch(r"[0-9a-f]{64}", data[key]):
            raise ValueError("explicit reviewed fingerprints required")
    if not isinstance(data["root"], str) or not Path(data["root"]).is_absolute():
        raise ValueError("explicit installation root required")
    return data


def _config(config, root, identity):
    if not isinstance(config, dict) or set(config) != {"providers", "bindings", "cognition"}:
        raise ValueError("fresh worker must not have legacy feedback")
    providers, bindings = config["providers"], config["bindings"]
    if (not isinstance(providers, dict) or len(providers) != 1
            or not isinstance(bindings, dict) or set(bindings) != {identity}
            or not isinstance(bindings[identity], str) or bindings[identity] not in providers):
        raise ValueError("exact fresh AI binding required")
    if config["cognition"] != {"root": str(root / "private"), "rooms": {}}:
        raise Conflict("fresh private cognition scope differs")
    name = bindings[identity]
    p = providers[name]
    keys = {"kind", "socket", "model", "max_tokens"}
    if not isinstance(p, dict) or set(p) not in (keys, keys | {"decision_envelope"}) or p["kind"] != "shared":
        raise ValueError("explicit shared gateway required")
    if "decision_envelope" in p and p["decision_envelope"] is None:
        raise ValueError("explicit envelope mode required")
    # Constructor validates syntax and budget only; never call or probe socket.
    SharedGatewayProvider(name, p["model"], p["socket"],
                          max_tokens=p["max_tokens"], decision_envelope=p.get("decision_envelope"))


def initialize_fresh_chat(root, *, decision_path, config_path):
    """Prepare only ordinary activation for a genuinely new, offline database.

    The separate root-controlled decision must be issued by an authorized
    operator following review, not derived automatically from a preview.
    This function has no CLI, service control or release authority.
    """
    root = Path(root)
    if not root.is_absolute() or root.resolve(strict=True) != root:
        raise ValueError("resolved existing installation root required")
    _private(root, directory=True)
    _private(root / "chat.db")
    decision = _decision(decision_path)
    if decision["root"] != str(root):
        raise PermissionError("decision belongs to another installation")
    config = read_source_policy(config_path, protected=True)
    _config(config, root, decision["identity"])
    if Activation.fingerprint(config) != decision["config_fingerprint"]:
        raise Conflict("worker configuration differs from reviewed configuration")

    def authorized():
        return (_decision(decision_path) == decision
                and read_source_policy(config_path, protected=True) == config)

    with activation_lock(root / "chat.db", exclusive=True):
        review = preview_fresh_install(root, human=decision["human"],
            identity=decision["identity"], room=decision["room"], target=decision["target"],
            expected_vocabulary_head=decision["vocabulary_head"], authorize=authorized)
        if review["review_digest"] != decision["review_digest"]:
            raise Conflict("installation differs from approved review")
        if not authorized():
            raise PermissionError("initialization decision changed")
        store = Store(root / "chat.db")
        consumer = EventConsumer(store, CONSUMER)
        activation = Activation(store)
        # No history may have appeared since preflight. A trusted stopped
        # installation and exclusive lock are prerequisites, not a sandbox.
        with store.transaction(write=False) as db:
            if db.execute("SELECT 1 FROM chat_messages LIMIT 1").fetchone() or db.execute(
                    "SELECT 1 FROM events LIMIT 1").fetchone():
                raise Conflict("fresh installation now has history")
        if not authorized():
            raise PermissionError("initialization decision changed")
        receipt = activation.initialize(consumer, config)
        if receipt != {"baseline": 0, "created": True}:
            raise Conflict("unexpected initial activation; inspect without retrying")
        if activation.require(consumer, config) != {"baseline": 0, "cursor": 0}:
            raise Conflict("initial activation readback differs")
        # Persist evidence of the completed initialization, not authorization.
        # A separate protected release decision must pin this exact record.
        record = {"contract": "fresh-initialization-receipt-v1",
                  "decision": decision, "review": review, "activation": receipt}
        record_sha = _digest(record)
        with store.transaction() as db:
            if not authorized():
                raise PermissionError("initialization decision changed")
            if db.execute("SELECT 1 FROM events LIMIT 1").fetchone():
                raise Conflict("installation no longer pristine")
            db.execute("""CREATE TABLE fresh_install_initialized_v1 (
                singleton INTEGER PRIMARY KEY CHECK(singleton=1),
                receipt TEXT NOT NULL, sha256 TEXT NOT NULL)""")
            db.execute("INSERT INTO fresh_install_initialized_v1 VALUES(1,?,?)",
                       (encode(record), record_sha))
    return {"state": "ordinary_initialized_not_released",
            "review_digest": review["review_digest"],
            "config_fingerprint": decision["config_fingerprint"],
            "activation": receipt, "initialization_sha256": record_sha,
            "release_authorized": False}
