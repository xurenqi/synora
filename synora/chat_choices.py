"""Authenticated chat choices. Only metadata is stored in the shared database."""
from __future__ import annotations
import json
import hashlib
from .store import Conflict

class ChatChoices:
    def __init__(self,chat,policy,identity,*,admit=None):
        self.chat=chat
        self.admit=admit
        self.autonomy=None
        self.store=chat.store
        self.room,self.human,self.identity=policy["room"],policy["human"],identity
        self.after=policy["after_chat_event"]
        self.policy_hash=hashlib.sha256(json.dumps({**policy,"identity":identity,"principals":sorted(policy["principals"])},sort_keys=True,ensure_ascii=False,allow_nan=False,separators=(",",":")).encode()).hexdigest()
        with self.store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS chat_cognition_choices(
                message_seq INTEGER PRIMARY KEY REFERENCES chat_messages(seq),
                event_seq INTEGER UNIQUE NOT NULL REFERENCES events(seq),
                policy_hash TEXT NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('selected','captured','revoked','rejected')))""")
            db.execute("""CREATE TABLE IF NOT EXISTS chat_cognition_context(
                message_seq INTEGER PRIMARY KEY REFERENCES chat_messages(seq), policy_hash TEXT NOT NULL)""")

        with self.store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS chat_cognition_decisions(
                event_seq INTEGER PRIMARY KEY REFERENCES events(seq),
                message_seq INTEGER UNIQUE NOT NULL REFERENCES chat_messages(seq),
                policy_hash TEXT NOT NULL,
                detail TEXT NOT NULL CHECK(detail IN ('yes','no','missing','invalid','legacy_unknown')))""")
            db.execute("""CREATE TABLE IF NOT EXISTS chat_cognition_outcomes(
                event_seq INTEGER PRIMARY KEY REFERENCES chat_cognition_choices(event_seq),
                policy_hash TEXT NOT NULL,
                outcome TEXT NOT NULL CHECK(outcome IN ('applied','no_change','rejected')))""")

    def pending_outcomes(self):
        """Bounded metadata reconciliation; never admit or replay model calls."""
        with self.store.transaction(write=False) as db:
            return [r[0] for r in db.execute("""SELECT c.event_seq FROM chat_cognition_choices c
                LEFT JOIN chat_cognition_outcomes o ON o.event_seq=c.event_seq
                WHERE c.policy_hash=? AND c.status='captured' AND o.event_seq IS NULL
                ORDER BY c.event_seq LIMIT 16""",(self.policy_hash,))]

    def publish_outcome(self,seq,outcome):
        if outcome not in ("applied","no_change","rejected"):
            raise ValueError("invalid terminal outcome")
        with self.store.transaction() as db:
            # Revocation wins; only publish metadata from a captured matching source.
            db.execute("""INSERT OR IGNORE INTO chat_cognition_outcomes
                SELECT event_seq,policy_hash,? FROM chat_cognition_choices
                WHERE event_seq=? AND policy_hash=? AND status='captured'""",
                (outcome,seq,self.policy_hash))

    def statuses(self,room,human):
        """Only the authorized human in the current exact private room sees status."""
        with self.store.transaction(write=False) as db:
            self._scope(db,room,human,self.identity)
            rows=db.execute("""SELECT m.seq,d.detail,c.status,o.outcome
                FROM chat_messages m
                LEFT JOIN chat_cognition_decisions d ON d.message_seq=m.seq AND d.policy_hash=?
                LEFT JOIN chat_cognition_choices c ON c.message_seq=m.seq AND c.policy_hash=?
                LEFT JOIN chat_cognition_outcomes o ON o.event_seq=c.event_seq AND o.policy_hash=?
                WHERE m.room=? AND m.sender=? AND m.target=?
                ORDER BY m.seq DESC LIMIT 100""",
                (self.policy_hash,self.policy_hash,self.policy_hash,room,human,self.identity)).fetchall()
            out=[]
            for seq,detail,stage,outcome in rows:
                if detail is None and stage is None:continue
                if stage=="captured" and outcome is not None:stage=outcome
                out.append({"message_seq":seq,"decision":detail,"stage":stage})
            return out

    def _scope(self,db,room,human,target):
        # A response is visible to the room, so do not use private state in groups.
        if (room,human,target)!=(self.room,self.human,self.identity):
            raise PermissionError("outside cognition scope")
        members={r[0] for r in db.execute("SELECT member FROM chat_memberships WHERE room=?",(room,))}
        if members!={human,target}:
            raise PermissionError("private two-member room required")

    def available(self,room,human):
        with self.store.transaction(write=False) as db:
            try:self._scope(db,room,human,self.identity)
            except PermissionError:return False
            return True

    def select(self,room,human,message_seq,*,revoke=False):
        if type(message_seq) is not int or message_seq<1 or type(revoke) is not bool:
            raise ValueError("invalid message choice")
        with self.store.transaction() as db:
            msg=db.execute("SELECT * FROM chat_messages WHERE seq=?",(message_seq,)).fetchone()
            if msg is None or msg["room"]!=room or msg["sender"]!=human or human!=self.human or msg["target"]!=self.identity:
                raise PermissionError("only own addressed messages can be selected")
            old=db.execute("SELECT * FROM chat_cognition_choices WHERE message_seq=?",(message_seq,)).fetchone()
            if revoke:
                if old is None:
                    if self.autonomy is not None and self.autonomy.revoke_unselected(db,msg):
                        return {"status":"revoked"}
                    return {"status":"not_selected"}
                db.execute("UPDATE chat_cognition_choices SET status='revoked' WHERE message_seq=?",(message_seq,))
                return {"status":"revoked"}
            self._scope(db,room,human,msg["target"])
            if self.admit is not None:self.admit(db,self.identity,self.policy_hash)
            if old:
                if old["policy_hash"]!=self.policy_hash:raise Conflict("choice belongs to another policy")
                return {"status":old["status"]}
            event=db.execute("""SELECT seq FROM events WHERE topic='chat.message' AND actor=?
                AND json_extract(payload,'$.message_seq')=? ORDER BY seq LIMIT 1""",(human,message_seq)).fetchone()
            if event is None or event[0]<=self.after:
                raise PermissionError("historical message")
            db.execute("INSERT INTO chat_cognition_choices VALUES(?,?,?,'selected')",(message_seq,event[0],self.policy_hash))
            return {"status":"selected"}

    def next_selection(self):
        with self.store.transaction(write=False) as db:
            row=db.execute("""SELECT c.* FROM chat_cognition_choices c JOIN chat_messages m ON m.seq=c.message_seq
                WHERE c.status='selected' AND c.policy_hash=? AND m.room=? AND m.sender=? AND m.target=? ORDER BY c.event_seq LIMIT 1""",
                (self.policy_hash,self.room,self.human,self.identity)).fetchone()
            return dict(row) if row else None

    def mark(self,seq,status):
        if status not in ("captured","rejected"):raise ValueError("invalid choice result")
        with self.store.transaction() as db:
            db.execute("UPDATE chat_cognition_choices SET status=? WHERE event_seq=? AND status='selected'",(status,seq))

    def selected(self,seq):
        with self.store.transaction(write=False) as db:
            row=db.execute("SELECT status FROM chat_cognition_choices WHERE event_seq=? AND policy_hash=?",(seq,self.policy_hash)).fetchone()
            return row is not None and row[0] in ("selected","captured") and self.available(self.room,self.human)

    def record_context(self,db,room,human,target,message_seq,replay):
        if replay:
            row=db.execute("SELECT policy_hash FROM chat_cognition_context WHERE message_seq=?",(message_seq,)).fetchone()
            if row is None or row[0]!=self.policy_hash:
                raise Conflict("request reused with changed context choice")
            return
        self._scope(db,room,human,target)
        if self.admit is not None:self.admit(db,target,self.policy_hash)
        db.execute("INSERT INTO chat_cognition_context VALUES(?,?)",(message_seq,self.policy_hash))

    def source_allowed(self,seq):
        return self.selected(seq) and (self.autonomy is None or self.autonomy.source_allowed(seq))

    def context_allowed(self,room,human,target,message_seq):
        if self.autonomy is not None and self.autonomy.context_allowed(room,human,target,message_seq):
            return True
        with self.store.transaction(write=False) as db:
            try:self._scope(db,room,human,target)
            except PermissionError:return False
            return db.execute("""SELECT 1 FROM chat_cognition_context c JOIN chat_messages m ON m.seq=c.message_seq
                WHERE c.message_seq=? AND c.policy_hash=? AND m.room=? AND m.sender=? AND m.target=?""",(message_seq,self.policy_hash,room,human,target)).fetchone() is not None
