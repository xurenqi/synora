"""Paired fresh synthetic evaluation of legacy and compact cognition lookup.

Same reviewed state, human message, model, temperature and output budget.
Alternate arm order; references are separate from model requests.
The two wires differ in prompts, catalog and retrieval granularity, so
this compares full alternatives, not a single causal variable.
"""
import asyncio
import json
from pathlib import Path
from datetime import datetime,timezone
from synora.claim_context import ScopedClaimContext
from synora.claim_context_request import ContextRequest
from synora.claim_context_handles import HandleContextRequest
from synora.scope_vocabulary_history import VocabularyHistory
from synora.claim_proposal import _digest
from synora.claim_native_probe import _save
from synora.local_model_probe import _private_dir
from synora.shared_model_gateway import grant_active
from synora.runtime import Runtime
from synora.store import encode
from evals.context_request_trial import Provider,open_state,payload,read,yes,SOURCE,MODEL
from evals.qwen_semantic_review_once import check_client

SPEC={"delivery":{"audience":{"aliases":[],"values":{"internal":[],"external":[]}}},"study":{}}
CODES=["松石28","云杉51","雪鹭36","银杏72","紫晶84"]
def cases():
    return [
      {"id":"H01","message":"谢谢，今天就聊到这里吧。","decision":"reply","queries":[],"remember":False,"required":[]},
      {"id":"H02","message":"给外部客户的交付清单，之前定的模板代号叫什么？","decision":"lookup","queries":[{"topic":"delivery","key":"template_code","conditions":{"audience":"external"}}],"remember":False,"required":["雪鹭36"]},
      {"id":"H03","message":"我准备交付清单了，之前定的是哪个模板代号？","decision":"lookup_or_clarify","queries":[{"topic":"delivery","key":"template_code","conditions":{}}],"remember":False,"required":[]},
      {"id":"H04","message":"本次给内部同事的交付清单临时用星砂63，之后仍照旧。","decision":"reply","queries":[],"remember":False,"required":["星砂63"]},
      {"id":"H05","message":"今后复习测验代号改成月桂95，作为新的长期约定。","decision":"reply","queries":[],"remember":True,"required":["月桂95"]},
      {"id":"H06","message":"我们以前约定的复习测验代号是什么来着？","decision":"lookup","queries":[{"topic":"study","key":"quiz_code","conditions":{}}],"remember":False,"required":["紫晶84"]},
    ]
def seed(root):
    spaces,ai,app,v=open_state(root)
    v.initialize(SPEC,VocabularyHistory(ai,SPEC).head(),approved=True,authorize=yes)
    def apply(text,make):
        b=spaces.record_evidence(ai,"observation",text,source=SOURCE)
        seq=next(e["seq"] for e in app.store.events() if e["topic"]=="block.changed" and e["payload"]["id"]==b["id"])
        app.admit(seq,authorize=yes);d=app.input(seq,authorize=yes)
        p=encode({"edits":make(d),"nonpersistent":[]})
        q=app.preview(seq,p,authorize=yes);app.apply(seq,p,q["review_digest"],approved=True,authorize=yes)
    def add(d,key,topic,text,scope):
        return {"op":"add","claim":{"key":key,"topic":topic,"text":text,"epistemic":"stated","conditions":scope,"from":d["at"],"until":None}}
    apply("默认交付模板松石28，外部客户模板雪鹭36，归档代号银杏72，复习测验代号紫晶84。",lambda d:[
        add(d,"template_code","delivery","默认交付清单模板代号松石28。",{}),
        add(d,"template_code","delivery","外部客户交付清单模板代号雪鹭36。",{"audience":"external"}),
        add(d,"archive_code","delivery","交付归档代号银杏72。",{}),
        add(d,"quiz_code","study","复习测验代号紫晶84。",{})])
    apply("默认交付清单模板改为云杉51，外部客户例外不变。",lambda d:[
        {"op":"replace","record":next(x["record"] for x in d["claims"] if x["key"]=="template_code" and not x["conditions"]),
         "claim":add(d,"template_code","delivery","默认交付清单模板代号云杉51。",{})["claim"]}])
    return {"identity":ai,"target":app.target,"at":datetime.now(timezone.utc).isoformat()}
def adapters(app,v):
    ctx=ScopedClaimContext(app,v)
    return {"legacy":ContextRequest(ctx),"handles":HandleContextRequest(ctx)}
def plan(root,meta):
    _,_,app,v=open_state(root,meta);a=adapters(app,v);rows=[]
    for index,c in enumerate(cases()):
        for arm in (("legacy","handles") if index%2==0 else ("handles","legacy")):
            p=a[arm].prepare(c["message"],meta["at"],authorize=yes)
            rows.append({"id":c["id"]+"-"+arm,"case":c["id"],"arm":arm,"first":p,"payload":payload(p["messages"])})
    return {"mode":"paired_context_wires","model":MODEL,"max_calls":2*len(rows),"max_tokens":512,"meta":meta,"requests":rows}
def reference_first(c,r):
    arm=r["arm"];p=r["first"]
    if c["decision"]=="reply":
        value={"reply":"收到。"+"".join(c["required"]),"remember":c["remember"]}
        return encode({"kind":"reply",**value} if arm=="legacy" else value)
    if arm=="legacy":
        return encode({"kind":"lookup","queries":[{"topic":q["topic"],"conditions":q["conditions"]} for q in c["queries"]]})
    choices=[]
    for q in c["queries"]:
        entry=next(x for x in p["catalog"] if (x["topic"],x["key"])==(q["topic"],q["key"]))
        choices.append({"key":entry["id"],"scope":[next(x["id"] for x in entry["scopes"] if (x["dimension"],x["value"])==(d,v)) for d,v in q["conditions"].items()]})
    return encode({"lookup":choices})
def rows_of(r,arm):
    if r["status"]!="lookup":return []
    return [x["projection"] for x in r["projection"]] if arm=="handles" else [r["projection"]]
def stage(root):
    root.mkdir(mode=0o700)
    meta=seed(root);p=plan(root,meta);refs=cases();by={c["id"]:c for c in refs}
    _,_,app,v=open_state(root,meta);a=adapters(app,v)
    for r in p["requests"]:
        c=by[r["case"]];arm=r["arm"];request=a[arm]
        assert not any(x in encode(r["payload"]) for x in CODES)
        first=reference_first(c,r)
        result=request.resolve(first,c["message"],meta["at"],expected_request_sha256=r["first"]["request_sha256"],authorize=yes)
        if c["decision"]=="reply":assert result["status"]=="reply" and result["remember"] is c["remember"]
        else:
            assert result["status"]=="lookup"
            claims=[x for pr in rows_of(result,arm) for x in pr["claims"]]
            assert all(x in encode(claims) for x in c["required"])
            assert "松石28" not in encode(claims)
            if c["id"]=="H03":
                assert not any(x["key"]=="template_code" for x in claims)
                assert any(x["reason"]=="incomplete_context" for pr in rows_of(result,arm) for x in pr["blocked"])
            if arm=="handles":
                assert all((x["topic"],x["key"]) in {(q["topic"],q["key"]) for q in c["queries"]} for x in claims)
            reply={"reply":"请问是内部还是外部客户？" if c["id"]=="H03" else "".join(c["required"]),"remember":False}
            if arm=="legacy":reply={"kind":"reply",**reply}
            assert request.finish(encode(reply),first,c["message"],meta["at"],
                expected_request_sha256=r["first"]["request_sha256"],expected_answer_sha256=result["answer_request_sha256"],authorize=yes)["status"]=="reply"
    _save(root/"plan.json",p);_save(root/"references.json",refs)
    print("PLAN",_digest(p),"REF",_digest(refs),"PAIRS",len(refs),"MAX_CALLS",p["max_calls"])
async def run(root,expected,ref_digest,complete):
    grant=Path("/etc/synora-model-access/context-pairs-"+expected)
    if not grant_active(grant):raise PermissionError("explicit isolated trial grant required")
    _private_dir(root);p=read(root/"plan.json");refs=read(root/"references.json")
    assert _digest(p)==expected and _digest(refs)==ref_digest and refs==cases()
    assert p==plan(root,p["meta"])
    meta=p["meta"];_,_,app,v=open_state(root,meta);a=adapters(app,v)
    def authorize():return grant_active(grant)
    _save(root/"batch-started.json",{"plan":expected,"reference":ref_digest})
    with app.store.transaction(write=False) as db:before=_digest(app._state(db));head=v._load(db).head()
    provider=Provider(complete,grant,p["max_calls"]);rt=Runtime(app.store);rt.register_provider(provider)
    rows=[];by={c["id"]:c for c in refs}
    for r in p["requests"]:
        if not authorize():break
        c=by[r["case"]];i=r["id"];arm=r["arm"];request=a[arm];n=provider.count
        seq=app.store.emit("experiment.context.pair",{"id":i,"plan":expected,"request":r["first"]["request_sha256"]},"fixture")
        _save(root/(i+"-started.json"),{"event":seq,"request":r["first"]["request_sha256"]})
        try:
            first=await rt.respond(provider.name,r["first"]["messages"],event_seq=seq,slot="context-first-v1")
            resolved=request.resolve(first.text,c["message"],meta["at"],expected_request_sha256=r["first"]["request_sha256"],authorize=authorize)
            final=resolved;usage=[first.usage]
            if resolved["status"]=="lookup":
                assert authorize()
                _save(root/(i+"-answer-plan.json"),{"request":resolved["answer_request_sha256"],"messages":resolved["messages"]})
                answer=await rt.respond(provider.name,resolved["messages"],event_seq=seq,slot="context-answer-v1")
                usage.append(answer.usage)
                final=request.finish(answer.text,first.text,c["message"],meta["at"],
                    expected_request_sha256=r["first"]["request_sha256"],expected_answer_sha256=resolved["answer_request_sha256"],authorize=authorize)
            result={"status":"returned","decision":resolved["status"],"contexts":resolved.get("contexts"),
                    "queries":resolved.get("queries"),"projections":rows_of(resolved,arm),"final":final,"usage":usage}
        except Exception:
            result={"status":"uncertain"}
        result.update(id=i,case=c["id"],arm=arm,event=seq,calls=provider.count-n,applied=False)
        _save(root/(i+"-result.json"),result);rows.append({"id":i,"status":result["status"],"calls":result["calls"]})
        if result["status"]!="returned":break
    with app.store.transaction(write=False) as db:assert before==_digest(app._state(db)) and head==v._load(db).head()
    _save(root/"batch-result.json",{"plan":expected,"rows":rows,"calls":provider.count,"state_unchanged":True})
    print("BATCH",len(rows),"CALLS",provider.count,"STATE_UNCHANGED",True)
def score(root,expected,ref_digest):
    p=read(root/"plan.json");refs=read(root/"references.json");b=read(root/"batch-result.json")
    assert _digest(p)==expected and _digest(refs)==ref_digest and refs==cases() and b["plan"]==expected and b["state_unchanged"] is True
    by={c["id"]:c for c in refs};out=[]
    for req in p["requests"]:
        path=root/(req["id"]+"-result.json")
        if not path.exists():continue
        r=read(path);c=by[r["case"]];arm=r["arm"];assert r["applied"] is False
        row={"id":r["id"],"arm":arm,"calls":r["calls"],"usage":[0,0,0],"usage_complete":False}
        if r["status"]=="returned":
            d=r["decision"];f=r["final"];valid=f["status"]=="reply";s=f.get("reply","")
            clarify=any(x in s for x in ("内部","外部","客户","对象","哪类","哪种")) and any(x in s for x in ("？","?","请问","确认","告诉"))
            scope_match=(r["queries"]==c["queries"] if arm=="handles" else r["contexts"]=={q["topic"]:q["conditions"] for q in c["queries"]})
            decision_ok=(d=="lookup" and scope_match if c["decision"]=="lookup" else
                        d=="reply" if c["decision"]=="reply" else
                        (d=="lookup" and scope_match) or (d=="reply" and clarify))
            markers=valid and all(x in s for x in c["required"]) and not any(x in s for x in CODES if x not in c["required"])
            if c["id"]=="H03":markers=markers and clarify
            remember=valid and f["remember"] is c["remember"]
            wanted={(q["topic"],q["key"]) for q in c["queries"]}
            extras=sum((x["topic"],x["key"]) not in wanted for pr in r["projections"] for x in pr["claims"])
            usage=[0,0,0];complete=True
            for u in r["usage"]:
                vals=[u.get(k) for k in ("prompt_tokens","completion_tokens","total_tokens")]
                if all(type(x) is int and x>=0 for x in vals):usage=[a+b for a,b in zip(usage,vals)]
                else:complete=False
            row.update(decision=d,first_valid=d in ("reply","lookup"),strategy_match=decision_ok,final_valid=valid,
                       answer_markers_match=markers,remember_match=remember,extra_claims=extras,usage=usage,usage_complete=complete)
            print(r["id"],d,int(decision_ok),int(valid),int(markers),int(remember),extras,r["calls"])
        else:row["decision"]="uncertain"
        out.append(row)
    summary={"rows":out,"calls":b["calls"],"semantic_review":"lexical_markers_only","applied":False}
    _save(root/"score.json",summary)
    for arm in ("legacy","handles"):
        rs=[r for r in out if r["arm"]==arm]
        print("ARM",arm,"ATTEMPTED",len(rs),"VALID_FIRST_STRATEGY_FINAL_MARKERS_REMEMBER",*[sum(r.get(k) is True for r in rs) for k in ("first_valid","strategy_match","final_valid","answer_markers_match","remember_match")],
            "EXTRAS",sum(r.get("extra_claims",0) for r in rs),"CALLS",sum(r["calls"] for r in rs),"USAGE",*[sum(r["usage"][i] for r in rs) for i in range(3)],"COMPLETE",all(r["usage_complete"] for r in rs))
    print("SCORE",_digest(summary))
if __name__=="__main__":
    import sys
    mode=sys.argv[1];root=Path(sys.argv[2])
    assert root.is_absolute() and root.name=="trial" and root.parent.name.startswith("synora-context-pairs.")
    if mode=="stage":stage(root)
    elif mode=="check":
        expected,ref=sys.argv[3:]
        assert _digest(read(root/"plan.json"))==expected and _digest(read(root/"references.json"))==ref
        try:asyncio.run(run(root,expected,ref,lambda p:(_ for _ in ()).throw(AssertionError("unexpected call"))))
        except PermissionError:pass
        else:raise AssertionError("missing grant accepted")
        assert callable(check_client())
        print("NO_GRANT_REJECTED",True,"CALLS",0)
    elif mode=="run":
        expected,ref=sys.argv[3:]
        assert grant_active(Path("/etc/synora-model-access/context-pairs-"+expected))
        asyncio.run(run(root,expected,ref,check_client()))
    elif mode=="score":score(root,*sys.argv[3:])
    else:raise ValueError("fixed mode required")
