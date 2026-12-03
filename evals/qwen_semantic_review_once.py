"""One-shot Qwen semantic review experiment via the existing role client.

Only fixed synthetic requests may be used. No gateway/listener, no model
configuration changes, no stored credential extraction, no cognition writes.
Explicit separate root-managed grant plus one-shot started receipts.
"""
import hashlib
import json
from pathlib import Path
import sys
from urllib.error import HTTPError
from synora.claim_native_probe import _save
from synora.claim_proposal import _digest
from synora.local_model_probe import _private_dir
from synora.shared_model_gateway import grant_active
from synora.decision_envelope import _usage
from synora.vocabulary_semantic_review import decode_json
from evals.vocabulary_semantic_review_holdout import plan,cases,references

WORK=Path("/home/ubuntu/synora-semantic-qwen.SVSYxG")
ROOT=WORK/"real-review"
PLAN="d7d51a261df102cb8b570c4b70947724edf1e361b47455fea63baaf0be7343aa"
REF="0dbc1763d47e28cddf1fb45bc2d80810992c0a485fb936ded8ff9292c9720eee"
GRANT=Path("/etc/synora-model-access/semantic-review-"+PLAN)
CLIENT=Path("/opt/mio-yuexi/reme")
FILES={"model_roles.py":"a66ea465c6f4d41b7a2e96ac35c3328ef24852fd3c6a37b51d6aecfeb1fde721",
       "model_role_settings.py":"50af00e7030160d2056dd4a71bc92bd9524bfb0274102158ca8ed1b13df6239c"}
MODEL="qwen3.7-flash"
def read(p):return json.loads(p.read_text())
def manifest():
    p=plan()
    assert _digest(p)==PLAN and read(WORK/"execution-plan.json")==p
    assert _digest(references())==REF and read(WORK/"review-reference.json")==references()
    assert len(p["requests"])==6
    return {"plan_sha256":PLAN,"model":MODEL,"max_calls":6,
            "requests":[{k:x[k] for k in ("id","request_sha256","candidate_sha256")} for x in p["requests"]]}
def check_client():
    for name,sha in FILES.items():
        assert hashlib.sha256((CLIENT/name).read_bytes()).hexdigest()==sha
    sys.path.insert(0,str(CLIENT))
    from model_roles import response_for
    from model_role_settings import public
    from synora.qwen_gateway import client
    return client(public,response_for)

def run_once(complete):
    if not grant_active(GRANT):raise PermissionError("explicit semantic experiment grant required")
    _private_dir(ROOT)
    m=manifest()
    if read(ROOT/"manifest.json")!=m:raise ValueError("manifest changed")
    if any(ROOT.glob("*-started.json")) or any(ROOT.glob("*-result.json")):
        raise FileExistsError("experiment already used")
    _save(ROOT/"batch-started.json",m)
    results=[]
    lookup={c["id"]:c for c in cases()}
    for req in plan()["requests"]:
        if not grant_active(GRANT):break
        i=req["id"];ident={k:req[k] for k in ("id","request_sha256","candidate_sha256")}
        assert _digest(req["request"])==req["request_sha256"]
        _save(ROOT/(i+"-started.json"),ident)
        if not grant_active(GRANT):result={"status":"revoked_before_call"}
        else:
            try:
                raw=complete(req["request"])
                c=lookup[i]
                value=decode_json(raw,c["data"],c["candidate"],
                    expected_request_sha256=req["request_sha256"],
                    expected_candidate_sha256=req["candidate_sha256"])
                result={"status":"provider_returned","review":value,"usage":_usage(raw)}
            except HTTPError as e:
                result={"status":"http_error","http_status":e.code}
            except Exception:
                # Do not persist arbitrary provider diagnostics or raw text.
                result={"status":"transport_or_decode_uncertain"}
        _save(ROOT/(i+"-result.json"),{**ident,**result,"production_write":False})
        results.append({"id":i,"status":result["status"]})
        if result["status"]!="provider_returned":break
    _save(ROOT/"batch-result.json",{"plan_sha256":PLAN,"results":results,"production_write":False})
def stage():
    assert not grant_active(GRANT)
    ROOT.mkdir(mode=0o700,exist_ok=False)
    _save(ROOT/"manifest.json",manifest())
    calls=[]
    try:run_once(lambda p:calls.append(p))
    except PermissionError:pass
    else:raise AssertionError("no grant accepted")
    assert not calls
    assert callable(check_client())
    print("MANIFEST",_digest(manifest()),"NO_GRANT_REJECTED",True,"CALLS",len(calls))
if __name__=="__main__":
    if sys.argv[1:]==["stage"]:stage()
    elif sys.argv[1:]==["run"]:
        if not grant_active(GRANT):raise PermissionError("explicit semantic experiment grant required")
        run_once(check_client())
    else:raise ValueError("fixed stage or run required")
