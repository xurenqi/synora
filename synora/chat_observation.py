"""Explicit human-message observation intake for one authorized room and AI.

No scans, no automatic capture, no model-facing tool. The persisted message is
evidence that the speaker said something, never proof of the speaker's claims.
"""
from __future__ import annotations
import hashlib
import json
import re
import time
import uuid

from .observation_admission import ObservationAdmission
from .store import Conflict, encode

_SOURCE="synora.chat.human-statement"
_PREFIX="Human statement (not independently verified): "
_ID=re.compile(r"[0-9a-f]{32}")

_INTAKE_SCHEMA="""CREATE TABLE IF NOT EXISTS chat_observation_intake(
                message_seq INTEGER PRIMARY KEY, chat_event INTEGER UNIQUE NOT NULL,
                evidence_id TEXT UNIQUE NOT NULL REFERENCES blocks(id),
                evidence_event INTEGER UNIQUE NOT NULL REFERENCES events(seq),
                policy_hash TEXT NOT NULL, digest TEXT NOT NULL, expires REAL NOT NULL,
                status TEXT NOT NULL CHECK(status IN ('pending','admitted','expired','revoked','rejected')),
                feedback_seq INTEGER UNIQUE REFERENCES events(seq), principal TEXT,
                reason TEXT)"""

class ChatObservationQueue:
    def __init__(self,chat,worker,policy,*,choices=None):
        keys={"after_chat_event","room","human","target","principals","max_input_bytes",
              "max_output_tokens","ttl_seconds","max_pending","max_message_bytes"}
        if not isinstance(policy,dict) or set(policy)!=keys:
            raise ValueError("explicit chat observation policy required")
        self.worker=worker
        self._configure(chat,policy,choices=choices,store=worker.experiment.store,identity=worker.identity)
        self.admission=ObservationAdmission(worker,{"after_event":0,"sources":[_SOURCE],
            **{k:policy[k] for k in ("target","principals","max_input_bytes","max_output_tokens")}})
        self.policy_hash=hashlib.sha256(json.dumps({**policy,"identity":self.identity,
            "principals":sorted(policy["principals"])},sort_keys=True,ensure_ascii=False,
            allow_nan=False,separators=(",",":")).encode()).hexdigest()
        self._initialize_tables()
        worker.dynamic_authorize=self.authorize

    def _configure(self,chat,policy,*,choices,store,identity):
        self.chat=chat
        self.choices=choices
        self.store=store
        self.room,self.human=policy["room"],policy["human"]
        self.identity=identity
        if any(not isinstance(x,str) or not _ID.fullmatch(x) for x in (self.room,self.human,self.identity)):
            raise ValueError("exact room and speaker IDs required")
        for key,lo,hi in (("after_chat_event",0,2**63-1),("ttl_seconds",1,86400),
                          ("max_pending",1,64),("max_message_bytes",1,8192)):
            if type(policy[key]) is not int or not lo<=policy[key]<=hi:
                raise ValueError("invalid observation queue bound")
        self.after=policy["after_chat_event"]
        self.ttl=policy["ttl_seconds"]
        self.max_pending=policy["max_pending"]
        self.max_message_bytes=policy["max_message_bytes"]

    def _initialize_tables(self):
        with self.store.transaction() as db:
            db.execute(_INTAKE_SCHEMA)
            db.execute("""CREATE TABLE IF NOT EXISTS chat_cognition_resets(
                request_key TEXT PRIMARY KEY, target TEXT NOT NULL REFERENCES blocks(id),
                policy_hash TEXT NOT NULL, revision INTEGER NOT NULL,
                chat_boundary INTEGER NOT NULL, event_seq INTEGER UNIQUE NOT NULL REFERENCES events(seq),
                UNIQUE(target,revision))""")

    def _check_intake_mode(self,db):
        # Structured intake and legacy feedback must not consume each
        # other's durable observations. No schema migration required.
        structured=self.policy_hash.startswith("claim-v1:")
        marker=db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='structured_cutover_v1'").fetchone()
        if marker:
            transition=db.execute("SELECT * FROM structured_cutover_v1 WHERE singleton=1").fetchone()
            if transition is None or transition["status"] not in ("staged","rolled_back"):
                raise Conflict("invalid structured cutover receipt")
            if transition["status"]=="staged":
                if (not structured or self.admission.target!=transition["new_target"]
                    or (self.room,self.human,self.identity)!=(transition["room"],transition["human"],transition["identity"])
                    or self.after!=transition["boundary"] or self.choices is None
                    or self.choices.after!=self.after or getattr(self,"native_review",None) is None):
                    raise Conflict("staged structured cutover requires matching new intake")
            elif structured:
                raise Conflict("structured cutover was rolled back")
        if db.execute("""SELECT 1 FROM chat_observation_intake
            WHERE (substr(policy_hash,1,9)='claim-v1:')!=? LIMIT 1""",
            (int(structured),)).fetchone():
            raise Conflict("mixed observation intake modes refused")


    def _checkpoint(self,db):
        return db.execute("""SELECT * FROM chat_cognition_resets WHERE target=?
                             ORDER BY revision DESC LIMIT 1""",(self.admission.target,)).fetchone()

    def _boundary(self,db):
        reset=self._checkpoint(db)
        return max(self.after,reset["chat_boundary"]) if reset else self.after

    def reset(self,request_key):
        """Explicit trusted reset, never replays or erases historical evidence."""
        if self.choices is None or not isinstance(request_key,str) or not _ID.fullmatch(request_key):
            raise ValueError("explicit authorized reset key required")
        if not self.choices.available(self.room,self.human):
            raise PermissionError("private two-member room required")
        with self.store.transaction() as db:
            self._check_intake_mode(db)
            previous=db.execute("SELECT * FROM chat_cognition_resets WHERE request_key=?",(request_key,)).fetchone()
            if previous:
                if previous["target"]!=self.admission.target or previous["policy_hash"]!=self.policy_hash:
                    raise Conflict("reset key belongs to another scope")
                return self._reset_receipt(previous)
            if db.execute("""SELECT 1 FROM events e
                LEFT JOIN cognitive_experiments x ON x.event_seq=e.seq
                LEFT JOIN event_deliveries d ON d.seq=e.seq AND d.consumer='cognitive-feedback-v1'
                WHERE e.topic='cognition.feedback.requested'
                  AND (x.receipt IS NULL OR d.status IS NULL OR d.status!='done'
                    OR EXISTS(SELECT 1 FROM model_calls m WHERE m.event_seq=e.seq AND m.status!='done'))
                LIMIT 1""").fetchone():
                raise Conflict("unresolved feedback; reset refused")
            target=self.admission.target
            old=self.store._block(db.execute("SELECT * FROM blocks WHERE id=?",(target,)).fetchone())
            if old["kind"]!="state":
                raise Conflict("reset requires a state block")
            with self.chat.store.transaction(write=False) as public:
                self.choices._scope(public,self.room,self.human,self.identity)
                boundary=max(self.after,public.execute("SELECT coalesce(max(seq),0) FROM events").fetchone()[0])
            # The clean checkpoint, invalidation of pending intake and audit row
            # commit together. Old evidence and all call receipts stay unchanged.
            db.execute("UPDATE blocks SET body='',attrs='{}',revision=revision+1,updated=? WHERE id=?",
                       (time.time(),target))
            block=self.store._block(db.execute("SELECT * FROM blocks WHERE id=?",(target,)).fetchone())
            self.store._revision(db,block,"operator:cognition-reset")
            db.execute("""UPDATE chat_observation_intake SET status='revoked',reason='state_reset'
                WHERE status='pending' AND chat_event<=?""",(boundary,))
            event=self.store._event(db,"cognition.chat.reset",{"target":target,
                "revision":block["revision"],"chat_boundary":boundary,"policy_hash":self.policy_hash},"operator")
            db.execute("INSERT INTO chat_cognition_resets VALUES(?,?,?,?,?,?)",
                       (request_key,target,self.policy_hash,block["revision"],boundary,event))
            return self._reset_receipt(db.execute("SELECT * FROM chat_cognition_resets WHERE request_key=?",(request_key,)).fetchone())

    @staticmethod
    def _reset_receipt(row):
        return {"status":"reset","revision":row["revision"],"chat_boundary":row["chat_boundary"],
                "event_seq":row["event_seq"]}

    def _source(self,seq):
        if type(seq) is not int or seq<=self.after:
            return None,"historical_event"
        if self.choices is not None and not self.choices.source_allowed(seq):
            return None,"selection_revoked_or_missing"
        with self.chat.store.transaction(write=False) as db:
            event=db.execute("SELECT * FROM events WHERE seq=?",(seq,)).fetchone()
            if event is None or event["topic"]!="chat.message" or event["actor"]!=self.human:
                return None,"not_approved_human_message"
            data=json.loads(event["payload"])
            if (not isinstance(data,dict) or set(data)!={"room","message_seq","sender","target"}
                or data["room"]!=self.room or data["sender"]!=self.human or data["target"]!=self.identity
                or type(data["message_seq"]) is not int):
                return None,"outside_source_scope"
            msg=db.execute("""SELECT m.*,s.kind AS sender_kind,t.kind AS target_kind
                FROM chat_messages m JOIN chat_members s ON s.id=m.sender
                JOIN chat_members t ON t.id=m.target WHERE m.seq=?""",(data["message_seq"],)).fetchone()
            if (msg is None or msg["room"]!=self.room or msg["sender"]!=self.human
                or msg["target"]!=self.identity or msg["sender_kind"]!="human" or msg["target_kind"]!="ai"):
                return None,"source_mismatch"
            original=db.execute("""SELECT seq FROM events WHERE topic='chat.message'
                AND actor=? AND json_extract(payload,'$.message_seq')=? ORDER BY seq LIMIT 1""",
                (self.human,msg["seq"])).fetchone()
            if original is None or original["seq"]!=seq:
                return None,"not_original_chat_event"
            if not all(db.execute("SELECT 1 FROM chat_memberships WHERE room=? AND member=?",
                       (self.room,m)).fetchone() for m in (self.human,self.identity)):
                return None,"membership_revoked"
            now=time.time()
            if msg["created"]>now+5 or now>=msg["created"]+self.ttl:
                return None,"expired_source"
            if len(msg["body"].encode("utf-8"))>self.max_message_bytes:
                return None,"message_too_large"
            return dict(msg),None

    @staticmethod
    def _digest(msg):
        return hashlib.sha256(encode([msg[k] for k in
            ("seq","room","sender","target","body","created")]).encode()).hexdigest()

    @staticmethod
    def _receipt(row):
        return {"status":row["status"],"chat_event":row["chat_event"],
                "evidence_event":row["evidence_event"],"feedback_event":row["feedback_seq"],
                "principal":row["principal"],"reason":row["reason"]}

    def capture(self,seq):
        """Trusted caller explicitly selects one actual persisted human message."""
        if type(seq) is not int or seq<1:
            raise ValueError("positive chat event sequence required")
        with self.store.transaction() as db:
            self._check_intake_mode(db)
            old=db.execute("SELECT * FROM chat_observation_intake WHERE chat_event=?",(seq,)).fetchone()
            if old:
                if old["policy_hash"]!=self.policy_hash:
                    raise Conflict("intake policy changed")
                return self._receipt(old)
            if seq<=self._boundary(db):
                return {"status":"ignored","reason":"before_reset_boundary"}
            msg,reason=self._source(seq)
            if msg is None:
                return {"status":"ignored","reason":reason}
            # Do not replay late older events after a newer event was accepted.
            tail=db.execute("SELECT coalesce(max(chat_event),0) FROM chat_observation_intake").fetchone()[0]
            if seq<=tail:
                return {"status":"ignored","reason":"out_of_order_source"}
            if db.execute("SELECT count(*) FROM chat_observation_intake WHERE status='pending'").fetchone()[0]>=self.max_pending:
                return {"status":"deferred","reason":"intake_capacity"}
            key=uuid.uuid4().hex
            now=time.time()
            attrs={"source":_SOURCE,"evidence_type":"human_statement","chat_event":seq,
                   "message_seq":msg["seq"],"source_created":msg["created"]}
            db.execute("INSERT INTO blocks VALUES(?,?,?,?,?,?,?,?)",
                       (key,"evidence.observation",_PREFIX+msg["body"],encode(attrs),None,1,now,now))
            block=self.store._block(db.execute("SELECT * FROM blocks WHERE id=?",(key,)).fetchone())
            self.store._revision(db,block,"external:"+_SOURCE)
            ev=db.execute("SELECT last_insert_rowid()").fetchone()[0]
            db.execute("""INSERT INTO chat_observation_intake(message_seq,chat_event,evidence_id,evidence_event,
                policy_hash,digest,expires,status) VALUES(?,?,?,?,?,?,?,'pending')""",
                (msg["seq"],seq,key,ev,self.policy_hash,self._digest(msg),msg["created"]+self.ttl))
            return self._receipt(db.execute("SELECT * FROM chat_observation_intake WHERE chat_event=?",(seq,)).fetchone())

    def drain_one(self):
        """Persist one admission or terminal refusal; deferred work stays queued."""
        with self.store.transaction() as db:
            self._check_intake_mode(db)
            row=db.execute("SELECT * FROM chat_observation_intake WHERE status='pending' ORDER BY chat_event LIMIT 1").fetchone()
            if row is None:
                return None
            seq=row["chat_event"]
            reason=None
            if seq<=self._boundary(db):
                status,reason="revoked","state_reset"
            elif row["policy_hash"]!=self.policy_hash:
                status,reason="revoked","policy_changed"
            elif time.time()>=row["expires"]:
                status,reason="expired","expired_source"
            else:
                msg,reason=self._source(seq)
                if msg is None or self._digest(msg)!=row["digest"]:
                    status="expired" if reason=="expired_source" else "revoked"
                    reason=reason or "source_changed"
                elif self.choices is not None and self._state_for_scope(db) is None:
                    status,reason="revoked","state_scope_invalid"
                else:
                    db.execute("SAVEPOINT observation_admit")
                    try:
                        result=self.admission._admit(db,row["evidence_event"],dynamic_key=row["evidence_id"])
                    except ValueError:
                        db.execute("ROLLBACK TO observation_admit")
                        db.execute("RELEASE observation_admit")
                        status,reason="rejected","snapshot_budget"
                    else:
                        db.execute("RELEASE observation_admit")
                        if result["status"]=="deferred":
                            return None
                        if result["status"]=="admitted":
                            db.execute("""UPDATE chat_observation_intake SET status='admitted',
                                feedback_seq=?,principal=? WHERE chat_event=?""",
                                (result["feedback_event"],result["principal"],seq))
                            return self._receipt(db.execute("SELECT * FROM chat_observation_intake WHERE chat_event=?",(seq,)).fetchone())
                        status,reason="rejected",result.get("reason","admission_refused")
            db.execute("UPDATE chat_observation_intake SET status=?,reason=? WHERE chat_event=?",(status,reason,seq))
            return self._receipt(db.execute("SELECT * FROM chat_observation_intake WHERE chat_event=?",(seq,)).fetchone())

    def authorize(self,event):
        """Recheck the exact dynamically authorized read immediately before inference."""
        with self.store.transaction(write=False) as db:
            row=db.execute("SELECT * FROM chat_observation_intake WHERE feedback_seq=?",(event["seq"],)).fetchone()
            if (row is None or row["status"]!="admitted" or row["policy_hash"]!=self.policy_hash
                or row["chat_event"]<=self._boundary(db) or time.time()>=row["expires"]):
                return False
            if self.choices is not None and self._state_for_scope(db) is None:
                return False
            spec=event["payload"]["spec"]
            if (spec["principal"]!=row["principal"] or spec["principal"] not in self.admission.principals
                or spec["target"]!=self.admission.target or spec["keys"]!=[self.admission.target,row["evidence_id"]]):
                return False
            admission=db.execute("SELECT * FROM observation_admissions WHERE feedback_seq=?",(event["seq"],)).fetchone()
            if (admission is None or admission["evidence_id"]!=row["evidence_id"]
                or admission["source_seq"]!=row["evidence_event"] or admission["policy_hash"]!=self.admission.policy_hash
                or admission["principal"]!=row["principal"]):
                return False
            msg,_=self._source(row["chat_event"])
            if msg is None or self._digest(msg)!=row["digest"]:
                return False
            block=self.store._block(db.execute("SELECT * FROM blocks WHERE id=?",(row["evidence_id"],)).fetchone())
            return (block["revision"]==1 and block["kind"]=="evidence.observation"
                    and block["body"]==_PREFIX+msg["body"] and block["attrs"].get("source")==_SOURCE)

    def publish_outcomes(self):
        """Project terminal receipt metadata, never private content or proposed state."""
        if self.choices is None:return 0
        pending=self.choices.pending_outcomes()
        outcomes=[]
        with self.store.transaction(write=False) as db:
            for seq in pending:
                row=db.execute("""SELECT i.status,x.receipt,d.status AS delivery
                    FROM chat_observation_intake i
                    LEFT JOIN cognitive_experiments x ON x.event_seq=i.feedback_seq
                    LEFT JOIN event_deliveries d ON d.seq=i.feedback_seq AND d.consumer='cognitive-feedback-v1'
                    WHERE i.chat_event=? AND i.policy_hash=?""",(seq,self.policy_hash)).fetchone()
                if row is None:continue
                if row["status"] in ("expired","revoked","rejected"):
                    outcomes.append((seq,"rejected"))
                elif row["status"]=="admitted" and row["receipt"] and row["delivery"]=="done":
                    status=json.loads(row["receipt"])["status"]
                    outcomes.append((seq,status if status in ("applied","no_change") else "rejected"))
        for seq,outcome in outcomes:self.choices.publish_outcome(seq,outcome)
        return len(outcomes)

    def capture_selected(self):
        if self.choices is None:return None
        row=self.choices.next_selection()
        if row is None:return None
        receipt=self.capture(row["event_seq"])
        if receipt["status"]=="deferred":return None
        self.choices.mark(row["event_seq"],"captured" if receipt["status"] in ("pending","admitted") else "rejected")
        return receipt

    def _state_for_scope(self,db):
        """An initially empty target whose revisions all derive from this policy."""
        self._check_intake_mode(db)
        key=self.admission.target
        block=self.store._block(db.execute("SELECT * FROM blocks WHERE id=?",(key,)).fetchone())
        reset=self._checkpoint(db)
        if reset and reset["policy_hash"]!=self.policy_hash:return None
        base=reset["revision"] if reset else 1
        if base>block["revision"]:return None
        initial=db.execute("SELECT snapshot,actor FROM revisions WHERE block_id=? AND revision=?",(key,base)).fetchone()
        if initial is None:return None
        first=json.loads(initial["snapshot"])
        if reset and initial["actor"]!="operator:cognition-reset":return None
        if first["kind"]!="state" or first["body"] or first["attrs"]:
            return None
        if block["revision"]==base:return block
        rows=db.execute("""SELECT i.chat_event,i.policy_hash,x.receipt FROM chat_observation_intake i
            JOIN cognitive_experiments x ON x.event_seq=i.feedback_seq
            WHERE json_extract(x.receipt,'$.status')='applied'
              AND json_extract(x.receipt,'$.block')=?
              AND json_extract(x.receipt,'$.revision')>?""",(key,base)).fetchall()
        revisions=set()
        for row in rows:
            revision=json.loads(row["receipt"])["revision"]
            if (row["chat_event"]<=self._boundary(db) or row["policy_hash"]!=self.policy_hash or not self.choices.selected(row["chat_event"])
                or revision in revisions):
                return None
            revisions.add(revision)
        # Never inject a manual or unrelated policy's update, even if a later model overwrote it.
        if revisions!=set(range(base+1,block["revision"]+1)):
            return None
        return block

    def chat_context(self,db,room,human,target,message_seq):
        """Only the current state derived entirely from this approved room's selections."""
        if self.choices is None or not self.choices.context_allowed(room,human,target,message_seq):
            return None
        block=self._state_for_scope(db)
        if block is None or not block["body"] and not block["attrs"]:return None
        result={k:block[k] for k in ("id","kind","body","revision")}
        if len(encode(result).encode("utf-8"))>4096:
            return None
        return result
