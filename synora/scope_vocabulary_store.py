"""Experimental persistent vocabulary in the existing per-AI private Store.

Trusted operator adapter only, not a model tool. SQLite transactions bind
the head, immutable snapshots and audit events. A database head is a local
consistency pin, not protection against an attacker controlling the entire
database. Independent callers may also pin an expected head on read.
"""
import json
from .cognition import CognitiveSpaces
from .scope_vocabulary_history import VocabularyHistory
from .claim_proposal import _digest
from .store import Conflict,encode

ACTOR="operator:scope-vocabulary"
TOPIC="cognition.vocabulary.committed"
MAX_SNAPSHOT_BYTES=262144
MAX_HISTORY=1024

def _authorize(authorize):
    if not callable(authorize) or authorize() is not True:
        raise PermissionError("trusted vocabulary authorization required")

def _payload(snapshot):
    return {"identity":snapshot["scope"],"revision":snapshot["revision"],
            "parent_sha256":snapshot["parent_sha256"],"snapshot_sha256":_digest(snapshot)}

class VocabularyStore:
    def __init__(self,spaces,identity):
        if not isinstance(spaces,CognitiveSpaces):
            raise TypeError("private cognitive spaces required")
        self.identity=identity
        self.store=spaces._open(identity)

    @staticmethod
    def _tables(db):
        return {r[0] for r in db.execute("SELECT name FROM sqlite_master WHERE type='table' AND name IN ('scope_vocabulary_head_v1','scope_vocabulary_revisions_v1')")}

    @staticmethod
    def _schema(db):
        db.execute("""CREATE TABLE scope_vocabulary_head_v1(
            singleton INTEGER PRIMARY KEY CHECK(singleton=1), identity TEXT NOT NULL,
            revision INTEGER NOT NULL, genesis_sha256 TEXT NOT NULL, head_sha256 TEXT NOT NULL)""")
        db.execute("""CREATE TABLE scope_vocabulary_revisions_v1(
            revision INTEGER PRIMARY KEY, snapshot TEXT NOT NULL, sha256 TEXT NOT NULL UNIQUE,
            event_seq INTEGER NOT NULL UNIQUE REFERENCES events(seq))""")

    def _insert(self,db,snapshot):
        raw=encode(snapshot)
        if len(raw.encode("utf-8"))>MAX_SNAPSHOT_BYTES:
            raise ValueError("vocabulary snapshot exceeds budget")
        value=_payload(snapshot)
        event=self.store._event(db,TOPIC,value,ACTOR)
        db.execute("INSERT INTO scope_vocabulary_revisions_v1 VALUES(?,?,?,?)",
                   (snapshot["revision"],raw,value["snapshot_sha256"],event))
        return event

    def initialize(self,spec,genesis_sha256,*,approved,authorize):
        if approved is not True:raise PermissionError("explicit genesis approval required")
        with self.store.transaction() as db:
            _authorize(authorize)
            if self._tables(db):raise Conflict("vocabulary already exists or incomplete schema")
            h=VocabularyHistory(self.identity,spec)
            if h.head()!=genesis_sha256:raise Conflict("exact genesis approval required")
            _authorize(authorize)
            self._schema(db)
            event=self._insert(db,h.current())
            db.execute("INSERT INTO scope_vocabulary_head_v1 VALUES(1,?,?,?,?)",
                       (self.identity,1,h.head(),h.head()))
            return {"revision":1,"head_sha256":h.head(),"event":event}

    def _load(self,db):
        if len(self._tables(db))!=2:raise Conflict("explicit vocabulary initialization required")
        heads=db.execute("SELECT * FROM scope_vocabulary_head_v1").fetchall()
        if len(heads)!=1 or heads[0]["identity"]!=self.identity:
            raise Conflict("missing or foreign vocabulary head")
        head=heads[0]
        if not 1<=head["revision"]<=MAX_HISTORY:raise Conflict("invalid vocabulary head revision")
        rows=db.execute("""SELECT r.*,e.topic,e.actor,e.payload
             FROM scope_vocabulary_revisions_v1 r LEFT JOIN events e ON e.seq=r.event_seq
             ORDER BY r.revision LIMIT ?""",(MAX_HISTORY+1,)).fetchall()
        if len(rows)!=head["revision"]:raise Conflict("vocabulary revision count mismatch")
        history=[]
        for i,r in enumerate(rows,1):
            if len(r["snapshot"].encode("utf-8"))>MAX_SNAPSHOT_BYTES:
                raise Conflict("vocabulary snapshot exceeds budget")
            s=json.loads(r["snapshot"])
            if (r["revision"]!=i or s["revision"]!=i or _digest(s)!=r["sha256"]
                or r["actor"]!=ACTOR or r["topic"]!=TOPIC or json.loads(r["payload"])!=_payload(s)):
                raise Conflict("vocabulary snapshot or audit event mismatch")
            history.append(s)
        return VocabularyHistory.reopen(history,expected_scope=self.identity,
            expected_genesis_sha256=head["genesis_sha256"],expected_head_sha256=head["head_sha256"])

    def read(self,*,authorize,expected_head_sha256=None):
        with self.store.transaction(write=False) as db:
            _authorize(authorize)
            h=self._load(db)
            if expected_head_sha256 is not None and h.head()!=expected_head_sha256:
                raise Conflict("expected vocabulary head differs")
            return {"snapshot":h.current(),"head_sha256":h.head(),"history":h.export()}

    def preview(self,spec,*,reviewer,evidence,authorize):
        with self.store.transaction(write=False) as db:
            _authorize(authorize)
            return self._load(db).preview(spec,reviewer=reviewer,evidence=evidence)

    def commit(self,review,review_digest,*,approved,authorize):
        if approved is not True:raise PermissionError("explicit vocabulary approval required")
        with self.store.transaction() as db:
            _authorize(authorize)
            h=self._load(db);old=h.head()
            receipt=h.commit(review,review_digest,approved=approved,authorize=authorize)
            _authorize(authorize)
            snapshot=receipt["snapshot"];event=self._insert(db,snapshot)
            changed=db.execute("""UPDATE scope_vocabulary_head_v1
                SET revision=?,head_sha256=? WHERE singleton=1 AND identity=? AND head_sha256=?""",
                (snapshot["revision"],h.head(),self.identity,old)).rowcount
            if changed!=1:raise Conflict("stale vocabulary head")
            return {**receipt,"event":event}
