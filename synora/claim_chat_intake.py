"""Opt-in structured claim intake candidate.

Reuse the original durable chat observation queue and claim application
receipts. No provider or worker is scheduled here. A trusted reviewer must
explicitly preview and approve an edit. Legacy and claim intake modes cannot
share queued observations. No production configuration entry point.
"""
import json
import time
from .chat_observation import ChatObservationQueue,_SOURCE,_PREFIX
from .chat_choices import ChatChoices
from .claim_application import ClaimApplication
from .claim_proposal import _digest
from .claim_native_application import NativeApplication,SLOT
from .claim_vocabulary_review import VocabularyNativeReview
from .scope_vocabulary_store import VocabularyStore
from .store import Conflict,encode

class ClaimChatIntake(ChatObservationQueue):
    def __init__(self,chat,spaces,policy,*,choices,vocabulary=None,prompt_variant="v1"):
        keys={"after_chat_event","room","human","target","max_input_bytes",
              "ttl_seconds","max_pending","max_message_bytes"}
        if not isinstance(policy,dict) or set(policy)!=keys:
            raise ValueError("explicit structured intake policy required")
        if (not isinstance(choices,ChatChoices) or choices.chat is not chat
            or spaces._chat.store.path.resolve()!=chat.store.path.resolve()
            or (policy["room"],policy["human"])!=(choices.room,choices.human)):
            raise PermissionError("matching private chat consent required")
        if type(policy["max_input_bytes"]) is not int or not 1<=policy["max_input_bytes"]<=32768:
            raise ValueError("bounded claim input required")
        self.app=ClaimApplication(spaces,choices.identity,target=policy["target"],
                                  sources=[_SOURCE],after_event=0)
        self.worker=None
        self.admission=self.app
        self._configure(chat,policy,choices=choices,store=self.app.store,identity=choices.identity)
        self.input_bytes=policy["max_input_bytes"]
        self.native=None;self.native_review=None
        material={"policy":policy,"choices":choices.policy_hash,"application":self.app.policy}
        if vocabulary is not None:
            if not isinstance(vocabulary,VocabularyStore) or vocabulary.identity!=self.identity:
                raise PermissionError("matching vocabulary required")
            self.native=NativeApplication(self.app,prompt_variant=prompt_variant)
            self.native_review=VocabularyNativeReview(self.native,vocabulary)
            material["native_review"]={"prompt_variant":prompt_variant}
        elif prompt_variant!="v1":
            raise ValueError("native mode required")
        self.policy_hash="claim-v1:"+_digest(material)
        self._initialize_tables()
        with self.store.transaction(write=False) as db:
            self._check_intake_mode(db)
            self._state(db)
            if self.native_review is not None:self.native_review.vocabulary._load(db)

    def _check_intake_mode(self,db):
        super()._check_intake_mode(db)
        if db.execute("SELECT 1 FROM chat_observation_intake WHERE policy_hash!=? LIMIT 1",
                      (self.policy_hash,)).fetchone():
            raise Conflict("structured intake policy changed; explicit migration required")

    def _source(self,seq):
        msg,reason=super()._source(seq)
        if msg is None:return msg,reason
        # Automatic selection must correspond to the published original reply
        # decision. Reopening without the configured autonomy object cannot
        # turn an automatic selection into a manual grant.
        with self.chat.store.transaction(write=False) as db:
            if db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name='chat_autonomy_choices'").fetchone() is None:
                return msg,None
            auto=db.execute("SELECT * FROM chat_autonomy_choices WHERE event_seq=?",(seq,)).fetchone()
            if auto is not None:
                if self.choices.autonomy is None or not self.choices.autonomy._allowed(db,seq):
                    return None,"autonomy_authorization_missing"
                bound=db.execute("""SELECT a.message_seq,a.policy_hash,a.generation,a.decision,
                      d.detail,d.message_seq AS decided_message,d.policy_hash AS decision_policy,
                      r.reply_seq,m.reply_to,m.sender,m.room,r.target
                    FROM chat_autonomy_requests a
                    JOIN chat_cognition_decisions d ON d.event_seq=a.event_seq
                    JOIN chat_routes r ON r.event_seq=a.event_seq
                    JOIN chat_messages m ON m.seq=r.reply_seq
                    WHERE a.event_seq=?""",(seq,)).fetchone()
                if (bound is None or auto["policy_hash"]!=self.choices.policy_hash
                    or bound["policy_hash"]!=auto["policy_hash"]
                    or bound["decision_policy"]!=auto["policy_hash"]
                    or bound["generation"]!=auto["generation"] or bound["decision"]!=1
                    or bound["detail"]!="yes" or bound["message_seq"]!=msg["seq"]
                    or bound["decided_message"]!=msg["seq"] or bound["reply_to"]!=msg["seq"]
                    or bound["sender"]!=self.identity or bound["target"]!=self.identity
                    or bound["room"]!=self.room):
                    return None,"reply_decision_mismatch"
        return msg,None

    def _state(self,db):
        block=self.app._state(db)
        # All applied revisions must be attributable to this queue, including
        # the policy and source. An external seed is deliberately not imported.
        rows=db.execute("""SELECT a.source_seq,a.policy,a.receipt,i.policy_hash,i.status,i.chat_event
            FROM claim_applications_v1 a
            LEFT JOIN chat_observation_intake i ON i.evidence_event=a.source_seq
            WHERE a.target=? AND json_extract(a.receipt,'$.status')='applied'""",
            (self.app.target,)).fetchall()
        revisions=set()
        for row in rows:
            rev=json.loads(row["receipt"])["revision"]
            if (row["policy"]!=self.app.policy or row["policy_hash"]!=self.policy_hash
                or row["status"]!="admitted" or row["chat_event"]<=self.after
                or not self.choices.selected(row["chat_event"]) or rev in revisions):
                raise Conflict("untracked or revoked claim provenance")
            revisions.add(rev)
        if revisions!=set(range(2,block["revision"]+1)):
            raise Conflict("claim revision provenance incomplete")
        return block

    def _valid(self,db,row):
        if (row["policy_hash"]!=self.policy_hash or row["chat_event"]<=self.after
            or row["status"] not in ("pending","admitted") or row["feedback_seq"] is not None
            or row["principal"] is not None):
            return "revoked","source_scope_invalid"
        if time.time()>=row["expires"]:return "expired","expired_source"
        msg,reason=self._source(row["chat_event"])
        if msg is None or self._digest(msg)!=row["digest"]:
            return ("expired" if reason=="expired_source" else "revoked"),reason or "source_changed"
        try:b,_=self.app._evidence(db,row["evidence_event"])
        except (PermissionError,Conflict,KeyError):return "revoked","evidence_changed"
        attrs=b["attrs"]
        if (b["id"]!=row["evidence_id"] or msg["seq"]!=row["message_seq"]
            or b["body"]!=_PREFIX+msg["body"] or attrs.get("chat_event")!=row["chat_event"]
            or attrs.get("message_seq")!=msg["seq"] or attrs.get("source_created")!=msg["created"]):
            return "revoked","evidence_changed"
        return None,None

    def _active(self,db):
        return db.execute("""SELECT i.* FROM chat_observation_intake i
            LEFT JOIN claim_applications_v1 a ON a.source_seq=i.evidence_event
            WHERE i.status='admitted' AND i.policy_hash=? AND a.receipt IS NULL
            ORDER BY i.chat_event LIMIT 1""",(self.policy_hash,)).fetchone()

    def _refuse(self,db,row,status,reason):
        if row["status"]=="admitted":
            a=self.app._row(db,row["evidence_event"])
            if a["receipt"] is not None:raise Conflict("terminal claim cannot be revoked by intake")
            self.app._finish(db,a,None,{"status":"revoked","revision":a["base_revision"]})
        db.execute("UPDATE chat_observation_intake SET status=?,reason=? WHERE chat_event=?",
                   (status,reason,row["chat_event"]))
        return self._receipt(db.execute("SELECT * FROM chat_observation_intake WHERE chat_event=?",
                                        (row["chat_event"],)).fetchone())

    def drain_one(self):
        """Admit at most one source in order; wait for explicit terminal review."""
        with self.store.transaction() as db:
            self._check_intake_mode(db)
            row=self._active(db)
            if row is not None:
                status,reason=self._valid(db,row)
                if status:return self._refuse(db,row,status,reason)
                self._state(db)
                return None
            row=db.execute("SELECT * FROM chat_observation_intake WHERE status='pending' ORDER BY chat_event LIMIT 1").fetchone()
            if row is None:return None
            status,reason=self._valid(db,row)
            if status:return self._refuse(db,row,status,reason)
            self._state(db)
            db.execute("SAVEPOINT claim_intake")
            try:
                self.app._admit(db,row["evidence_event"],authorize=lambda:self._valid(db,row)==(None,None))
                a=self.app._row(db,row["evidence_event"])
                if a["receipt"] is not None:raise Conflict("unexpected terminal admission")
                if len(encode(self.app._input(db,a)[2]).encode("utf-8"))>self.input_bytes:
                    raise ValueError("claim intake budget")
                if self._valid(db,row)!=(None,None):raise PermissionError("source revoked")
            except ValueError:
                db.execute("ROLLBACK TO claim_intake");db.execute("RELEASE claim_intake")
                return self._refuse(db,row,"rejected","snapshot_budget")
            else:
                db.execute("RELEASE claim_intake")
                db.execute("UPDATE chat_observation_intake SET status='admitted' WHERE chat_event=?",(row["chat_event"],))
                return self._receipt(db.execute("SELECT * FROM chat_observation_intake WHERE chat_event=?",
                                                (row["chat_event"],)).fetchone())

    def _review_row(self,db,chat_event):
        self._check_intake_mode(db)
        row=db.execute("SELECT * FROM chat_observation_intake WHERE chat_event=?",(chat_event,)).fetchone()
        if row is None or row["status"]!="admitted" or self._valid(db,row)!=(None,None):
            raise PermissionError("authorized admitted original source required")
        self._state(db)
        a=self.app._row(db,row["evidence_event"])
        return row,a

    def next_review(self):
        with self.store.transaction(write=False) as db:
            self._check_intake_mode(db)
            row=self._active(db)
            if row is None:return None
            row,a=self._review_row(db,row["chat_event"])
            return {"chat_event":row["chat_event"],"source_event":row["evidence_event"],
                    "admission_event":a["admission_seq"],"input":self.app._input(db,a)[2]}

    def preview(self,chat_event,text):
        if self.native is not None:raise PermissionError("native review required")
        with self.store.transaction(write=False) as db:
            row,a=self._review_row(db,chat_event)
            if a["receipt"] is not None:raise Conflict("review already terminal")
            return self.app._preview(db,a,text)

    def apply(self,chat_event,text,review_digest,*,approved):
        if self.native is not None:raise PermissionError("native review required")
        if approved is not True:raise PermissionError("explicit review required")
        with self.store.transaction() as db:
            row,a=self._review_row(db,chat_event)
            return self.app._apply(db,row["evidence_event"],text,review_digest,
                                   authorize=lambda:self._valid(db,row)==(None,None))

    def _native_row(self,db,chat_event):
        if self.native is None:raise PermissionError("explicit native mode required")
        return self._review_row(db,chat_event)

    def native_status(self,chat_event):
        """Bounded metadata, no inference or automatic retry."""
        with self.store.transaction(write=False) as db:
            row,a=self._native_row(db,chat_event)
            call=db.execute("""SELECT status,model,result FROM model_calls
                WHERE event_seq=? AND provider=? AND slot=?""",
                (a["admission_seq"],self.native.binding.name,SLOT)).fetchone()
            if call is not None and call["model"]!=self.native.binding.model:
                raise Conflict("native model mismatch")
            return {"chat_event":chat_event,"source_event":row["evidence_event"],
                    "admission_event":a["admission_seq"],
                    "call_status":call["status"] if call else "not_started",
                    "proposal_status":json.loads(json.loads(call["result"])["text"])["status"]
                        if call and call["status"]=="done" else None,
                    "terminal":json.loads(a["receipt"])["status"] if a["receipt"] else None}

    def infer_native(self,chat_event,complete,*,authorize):
        """One trusted transport invocation, exact source binding, no implicit grant."""
        if not callable(authorize) or authorize() is not True:
            raise PermissionError("explicit model grant required")
        with self.store.transaction(write=False) as db:
            row,a=self._native_row(db,chat_event)
            source=row["evidence_event"];admission=a["admission_seq"]
        def allowed():
            if authorize() is not True:return False
            try:
                with self.store.transaction(write=False) as db:
                    r,x=self._native_row(db,chat_event)
                    return (r["evidence_event"]==source and x["admission_seq"]==admission
                            and x["receipt"] is None)
            except (PermissionError,Conflict,KeyError):return False
        return self.native.infer(source,complete,authorize=allowed)

    def preview_native(self,chat_event):
        with self.store.transaction(write=False) as db:
            row,a=self._native_row(db,chat_event)
            _,binding,p,review,digest=self.native_review._review(db,a)
            if self._valid(db,row)!=(None,None):raise PermissionError("review revoked")
            return {**p,"native_call":binding,"vocabulary_review":review,
                    "vocabulary_review_digest":digest}

    def apply_native(self,chat_event,review_digest,*,approved):
        if approved is not True:raise PermissionError("explicit semantic approval required")
        with self.store.transaction() as db:
            row,a=self._native_row(db,chat_event)
            return self.native_review._apply(db,row["evidence_event"],review_digest,
                authorize=lambda:self._valid(db,row)==(None,None))

    def discard_native(self,chat_event,*,approved):
        """Explicitly abandon a review without erasing or retrying model calls."""
        if approved is not True:raise PermissionError("explicit discard required")
        with self.store.transaction() as db:
            row,a=self._native_row(db,chat_event)
            if a["receipt"] is not None:raise Conflict("review already terminal")
            call=db.execute("""SELECT status FROM model_calls WHERE event_seq=? AND provider=? AND slot=?""",
                (a["admission_seq"],self.native.binding.name,SLOT)).fetchone()
            if call is not None and call["status"]=="pending":
                raise Conflict("pending call requires separate reconciliation")
            return self._refuse(db,row,"rejected","review_discarded")

    def publish_outcomes(self):
        pending=self.choices.pending_outcomes();out=[]
        with self.store.transaction(write=False) as db:
            self._check_intake_mode(db)
            for seq in pending:
                row=db.execute("""SELECT i.status,a.receipt FROM chat_observation_intake i
                    LEFT JOIN claim_applications_v1 a ON a.source_seq=i.evidence_event
                    WHERE i.chat_event=? AND i.policy_hash=?""",(seq,self.policy_hash)).fetchone()
                if row is None:continue
                if row["status"] in ("revoked","expired","rejected"):out.append((seq,"rejected"))
                elif row["status"]=="admitted" and row["receipt"] is not None:
                    status=json.loads(row["receipt"])["status"]
                    out.append((seq,status if status in ("applied","no_change") else "rejected"))
        for seq,status in out:self.choices.publish_outcome(seq,status)
        return len(out)

    def reset(self,request_key):raise PermissionError("structured reset not implemented")
    def authorize(self,event):return False
    def chat_context(self,*args,**kwargs):return None
