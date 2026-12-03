"""One fixed continuation of the admitted synthetic E2E chat task.

Only an existing approved credential-owner native transport may invoke
run_once. No listener, credentials, provider changes, semantic approval
or claim application. The original paid reply is never resent.
"""
from pathlib import Path
import json
from evals.e2e_chat_intake_once import load_plan,build,Provider,MESSAGE
from evals.context_request_trial import read
from synora.claim_proposal import _digest
from synora.claim_native_probe import _save
from synora.claim_native_application import SLOT
from synora.chat_observation import _PREFIX
from synora.calls import call_fingerprint
from synora.shared_model_gateway import grant_active
from synora.store import Conflict

ROOT=Path("/home/ubuntu/synora-e2e-reply.UJrZTI/trial")
PLAN="ab90e81a95cf458e18635812a1fd4155da3b1714c40afcf269adbef00916db40"
REPLY="cced10559b921b3d27fc4a8c1966860347e564b105a95e971fda39e78ee2750a"
GRANT=Path("/etc/synora-model-access/e2e-native-"+PLAN)
MODEL="deepseek-flash"

def validate(root=ROOT):
    p=load_plan(root,PLAN)
    r=read(root/"result.json");n=read(root/"native-plan.json")
    if _digest(r)!=REPLY or _digest(n)!=r["native_plan_sha256"] or r["intake"]!="admitted":
        raise Conflict("original reply or native plan changed")
    _,q,_,_,_=build(root,p["meta"],Provider(None,None,1))
    with q.store.transaction(write=False) as db:
        if q.app._state(db)["revision"]!=1:raise Conflict("unexpected state revision")
        row,a=q._native_row(db,p["event"])
        if a["receipt"] is not None:raise Conflict("source terminal")
        _,request,identity=q.native._request(db,a)
        if (q.app._input(db,a)[2]["observation"]!=_PREFIX+MESSAGE
            or n["source_event"]!=row["evidence_event"]
            or n["admission_event"]!=a["admission_seq"]
            or n["request"]!=request
            or n["fingerprint"]!=call_fingerprint(q.native.binding,identity)):
            raise Conflict("original native request changed")
        calls=db.execute("SELECT slot,status,count(*) FROM model_calls GROUP BY slot,status").fetchall()
        if [tuple(x) for x in calls]!=[("room-reply","done",1)]:
            raise Conflict("original reply or native call boundary changed")
        if request["max_tokens"]!=512:raise Conflict("native budget changed")
    return p,n,q

def run_once(root,grant,complete,*,model):
    root=Path(root);grant=Path(grant)
    if root!=ROOT or grant!=GRANT or model!=MODEL or not callable(complete) or not grant_active(grant):
        raise PermissionError("exact independently authorized native continuation required")
    if (root/"native-started.json").exists() or (root/"native-result.json").exists():
        raise Conflict("native continuation already attempted")
    p,n,q=validate(root)
    _save(root/"native-started.json",{"plan":PLAN,"native_plan":_digest(n),"fingerprint":n["fingerprint"]})
    count=0
    def fixed(request):
        nonlocal count
        if count or request!=n["request"] or not grant_active(grant):
            raise PermissionError("fixed native request only")
        count+=1
        return complete(request)
    status=q.infer_native(p["event"],fixed,authorize=lambda:grant_active(grant))
    result={"plan":PLAN,"native_plan":_digest(n),"calls":count,"inference":status,"applied":False}
    _save(root/"native-result.json",result)
    return status["status"]

def preflight():
    p,n,q=validate()
    assert not grant_active(GRANT)
    assert not (ROOT/"native-started.json").exists() and not (ROOT/"native-result.json").exists()
    try:run_once(ROOT,GRANT,lambda _:None,model=MODEL)
    except PermissionError:pass
    else:raise AssertionError("no grant accepted")
    assert q.native_status(p["event"])["call_status"]=="not_started"
    print("ORIGINAL_SOURCE_VALID",True,"NATIVE_PLAN",_digest(n),"NO_GRANT_REJECTED",True,"NATIVE_CALLS",0)

if __name__=="__main__":preflight()
