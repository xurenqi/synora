"""Explicit owner review of one current structured cognition proposal.

No inference, credential access, queue scheduling or automatic approval.
A trusted host supplies an independent live review authorization callback.
"""
import json
import re
from .claim_chat_intake import ClaimChatIntake
from .claim_native_application import SLOT
from .claim_proposal import _digest
from .store import Conflict


class CognitionReview:
    def __init__(self, queue, *, authorize):
        if not isinstance(queue,ClaimChatIntake) or queue.native_review is None or not callable(authorize):
            raise PermissionError("explicit structured review host required")
        self.queue=queue
        self.authorize=authorize

    def allowed(self, identity):
        q=self.queue
        return (isinstance(identity,dict) and identity.get("kind")=="human"
                and identity.get("id")==q.human
                and self.authorize() is True
                and q.choices.available(q.room,q.human))

    def _check(self,identity):
        if not self.allowed(identity):
            raise PermissionError("owner review denied")

    def _view(self,db,identity):
        self._check(identity)
        q=self.queue
        q._check_intake_mode(db)
        row=q._active(db)
        if row is None:
            return {"state":"idle"}
        event=row["chat_event"]
        row,a=q._native_row(db,event)
        call=db.execute("""SELECT * FROM model_calls WHERE event_seq=? AND provider=? AND slot=?""",
                        (a["admission_seq"],q.native.binding.name,SLOT)).fetchone()
        if call is None:
            return {"state":"not_started","chat_event":event}
        if call["model"]!=q.native.binding.model:
            raise Conflict("native binding changed")
        if call["status"]!="done":
            return {"state":"reconciliation_required","chat_event":event}
        value=json.loads(call["result"])
        status=json.loads(value["text"])["status"]
        if status not in ("preview","no_change"):
            # An invalid result may be explicitly rejected, not repaired or resent.
            digest=_digest({"event":event,"admission":a["admission_seq"],"call":value,
                            "policy":q.policy_hash,"status":status})
            result={"state":"invalid","chat_event":event,"review_digest":digest,
                    "can_approve":False,"can_reject":True}
        else:
            _,_,p,review,digest=q.native_review._review(db,a)
            _,visible,data=q.app._input(db,a)
            known={r["record"]:r for r in visible}
            edits=[]
            for e in p["proposal"]["proposal"].get("edits",[]):
                if e["op"]=="add":
                    edits.append({"op":"add","claim":e["claim"]})
                elif e["op"]=="close":
                    old=known[e["record"]]
                    edits.append({"op":"close","at":e["at"],"claim":{
                        k:old[k] for k in ("key","topic","text","epistemic","conditions","from","until")}})
                else:
                    raise Conflict("unknown reviewed edit")
            result={"state":"review","chat_event":event,
                    "source":data["observation"],"base_revision":p["base_revision"],
                    "revision":p["revision"],"edits":edits,
                    "signals":review["risk"]["signals"],"hard_blocks":review["hard_blocks"],
                    "review_digest":digest,"can_approve":not review["hard_blocks"],
                    "can_reject":True,"semantic_quality":"not_evaluated"}
        self._check(identity)
        if q._valid(db,row)!=(None,None):
            raise PermissionError("review source revoked")
        return result

    def view(self,identity):
        with self.queue.store.transaction(write=False) as db:
            return self._view(db,identity)

    def decide(self,identity,body):
        self._check(identity)
        if (not isinstance(body,dict) or set(body)!={"chat_event","review_digest","decision"}
            or type(body["chat_event"]) is not int or body["chat_event"]<=0
            or not isinstance(body["review_digest"],str) or not re.fullmatch(r"[0-9a-f]{64}",body["review_digest"])
            or body["decision"] not in ("approve","reject")):
            raise ValueError("explicit exact review decision required")
        q=self.queue
        with q.store.transaction() as db:
            current=self._view(db,identity)
            if (current.get("chat_event")!=body["chat_event"]
                or current.get("review_digest")!=body["review_digest"]):
                raise Conflict("review changed; refresh")
            row,a=q._native_row(db,body["chat_event"])
            def allowed():
                return self.allowed(identity) and q._valid(db,row)==(None,None)
            if not allowed():
                raise PermissionError("review authorization ended")
            if body["decision"]=="approve":
                if current.get("can_approve") is not True:
                    raise Conflict("proposal cannot be approved")
                result=q.native_review._apply(db,row["evidence_event"],
                                              body["review_digest"],authorize=allowed)
                return {"state":result["status"],"chat_event":body["chat_event"]}
            if current.get("can_reject") is not True:
                raise Conflict("proposal cannot be rejected")
            q._refuse(db,row,"rejected","review_discarded")
            return {"state":"rejected","chat_event":body["chat_event"]}
