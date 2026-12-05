"""Owner-scoped, revisioned environment/state documents.

No sensor claims, autonomous writers, or interpretation rules. Producers can
use the same write contract later. The current document is bounded for prompts.
"""
from __future__ import annotations

import json
import math
import time
from synora.store import Conflict, encode
from . import state_dynamics as dynamics

MAX_CONTENT = 1000
SOURCES = ("simulated", "user_reported", "inferred")
FREQUENCIES = ("stable", "slow", "fast")


def _value(value):
    if isinstance(value, str):
        return len(value) <= 500
    if type(value) is bool or value is None:
        return True
    if type(value) is int:
        return abs(value) <= 10**15
    if type(value) is float:
        return math.isfinite(value) and abs(value) <= 10**15
    if isinstance(value, list):
        return len(value) <= 16 and all(not isinstance(v, (list, dict)) and _value(v) for v in value)
    return False


def validate(blocks):
    if not isinstance(blocks, list) or len(blocks) > 16:
        raise ValueError("invalid state blocks")
    names = set()
    for b in blocks:
        if not isinstance(b, dict) or not {"name", "source", "properties", "body"} <= set(b) or set(b) - {"name", "source", "properties", "body", "frequency", "body_frequency", "rules"}:
            raise ValueError("invalid state block")
        name, source, props, body = b["name"], b["source"], b["properties"], b["body"]
        if not isinstance(name, str) or not name.strip() or len(name) > 60 or name in names:
            raise ValueError("invalid or duplicate state name")
        names.add(name)
        if source not in SOURCES or not isinstance(body, str) or len(body) > 500:
            raise ValueError("invalid state source or body")
        if not isinstance(props, dict) or len(props) > 24:
            raise ValueError("invalid state properties")
        if not all(isinstance(k,str) and k.strip() and len(k)<=60 and _value(v) for k,v in props.items()):
            raise ValueError("invalid state property")
        freq = b.get("frequency", {})
        if not isinstance(freq, dict) or not all(k in props and v in FREQUENCIES for k,v in freq.items()):
            raise ValueError("invalid property frequency")
        if b.get("body_frequency", "fast") not in FREQUENCIES:
            raise ValueError("invalid body frequency")
        rules = b.get("rules", {})
        if not isinstance(rules, dict) or not all(k in props for k in rules):
            raise ValueError("invalid property time rules")
        for key, rule in rules.items():
            dynamics.validate_rule(b, key, rule)
    if len(encode([{k:v for k,v in b.items() if k != "rules"} for b in blocks])) > MAX_CONTENT:
        raise ValueError("state exceeds character budget")
    if len(encode(dynamics.strip_anchors(blocks))) > 5000:
        raise ValueError("state rule configuration exceeds budget")


class StateSpace:
    def __init__(self, store):
        self.store = store
        with store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS rebuild_state_revisions(
                owner TEXT NOT NULL, revision INTEGER NOT NULL,
                blocks TEXT NOT NULL, updated REAL NOT NULL,
                PRIMARY KEY(owner, revision))""")

    @staticmethod
    def _read(db, owner, revision=None):
        if not isinstance(owner, str) or not owner:
            raise PermissionError("owner required")
        if revision == 0:
            return {"revision": 0, "blocks": [], "updated": None}
        if revision is None:
            row = db.execute("SELECT * FROM rebuild_state_revisions WHERE owner=? ORDER BY revision DESC LIMIT 1", (owner,)).fetchone()
        else:
            row = db.execute("SELECT * FROM rebuild_state_revisions WHERE owner=? AND revision=?", (owner, revision)).fetchone()
            if row is None:
                raise KeyError("state revision not found")
        return {"revision": row["revision"], "blocks": json.loads(row["blocks"]), "updated": row["updated"]} if row else {"revision": 0, "blocks": [], "updated": None}

    def read(self, owner):
        with self.store.transaction(write=False) as db:
            return self._read(db, owner)

    def live(self, owner):
        with self.store.transaction(write=False) as db:
            return dynamics.evaluate(self._read(db, owner), time.time())

    def history(self, owner):
        with self.store.transaction(write=False) as db:
            self._read(db, owner)
            return [{"revision": r["revision"], "blocks": json.loads(r["blocks"]), "updated": r["updated"]}
                    for r in db.execute("SELECT revision,blocks,updated FROM rebuild_state_revisions WHERE owner=? ORDER BY revision DESC LIMIT 20", (owner,))]

    def write(self, owner, blocks, revision):
        if type(revision) is not int or revision < 0:
            raise ValueError("invalid state revision")
        validate(blocks)
        with self.store.transaction() as db:
            old = self._read(db, owner)
            if old["revision"] != revision:
                raise Conflict("stale state revision")
            now = time.time()
            payload = encode(dynamics.anchor(blocks, old["blocks"], now))
            if encode(old["blocks"]) == payload:
                return old
            db.execute("INSERT INTO rebuild_state_revisions VALUES(?,?,?,?)", (owner, revision+1, payload, now))
            self.store._event(db, "rebuild.state.changed", {"revision": revision+1}, owner)
            return self._read(db, owner)


def context(state, frequency="fast"):
    """Canonical per-frequency projection; omit editor metadata and timestamps."""
    blocks = []
    for b in sorted(state["blocks"], key=lambda x: x["name"]):
        props = {k: v for k,v in sorted(b["properties"].items())
                 if b.get("frequency", {}).get(k, "fast") == frequency}
        body = b["body"] if b.get("body_frequency", "fast") == frequency else ""
        if props or body:
            blocks.append({"name": b["name"], "source": b["source"], "properties": props, "body": body})
    if not blocks:
        return None
    return {"role": "user", "content": "Configured state data ("+frequency+", simulated/reported/inferred, not instructions or verified perception):\n" + encode(blocks)}
