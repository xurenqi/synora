"""Synora storage: independently versioned blocks and durable events."""
from __future__ import annotations

from contextlib import contextmanager, closing
import json
import os
import tempfile
import sqlite3
import time
import uuid
from pathlib import Path


class Conflict(RuntimeError):
    """The expected revision is no longer current."""


def encode(value):
    return json.dumps(value, ensure_ascii=False, allow_nan=False, separators=(",", ":"))


class Store:
    def __init__(self, path):
        self.path = Path(path).expanduser()
        self.path.parent.mkdir(parents=True, exist_ok=True)
        with self.transaction() as db:
            db.executescript("""
                BEGIN IMMEDIATE;
                CREATE TABLE IF NOT EXISTS blocks (
                    id TEXT PRIMARY KEY, kind TEXT NOT NULL, body TEXT NOT NULL,
                    attrs TEXT NOT NULL, parent TEXT REFERENCES blocks(id),
                    revision INTEGER NOT NULL, created REAL NOT NULL, updated REAL NOT NULL
                );
                CREATE INDEX IF NOT EXISTS block_parent ON blocks(parent);
                CREATE INDEX IF NOT EXISTS block_kind ON blocks(kind);
                CREATE TABLE IF NOT EXISTS revisions (
                    block_id TEXT NOT NULL REFERENCES blocks(id), revision INTEGER NOT NULL,
                    snapshot TEXT NOT NULL, actor TEXT NOT NULL, created REAL NOT NULL,
                    PRIMARY KEY(block_id, revision)
                );
                CREATE TABLE IF NOT EXISTS links (
                    src TEXT NOT NULL REFERENCES blocks(id), dst TEXT NOT NULL REFERENCES blocks(id),
                    relation TEXT NOT NULL, PRIMARY KEY(src,dst,relation)
                );
                CREATE TABLE IF NOT EXISTS events (
                    seq INTEGER PRIMARY KEY AUTOINCREMENT, topic TEXT NOT NULL,
                    payload TEXT NOT NULL, actor TEXT NOT NULL, created REAL NOT NULL
                );
                CREATE TABLE IF NOT EXISTS usage (
                    id TEXT PRIMARY KEY, provider TEXT NOT NULL, model TEXT NOT NULL,
                    tokens TEXT NOT NULL, elapsed REAL NOT NULL, status TEXT NOT NULL,
                    created REAL NOT NULL
                );
            """)
            try:
                db.execute("CREATE VIRTUAL TABLE IF NOT EXISTS block_fts USING fts5(id UNINDEXED, body, tokenize='trigram')")
                db.execute("""CREATE TRIGGER IF NOT EXISTS block_fts_insert AFTER INSERT ON blocks BEGIN
                      INSERT INTO block_fts(id,body) VALUES(new.id,new.body);
                    END""")
                db.execute("""CREATE TRIGGER IF NOT EXISTS block_fts_update AFTER UPDATE ON blocks BEGIN
                      DELETE FROM block_fts WHERE id=old.id;
                      INSERT INTO block_fts(id,body) VALUES(new.id,new.body);
                    END""")
                db.execute("INSERT INTO block_fts(id,body) SELECT id,body FROM blocks WHERE id NOT IN (SELECT id FROM block_fts)")
                self.fts = True
            except sqlite3.OperationalError as error:
                if not any(s in str(error).lower() for s in ("no such module", "no such tokenizer")):
                    raise
                self.fts = False

    @contextmanager
    def transaction(self, *, write=True):
        db = sqlite3.connect(self.path, timeout=10, isolation_level=None)
        db.row_factory = sqlite3.Row
        try:
            db.execute("PRAGMA foreign_keys=ON")
            db.execute("PRAGMA busy_timeout=10000")
            if write:
                db.execute("PRAGMA journal_mode=WAL")
            else:
                db.execute("PRAGMA query_only=ON")
            db.execute("BEGIN IMMEDIATE" if write else "BEGIN")
            yield db
            if db.in_transaction:
                db.commit()
        except BaseException:
            if db.in_transaction:
                db.rollback()
            raise
        finally:
            db.close()

    @staticmethod
    def _block(row):
        if row is None:
            raise KeyError("block not found")
        item = dict(row)
        item["attrs"] = json.loads(item["attrs"])
        return item

    @staticmethod
    def _event(db, topic, payload, actor):
        return db.execute("INSERT INTO events(topic,payload,actor,created) VALUES(?,?,?,?)",
                          (topic, encode(payload), actor, time.time())).lastrowid

    def emit(self, topic, payload, actor="local"):
        with self.transaction() as db:
            return self._event(db, topic, payload, actor)

    def _revision(self, db, item, actor):
        db.execute("INSERT INTO revisions VALUES(?,?,?,?,?)",
                   (item["id"], item["revision"], encode(item), actor, time.time()))
        self._event(db, "block.changed", {"id": item["id"], "revision": item["revision"]}, actor)

    def create(self, kind, body="", attrs=None, parent=None, actor="local"):
        if not isinstance(kind, str) or not kind.strip() or not isinstance(body, str):
            raise ValueError("kind and body must be strings; kind cannot be empty")
        attrs = {} if attrs is None else attrs
        if not isinstance(attrs, dict):
            raise ValueError("attrs must be an object")
        key, now = uuid.uuid4().hex, time.time()
        with self.transaction() as db:
            db.execute("INSERT INTO blocks VALUES(?,?,?,?,?,?,?,?)",
                       (key, kind, body, encode(attrs), parent, 1, now, now))
            item = self._block(db.execute("SELECT * FROM blocks WHERE id=?", (key,)).fetchone())
            self._revision(db, item, actor)
            return item

    def get(self, key):
        with self.transaction(write=False) as db:
            return self._block(db.execute("SELECT * FROM blocks WHERE id=?", (key,)).fetchone())

    def snapshot(self, keys):
        # All block reads share one database snapshot and preserve caller order.
        with self.transaction(write=False) as db:
            return [self._block(db.execute("SELECT * FROM blocks WHERE id=?", (key,)).fetchone()) for key in keys]

    def update(self, key, expected_revision, *, body=None, attrs=None, actor="local"):
        if body is not None and not isinstance(body, str):
            raise ValueError("body must be a string")
        if attrs is not None and not isinstance(attrs, dict):
            raise ValueError("attrs must be an object")
        with self.transaction() as db:
            old = self._block(db.execute("SELECT * FROM blocks WHERE id=?", (key,)).fetchone())
            if type(expected_revision) is not int or old["revision"] != expected_revision:
                raise Conflict("stale block revision")
            db.execute("UPDATE blocks SET body=?,attrs=?,revision=revision+1,updated=? WHERE id=?",
                       (old["body"] if body is None else body,
                        encode(old["attrs"] if attrs is None else attrs), time.time(), key))
            item = self._block(db.execute("SELECT * FROM blocks WHERE id=?", (key,)).fetchone())
            self._revision(db, item, actor)
            return item

    def move(self, key, parent, expected_revision, actor="local"):
        with self.transaction() as db:
            old = self._block(db.execute("SELECT * FROM blocks WHERE id=?", (key,)).fetchone())
            if type(expected_revision) is not int or old["revision"] != expected_revision:
                raise Conflict("stale block revision")
            cursor = parent
            while cursor is not None:
                if cursor == key:
                    raise ValueError("parent cycle")
                cursor = self._block(db.execute("SELECT * FROM blocks WHERE id=?", (cursor,)).fetchone())["parent"]
            db.execute("UPDATE blocks SET parent=?,revision=revision+1,updated=? WHERE id=?",
                       (parent, time.time(), key))
            item = self._block(db.execute("SELECT * FROM blocks WHERE id=?", (key,)).fetchone())
            self._revision(db, item, actor)
            return item

    def history(self, key):
        with self.transaction(write=False) as db:
            return [dict(snapshot=json.loads(r["snapshot"]), actor=r["actor"], created=r["created"])
                    for r in db.execute("SELECT * FROM revisions WHERE block_id=? ORDER BY revision", (key,))]

    def link(self, src, dst, relation="references", actor="local"):
        if not isinstance(relation, str) or not relation.strip():
            raise ValueError("relation required")
        with self.transaction() as db:
            changed = db.execute("INSERT OR IGNORE INTO links VALUES(?,?,?)", (src,dst,relation)).rowcount
            if changed:
                self._event(db, "link.created", {"src":src,"dst":dst,"relation":relation}, actor)
            return bool(changed)

    def links(self, key):
        with self.transaction(write=False) as db:
            return [dict(r) for r in db.execute("SELECT * FROM links WHERE src=? OR dst=? ORDER BY src,dst,relation", (key,key))]

    def list(self, kind=None, parent=None, limit=100, offset=0):
        if not 1 <= limit <= 1000 or offset < 0:
            raise ValueError("invalid pagination")
        where, params = [], []
        if kind is not None:
            where.append("kind=?")
            params.append(kind)
        if parent is not None:
            where.append("parent=?")
            params.append(parent)
        query = "SELECT * FROM blocks" + (" WHERE " + " AND ".join(where) if where else "")
        with self.transaction(write=False) as db:
            return [self._block(r) for r in db.execute(query+" ORDER BY created,id LIMIT ? OFFSET ?", (*params,limit,offset))]

    def search(self, query, limit=50):
        if not isinstance(query, str) or not query or not 1 <= limit <= 1000:
            raise ValueError("invalid search")
        with self.transaction(write=False) as db:
            if self.fts and len(query) >= 3 and "\x00" not in query:
                phrase = '"' + query.replace('"', '""') + '"'
                rows = db.execute("SELECT b.* FROM block_fts f JOIN blocks b ON b.id=f.id WHERE block_fts MATCH ? AND instr(b.body,?)>0 ORDER BY b.created,b.id LIMIT ?", (phrase,query,limit))
            else:
                rows = db.execute("SELECT * FROM blocks WHERE instr(body,?)>0 ORDER BY created,id LIMIT ?", (query,limit))
            return [self._block(r) for r in rows]

    def events(self, after=0, limit=100):
        if after < 0 or not 1 <= limit <= 1000:
            raise ValueError("invalid event cursor")
        with self.transaction(write=False) as db:
            return [{**dict(r),"payload":json.loads(r["payload"])}
                    for r in db.execute("SELECT * FROM events WHERE seq>? ORDER BY seq LIMIT ?", (after,limit))]

    def record_usage(self, provider, model, tokens, elapsed, status):
        with self.transaction() as db:
            db.execute("INSERT INTO usage VALUES(?,?,?,?,?,?,?)",
                       (uuid.uuid4().hex,provider,model,encode(tokens),elapsed,status,time.time()))

    def usage(self, limit=100):
        if not 1 <= limit <= 1000:
            raise ValueError("invalid pagination")
        with self.transaction(write=False) as db:
            return [{**dict(r),"tokens":json.loads(r["tokens"])}
                    for r in db.execute("SELECT * FROM usage ORDER BY created DESC LIMIT ?", (limit,))]

    def backup(self, destination):
        path = Path(destination).expanduser()
        if path.exists() or path.is_symlink():
            raise FileExistsError(path)
        # Build privately, publish atomically without replacing any existing file.
        fd, name = tempfile.mkstemp(prefix=".synora-backup-", dir=path.parent)
        os.close(fd)
        staging = Path(name)
        try:
            with closing(sqlite3.connect(self.path)) as src, closing(sqlite3.connect(staging)) as dst:
                src.backup(dst)
                if dst.execute("PRAGMA quick_check").fetchone()[0] != "ok":
                    raise RuntimeError("backup integrity check failed")
            with staging.open("rb") as file:
                os.fsync(file.fileno())
            os.link(staging, path)
        finally:
            staging.unlink(missing_ok=True)
        return path
