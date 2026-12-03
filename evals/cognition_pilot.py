"""Paired synthetic feedback-proposal pilot. No CLI network client.

One explicitly injected provider, at most eight calls, independent fixtures.
The two arms receive the same observation and pre-state meanings. Their
representation and prompt differ deliberately. This evaluates feedback
proposals, not end-to-end autonomous remember decisions or retrieval.
"""
from __future__ import annotations
from copy import deepcopy
from datetime import timedelta
import hashlib
import json
import os
from pathlib import Path

from evals.cognition_review import validate, fingerprint
from synora.claim_proposal import PROMPT, parse
from synora.claim_view import _claim, _date, _edit_batch
from synora.cognitive_experiment import PROPOSAL_PROMPT_V2, _unique_object
from synora.observation_admission import _GOAL
from synora.runtime import Runtime
from synora.calls import normalize_usage
from synora.store import Store, Conflict, encode

SUITE_SHA="696a816d1e67fc05770b8b220d19fc726080fd71fb95afb66491a8fcd18a1e29"
PILOT=("Q02","Q03","Q05","Q07")
MAX_CALLS=8
MAX_TOKENS=512
# Human mapping of PRE-STATE keys/topics only, never answers or future edits.
KEYS={"Q02":[("explanation-order","circuits")],
      "Q03":[("explanation-order","circuits"),("exercise-answer","practice")],
      "Q05":[("language","programming")],"Q07":[]}

def seeds(case):
    mapping=KEYS[case["id"]]
    if len(mapping)!=len(case["state"]):raise ValueError("pre-state mapping differs")
    # Exact time of these earlier statements is unknown. Synthetic lower
    # boundary is an explicit fixture convention, not real provenance.
    start=(_date(case["at"])-timedelta(days=1)).isoformat()
    return [{**_claim({"key":key,"topic":topic,"text":s["text"],
              "epistemic":s["status"],"conditions":{},"from":start,"until":None}),
             "record":s["id"],"origin":"synthetic_reviewed_seed","closed_by":None}
            for s,(key,topic) in zip(case["state"],mapping)]

def plan(suite):
    validate(suite)
    if fingerprint(suite)!=SUITE_SHA:raise ValueError("exact pilot suite required")
    index={c["id"]:c for c in suite["cases"]}
    rows=[]
    for i,k in enumerate(PILOT):
        c=index[k]
        rows.append({"id":k,"at":c["at"],"message":c["message"],
            "state":deepcopy(c["state"]),"claims":seeds(c),
            "arms":["whole","claims"] if i%2==0 else ["claims","whole"]})
    return {"suite_sha256":SUITE_SHA,"max_calls":MAX_CALLS,
            "max_output_tokens_per_call":MAX_TOKENS,"cases":rows,
            "scope":"synthetic_feedback_proposal_only"}

def _write(path,value):
    # New run files only. Atomic publication after durable write.
    tmp=path.with_suffix(path.suffix+".tmp")
    with tmp.open("x",encoding="utf-8") as f:
        f.write(encode(value)+"\n");f.flush();os.fsync(f.fileno())
    os.replace(tmp,path)

def _whole(text,before):
    if len(text.encode("utf-8"))>16384:raise ValueError("proposal too large")
    p=json.loads(text,object_pairs_hook=_unique_object)
    if not isinstance(p,dict):raise ValueError("invalid proposal")
    if set(p)=={"no_change"} and p["no_change"] is True:
        return "no_change",deepcopy(before),p
    if set(p)!={"body","attrs"} or not isinstance(p["body"],str) or not isinstance(p["attrs"],dict):
        raise ValueError("invalid whole-state fields")
    encode(p)
    return "preview",p,p

def _claims(text,case,event):
    before=case["claims"]
    p=parse(text,observed_at=case["at"],records=before)
    if p.get("no_change") is True:return "no_change",deepcopy(before),p
    # The real isolated event is a supplied observation, not an applied
    # feedback receipt. The proposed records remain explicitly unreviewed.
    origin={"origin":"unreviewed_synthetic_proposal","observation_event":event}
    after,_=_edit_batch(before,p["edits"],prefix="p",provenance=origin,
                        closure_provenance=origin)
    return "preview",after,p

async def run(suite,root,provider,*,run_id,allow_model_calls=False):
    """Fresh private run, once per arm. Abort on transport uncertainty.

    The caller owns explicit provider authorization and transport choice.
    No production paths/config/credentials are read by this module.
    A new directory must be provided; no implicit resume, retry or resend.
    """
    return await _run_plan(plan(suite),root,provider,run_id=run_id,
                           allow_model_calls=allow_model_calls,claim_prompts={"claims":PROMPT})

async def _run_plan(p,root,provider,*,run_id,allow_model_calls,claim_prompts,claim_previews=None):
    """Internal fixed-plan execution; public runners own the plan."""
    claim_previews={} if claim_previews is None else claim_previews
    if not isinstance(claim_previews,dict) or any(k not in claim_prompts or not callable(v) for k,v in claim_previews.items()):
        raise ValueError("explicit preview decoder required")
    max_calls=p["max_calls"]
    if (type(max_calls) is not int or not 1<=max_calls<=MAX_CALLS
        or sum(len(c["arms"]) for c in p["cases"])!=max_calls
        or p["max_output_tokens_per_call"]!=MAX_TOKENS
        or any(len(c["arms"])!=2 or len(set(c["arms"]))!=2 or
               any(a!="whole" and a not in claim_prompts for a in c["arms"])
               for c in p["cases"])):
        raise ValueError("fixed bounded paired plan required")
    if allow_model_calls is not True:raise PermissionError("explicit model call allowance required")
    if not isinstance(run_id,str) or not run_id.strip() or len(run_id)>128:
        raise ValueError("explicit run identity required")
    if (type(getattr(provider,"max_tokens",None)) is not int or provider.max_tokens!=MAX_TOKENS
        or getattr(provider,"structured",False) is not False or hasattr(provider,"envelope_contract")):
        raise ValueError("exact ordinary text pilot budget required")
    for key in ("name","model"):
        if not isinstance(getattr(provider,key,None),str) or not getattr(provider,key):
            raise ValueError("explicit provider binding required")
    root=Path(root).absolute()
    root.mkdir(mode=0o700,exist_ok=False)
    manifest={"run_id":run_id,"plan":p,"provider":provider.name,"model":provider.model,
              "max_tokens":MAX_TOKENS,"status":"started","scope":"synthetic_only",
              "claim_prompt_hashes":{arm:fingerprint(prompt) for arm,prompt in claim_prompts.items()}}
    _write(root/"manifest.json",manifest)
    completed=[]
    for c in p["cases"]:
        for arm in c["arms"]:
            folder=root/(c["id"]+"-"+arm);folder.mkdir(mode=0o700)
            db=folder/"pilot.sqlite3"
            fd=os.open(db,os.O_CREAT|os.O_EXCL|os.O_WRONLY,0o600);os.close(fd)
            store=Store(db);rt=Runtime(store);rt.register_provider(provider)
            # Use actual immutable test observation and a real local event,
            # not fabricated applied audit rows.
            evidence=store.create("evidence.observation",c["message"],
                {"source":"synthetic-pilot","observed_at":c["at"]},actor="external:synthetic-pilot")
            event=next(e["seq"] for e in store.events() if e["topic"]=="block.changed" and e["payload"]["id"]==evidence["id"])
            if arm=="whole":
                before={"body":"\n".join(s["text"] for s in c["state"]),
                        "attrs":{"attribution":[{"text":s["text"],"status":s["status"]} for s in c["state"]]}}
                target=store.create("state",before["body"],before["attrs"],actor="synthetic-reviewer")
                blocks=[{k:b[k] for k in ("id","kind","body","attrs","revision")} for b in (target,evidence)]
                messages=[{"role":"system","content":PROPOSAL_PROMPT_V2},
                          {"role":"user","content":encode({"goal":_GOAL,"target":target["id"],"blocks":blocks})}]
            else:
                before=deepcopy(c["claims"])
                messages=[{"role":"system","content":claim_prompts[arm]},{"role":"user","content":encode(
                    {"at":c["at"],"observation":c["message"],"claims":[
                      {k:r[k] for k in ("record","key","topic","text","epistemic","conditions","from","until")} for r in before]})}]
            if len(encode(messages).encode("utf-8"))>32768:raise ValueError("input exceeds budget")
            _write(folder/"request.json",{"messages":messages,"before":before,"event":event,
                   "provider":provider.name,"model":provider.model,"max_tokens":MAX_TOKENS})
            try:
                reply=await rt.respond(provider.name,messages,event_seq=event,slot="quality-pilot")
            except Exception:
                result={"id":c["id"],"arm":arm,"status":"transport_uncertain",
                        "semantic_quality":"unknown","observation_event":event}
                _write(folder/"result.json",result)
                completed.append(result)
                _write(root/"result.json",{"status":"stopped_uncertain","rows":completed,
                    "unattempted":max_calls-len(completed)})
                return completed
            raw={"text":reply.text,"usage":reply.usage}
            try:
                if arm=="whole":status,after,proposal=_whole(reply.text,before)
                else:status,after,proposal=claim_previews.get(arm,_claims)(reply.text,c,event)
            except (ValueError,TypeError,UnicodeError,RecursionError,Conflict):
                status,after,proposal="invalid_proposal",deepcopy(before),None
            result={"id":c["id"],"arm":arm,"status":status,"before":before,"after":after,
                "proposal":proposal,"raw":raw,"usage":normalize_usage(reply.usage),
                "observation_event":event,"request_sha256":fingerprint(messages),
                "semantic_quality":"unknown","applied":False}
            _write(folder/"result.json",result);completed.append(result)
    _write(root/"result.json",{"status":"completed","rows":completed,"unattempted":0})
    return completed
