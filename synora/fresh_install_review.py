"""Review a new, inactive installation without granting permission to start it.

This is a local operator preflight, not an alternative StructuredHost entry.
It never creates a migration receipt, activates a worker, installs a grant,
opens a provider, reads credentials, or modifies either database. Run only
against an isolated, stopped fresh installation. Separate snapshots do not
establish a cross-database atomic state or a production authorization.
"""
from contextlib import closing
import json
import os
from pathlib import Path
import re
import sqlite3
import stat

from .claim_application import KIND, EMPTY
from .claim_proposal import _digest
from .scope_vocabulary_history import VocabularyHistory
from .store import Conflict

_BASE = {"blocks", "revisions", "links", "events", "usage", "sqlite_sequence"}
_FTS = {"block_fts", "block_fts_data", "block_fts_idx", "block_fts_content",
        "block_fts_docsize", "block_fts_config"}
_CHAT = {"chat_members", "chat_rooms", "chat_memberships", "chat_sessions",
         "chat_messages", "chat_reads", "chat_room_owners", "chat_invites"}
_VOCAB = {"scope_vocabulary_head_v1", "scope_vocabulary_revisions_v1"}


def _private(path, directory=False):
    info = path.lstat()
    kind = stat.S_ISDIR if directory else stat.S_ISREG
    if (not kind(info.st_mode) or info.st_uid != os.geteuid()
            or info.st_mode & 0o077 or (not directory and info.st_nlink != 1)):
        raise PermissionError("private operator-owned unlinked installation required")


def _open(path):
    _private(path)
    db = sqlite3.connect(path.as_uri() + "?mode=ro", uri=True)
    db.row_factory = sqlite3.Row
    db.execute("PRAGMA query_only=ON")
    db.execute("BEGIN")
    return db


def _tables(db, required):
    actual = {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table'")}
    if actual not in (required, required | _FTS):
        raise Conflict("unexpected installation schema")
    if db.execute("PRAGMA quick_check").fetchone()[0] != "ok":
        raise Conflict("installation database integrity check failed")


def _empty(db, names):
    for name in names:
        if db.execute("SELECT 1 FROM " + name + " LIMIT 1").fetchone():
            raise Conflict("installation is not pristine: " + name)


def _rows(db, query, parameters=()):
    return [tuple(row) for row in db.execute(query, parameters)]


def preview_fresh_install(root, *, human, identity, room, target,
                          expected_vocabulary_head, authorize):
    """Return a review-bound snapshot, never an approval or release receipt."""
    if not callable(authorize) or authorize() is not True:
        raise PermissionError("trusted local inspection required")
    if any(not isinstance(v, str) or not re.fullmatch(r"[0-9a-f]{32}", v)
           for v in (human, identity, room, target)) or human == identity:
        raise ValueError("explicit new installation scope required")
    if (not isinstance(expected_vocabulary_head, str)
            or not re.fullmatch(r"[0-9a-f]{64}", expected_vocabulary_head)):
        raise ValueError("independently pinned vocabulary head required")
    root = Path(root)
    if not root.is_absolute() or root.resolve(strict=True) != root:
        raise ValueError("resolved absolute installation root required")
    for p in (root, root / "private", root / "model-setup"):
        _private(p, directory=True)
    # Read only the non-secret owner identifier. No model setup or key file.
    owner = root / "model-setup" / "owner.id"
    _private(owner)
    if owner.stat().st_size > 64 or owner.read_text(encoding="ascii").strip() != human:
        raise Conflict("installation owner differs")
    if {p.name for p in (root / "model-setup").iterdir()} != {"owner.id"}:
        raise Conflict("model setup is not pristine")
    with closing(_open(root / "chat.db")) as db:
        _tables(db, _BASE | _CHAT)
        _empty(db, ("blocks", "revisions", "links", "usage", "events",
                    "chat_messages", "chat_sessions", "chat_reads", "chat_invites"))
        if (set(_rows(db, "SELECT id,kind FROM chat_members")) != {(human, "human"), (identity, "ai")}
                or _rows(db, "SELECT id FROM chat_rooms") != [(room,)]
                or set(_rows(db, "SELECT room,member FROM chat_memberships")) != {(room, human), (room, identity)}
                or _rows(db, "SELECT room,member FROM chat_room_owners") != [(room, human)]):
            raise Conflict("installation membership differs")
        public_scope = _rows(db, "SELECT id,name,kind FROM chat_members ORDER BY id")
        rooms = _rows(db, "SELECT id,name,created FROM chat_rooms")
    private = root / "private" / (identity + ".sqlite3")
    if any(p.name not in {private.name, private.name + "-wal", private.name + "-shm"}
           for p in private.parent.iterdir()):
        raise Conflict("unexpected private installation data")
    with closing(_open(private)) as db:
        _tables(db, _BASE | _VOCAB)
        _empty(db, ("links", "usage"))
        blocks = [dict(r) for r in db.execute("SELECT * FROM blocks LIMIT 2")]
        if len(blocks) != 1:
            raise Conflict("exactly one fresh cognition target required")
        block = blocks[0]
        block["attrs"] = json.loads(block["attrs"])
        if (block["id"], block["kind"], block["body"], block["parent"],
                block["revision"], block["attrs"]) != (target, KIND, "", None, 1, EMPTY):
            raise Conflict("initial cognition target differs")
        revisions = _rows(db, "SELECT block_id,revision,snapshot FROM revisions LIMIT 2")
        if len(revisions) != 1 or revisions[0][:2] != (target, 1) or json.loads(revisions[0][2]) != block:
            raise Conflict("initial cognition revision differs")
        history = VocabularyHistory(identity, {})
        expected = history.head()
        if expected != expected_vocabulary_head:
            raise Conflict("initial vocabulary pin differs")
        heads = _rows(db, "SELECT identity,revision,genesis_sha256,head_sha256 FROM scope_vocabulary_head_v1")
        rows = _rows(db, "SELECT revision,snapshot,sha256,event_seq FROM scope_vocabulary_revisions_v1 LIMIT 2")
        if (heads != [(identity, 1, expected, expected)] or len(rows) != 1
                or rows[0][0] != 1 or json.loads(rows[0][1]) != history.current()
                or rows[0][2] != expected):
            raise Conflict("initial vocabulary record differs")
        events = _rows(db, "SELECT seq,topic,payload,actor FROM events ORDER BY seq LIMIT 3")
        if (len(events) != 2 or events[0][1] != "block.changed"
                or json.loads(events[0][2]) != {"id": target, "revision": 1}
                or events[0][3] != "model:fresh-base"
                or events[1][0] != rows[0][3]
                or events[1][1] != "cognition.vocabulary.committed"
                or events[1][3] != "operator:scope-vocabulary"
                or json.loads(events[1][2]) != {"identity": identity, "revision": 1,
                    "parent_sha256": None, "snapshot_sha256": expected}):
            raise Conflict("initial audit events differ")
    if authorize() is not True:
        raise PermissionError("installation inspection authorization revoked")
    snapshot = {"contract": "fresh-install-review-v1", "root": str(root),
                "human": human, "identity": identity, "room": room, "target": target,
                "public_scope_sha256": _digest([public_scope, rooms]),
                "initial_target_sha256": _digest(block),
                "vocabulary_head_sha256": expected,
                "chat_boundary": 0, "state": "review_only",
                "release_authorized": False}
    return {**snapshot, "review_digest": _digest(snapshot)}
