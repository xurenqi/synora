"""One fixed synthetic native-contract acceptance probe in the credential owner.

No caller-supplied messages or tools, no listener, no writes to cognition.
The operator must supply a separate root-managed empty grant. A durable
started receipt is consumed before transport; unknown effects never resend.
"""
from __future__ import annotations
import ast
import hashlib
import json
import os
from pathlib import Path
from urllib.error import HTTPError
from .claim_native_contract import request_payload,decode_result,CONTRACT
from .shared_model_gateway import grant_active
from .local_model_probe import _private_dir

HOST_SHA256="78ad4043549fd8e6b81b270f8eacb65e94e5466517637e0d3582e74b79f83f55"
CASE_ID="N01"
def fixture():
    return {"id":CASE_ID,"at":"2026-11-21T10:00:00+08:00",
        "message":"以后巡检表默认用电子版，需要手写签名的巡检表仍用纸质版。这次先给我一份纸质样例。",
        "claims":[{"record":"s1","key":"inspection-format","topic":"inspection",
            "text":"巡检表默认用纸质版。","epistemic":"stated","conditions":{},
            "from":"2026-11-20T10:00:00+08:00","until":None,
            "origin":"synthetic_reviewed_seed","closed_by":None}]}

def _save(path,value):
    raw=json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False).encode()
    fd=os.open(path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
    with os.fdopen(fd,"wb") as f:
        f.write(raw);f.flush();os.fsync(f.fileno())
    d=os.open(path.parent,os.O_RDONLY|os.O_DIRECTORY)
    try:os.fsync(d)
    finally:os.close(d)

def run_once(root,grant,complete,*,model):
    """Only trusted host code invokes this. Transport owns its credential."""
    root=Path(root);_private_dir(root)
    if model!="deepseek-flash" or not callable(complete) or not grant_active(grant):
        raise PermissionError("explicit scoped probe authorization required")
    case=fixture();payload=request_payload(case)
    identity={"contract":CONTRACT,"case":CASE_ID,"model":model,
              "request_sha256":hashlib.sha256(json.dumps(payload,sort_keys=True,
                 ensure_ascii=False,separators=(",",":")).encode()).hexdigest()}
    if (root/"result.json").exists():raise FileExistsError("probe already completed")
    _save(root/"started.json",identity)
    if not grant_active(grant):
        result={"status":"revoked_before_call"}
    else:
        try:
            raw=complete(payload)
            # Source event is deliberately absent: this probe evaluates only
            # transport acceptance and detached effects, not persisted lineage.
            result={"status":"provider_returned","preview":decode_result(raw,case,None)}
        except HTTPError as e:
            # No provider error body, header, URL or credential is persisted.
            result={"status":"http_error","http_status":e.code}
        except Exception:
            result={"status":"transport_or_decode_uncertain"}
    _save(root/"result.json",{**identity,**result,"production_write":False})
    return result["status"]

def prepare_host(source,*,release,root,grant,expected_sha=HOST_SHA256):
    """Generate a maintenance-only copy. Original host and gateway untouched.

    Exact reviewed host is required. Only the final main body is replaced.
    Its existing credential reference and api function are reused, never
    evaluated by this generator. No network calls occur during preparation.
    """
    if hashlib.sha256(source.encode()).hexdigest()!=expected_sha:
        raise ValueError("host source hash changed")
    if not all(Path(p).is_absolute() for p in (release,root,grant)):
        raise ValueError("absolute trusted paths required")
    tree=ast.parse(source)
    main=[n for n in tree.body if isinstance(n,ast.If) and ast.unparse(n.test)=="__name__ == '__main__'"]
    if len(main)!=1:raise ValueError("unexpected main entry")
    main=main[0]
    fn=[x for x in ast.walk(main) if isinstance(x,ast.FunctionDef) and x.name=="_synora_envelope_complete"]
    models=[x for x in ast.walk(main) if isinstance(x,ast.Assign) and
       len(x.targets)==1 and isinstance(x.targets[0],ast.Name) and x.targets[0].id=="_synora_model"]
    if len(fn)!=1 or len(models)!=1:raise ValueError("existing strict callback required")
    call=fn[0].body[-1]
    if not isinstance(call,ast.Return) or not isinstance(call.value,ast.Call):raise ValueError("unexpected callback")
    call=call.value
    if (not isinstance(call.func,ast.Name) or call.func.id!="api" or len(call.args)!=4 or call.keywords
        or ast.dump(call.args[0])!=ast.dump(ast.Constant("https://api.deepseek.com/beta/chat/completions"))
        or ast.dump(call.args[2])!=ast.dump(ast.Constant("POST"))
        or not isinstance(call.args[1],ast.Subscript)
        or any(isinstance(n,ast.Call) for n in ast.walk(call.args[1]))):
        raise ValueError("existing credential owner call changed")
    model=models[0].value
    if not isinstance(model,ast.Subscript) or any(isinstance(n,ast.Call) for n in ast.walk(model)):
        raise ValueError("existing model reference changed")
    body=[
      "import sys as _probe_sys",
      "_probe_sys.path.insert(0, "+repr(str(release))+")",
      "from synora.claim_native_probe import run_once as _probe_once",
      "_probe_model = "+ast.unparse(model),
      "def _probe_complete(request):",
      "    payload = {'model': _probe_model, 'messages': request['messages'], 'stream': False, 'max_tokens': request['max_tokens'], 'thinking': {'type':'disabled'}, 'temperature': request['temperature'], 'tools': request['tools'], 'tool_choice': request['tool_choice']}",
      "    return api('https://api.deepseek.com/beta/chat/completions', "+ast.unparse(call.args[1])+", 'POST', payload)",
      "_probe_once("+repr(str(root))+", "+repr(str(grant))+", _probe_complete, model=_probe_model)",
    ]
    # Retain the exact main condition, not its HTTP startup or task init.
    lines=source.splitlines(keepends=True)
    lines[main.lineno:main.end_lineno]=["    "+line+"\n" for line in body]
    candidate="".join(lines);compile(candidate,"<native-claim-probe-host>","exec")
    check=ast.parse(candidate)
    before=[ast.dump(n) for n in tree.body if n is not main]
    after=[ast.dump(n) for n in check.body if not(isinstance(n,ast.If) and ast.unparse(n.test)=="__name__ == '__main__'")]
    if before!=after:raise ValueError("non-main source changed")
    return candidate
