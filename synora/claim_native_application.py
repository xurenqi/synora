"""Trusted isolated native-inference to claim application bridge.

One existing CallLedger admission per persisted observation; no model tool
registration, provider credential access, scheduler or automatic application.
The injected synchronous transport must send the fixed request exactly once.
"""
from __future__ import annotations
import json
import time
from .calls import CallLedger,call_fingerprint
from .claim_application import ClaimApplication
from .claim_native_contract import CONTRACT,request_payload,decode_result
from .claim_proposal import _digest
from .runtime import Reply
from .store import Conflict,encode

SLOT="claim-native-application-v1"
class Binding:
    name="deepseek"
    model="deepseek-flash"
    endpoint="https://api.deepseek.com/beta/chat/completions"
    max_tokens=512
    envelope_contract=CONTRACT

def _case(data):
    return {"at":data["at"],"message":data["observation"],"claims":data["claims"]}

class NativeApplication:
    def __init__(self,application,*,prompt_variant="v1"):
        if not isinstance(application,ClaimApplication):
            raise TypeError("trusted claim application required")
        if prompt_variant not in ("v1","scope-v2"):
            raise ValueError("unknown native prompt variant")
        self.prompt_variant=prompt_variant
        self.app=application
        self.store=application.store
        self.ledger=CallLedger(self.store)
        self.binding=Binding()

    def _request(self,db,row):
        if row["receipt"] is not None:raise Conflict("admission already terminal")
        _,visible,data=self.app._input(db,row)
        # Local preview needs the real historical closure metadata. The fixed
        # request builder still exports only the seven claim fields and record ID.
        case={**_case(data),"claims":visible}
        payload=request_payload(case,prompt_variant=self.prompt_variant)
        # The entire fixed payload (including schema) enters the existing
        # fingerprint as data. Nothing beyond payload is sent to transport.
        identity={"payload":payload,"input_sha256":_digest(data),
                  "policy":row["policy"],"source_event":row["source_seq"],
                  "admission_event":row["admission_seq"],
                  "base_hash":row["base_hash"],"evidence_hash":row["evidence_hash"]}
        return case,payload,identity

    def infer(self,seq,complete,*,authorize):
        if not callable(complete) or authorize() is not True:
            raise PermissionError("explicit inference authorization required")
        with self.store.transaction(write=False) as db:
            row=self.app._row(db,seq)
            case,payload,identity=self._request(db,row)
            event=row["admission_seq"]
        ticket,cached=self.ledger.begin(event,self.binding,SLOT,identity)
        if ticket is None:
            return {"status":"cached","admission_event":event}
        start=time.monotonic()
        try:
            # Recheck exact scope and base after reserving the one call.
            with self.store.transaction(write=False) as db:
                row=self.app._row(db,seq)
                _,_,now=self._request(db,row)
                if now!=identity:raise Conflict("request changed before call")
                if authorize() is not True:raise PermissionError("inference revoked")
        except Exception:
            self.ledger.finish(event,self.binding,SLOT,ticket,
                elapsed=time.monotonic()-start)
            raise
        try:
            raw=complete(payload)
        except Exception:
            self.ledger.finish(event,self.binding,SLOT,ticket,
                elapsed=time.monotonic()-start)
            return {"status":"uncertain","admission_event":event}
        # Persist only the validated native result and allowlisted usage.
        # Any completed malformed response is terminal, never retried.
        try:
            decoded=decode_result(raw,case,seq)
            value={"status":decoded["status"],"proposal":None}
            if decoded["status"] in ("preview","no_change"):
                p=decoded["proposal"]
                value["proposal"]={"edits":p["edits"],"nonpersistent":p["nonpersistent"]}
            reply=Reply(encode(value),decoded["usage"])
        except Exception:
            reply=Reply(encode({"status":"invalid_proposal","proposal":None}),{})
        self.ledger.finish(event,self.binding,SLOT,ticket,reply=reply,
                           elapsed=time.monotonic()-start)
        return {"status":"done","admission_event":event,
                "proposal_status":json.loads(reply.text)["status"]}

    def _result(self,db,row):
        call=db.execute("""SELECT * FROM model_calls
            WHERE event_seq=? AND provider=? AND slot=?""",
            (row["admission_seq"],self.binding.name,SLOT)).fetchone()
        if call is None or call["status"]!="done" or call["model"]!=self.binding.model:
            raise Conflict("completed bound native call required")
        value=json.loads(call["result"])
        response=json.loads(value["text"])
        if response["status"] not in ("preview","no_change") or response["proposal"] is None:
            raise Conflict("invalid native proposal cannot apply")
        text=encode(response["proposal"])
        binding={"event":row["admission_seq"],"provider":self.binding.name,
                 "model":self.binding.model,"slot":SLOT,"contract":CONTRACT,
                 "request_fingerprint":call["fingerprint"],"result_sha256":_digest(value)}
        return text,binding

    def _review(self,db,row):
        text,binding=self._result(db,row)
        _,_,identity=self._request(db,row)
        if call_fingerprint(self.binding,identity)!=binding["request_fingerprint"]:
            raise Conflict("native request does not match admitted snapshot")
        p=self.app._preview(db,row,text)
        digest=_digest({"preview":p["review_digest"],"native_call":binding})
        return text,binding,p,digest

    def preview(self,seq,*,authorize):
        with self.store.transaction(write=False) as db:
            if authorize() is not True:raise PermissionError("review denied")
            row=self.app._row(db,seq)
            _,binding,p,digest=self._review(db,row)
            return {**p,"native_call":binding,"native_review_digest":digest}

    def apply(self,seq,review_digest,*,approved,authorize):
        if approved is not True:raise PermissionError("explicit review required")
        with self.store.transaction() as db:
            if authorize() is not True:raise PermissionError("apply denied")
            row=self.app._row(db,seq)
            if row["receipt"] is not None:
                text,binding=self._result(db,row)
                receipt=json.loads(row["receipt"])
                # Retried approved native commit must bind the original review
                # and immutable call result, not a new proposal or manual receipt.
                prior=receipt.get("native_call")
                if not isinstance(prior,dict) or prior.get("native_review_digest")!=review_digest:
                    raise Conflict("terminal native review differs")
                if prior!={**binding,"native_review_digest":review_digest,
                            "application_review_digest":prior.get("application_review_digest")}:
                    raise Conflict("terminal native call differs")
                return self.app._apply(db,seq,text,prior["application_review_digest"],
                                       authorize=authorize,native_call=prior)
            text,binding,p,digest=self._review(db,row)
            if digest!=review_digest:raise Conflict("exact native preview required")
            bound={**binding,"native_review_digest":digest,
                   "application_review_digest":p["review_digest"]}
            return self.app._apply(db,seq,text,p["review_digest"],authorize=authorize,native_call=bound)
