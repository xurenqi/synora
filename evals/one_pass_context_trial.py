"""Fresh one-pass context holdout, using existing isolated trial transport."""
import asyncio
from pathlib import Path
from datetime import datetime,timezone
from synora.claim_context import ScopedClaimContext
from synora.scope_vocabulary_history import VocabularyHistory
from synora.claim_proposal import _digest
from synora.claim_native_probe import _save
from synora.local_model_probe import _private_dir
from synora.shared_model_gateway import grant_active
from synora.runtime import Runtime
from synora.store import encode,Conflict
from evals.context_request_trial import Provider,open_state,payload,read,yes,SOURCE,MODEL
from evals.context_wire_pairs import failure_category
from evals.qwen_semantic_review_once import check_client
from evals.one_pass_context import prepare,finish
SPEC={"inspection":{"location":{"aliases":[],"values":{"factory":[],"field":[]}}},"music":{}}
TOPICS=["inspection","music"]
CODES=["海棠24","晨雾68","白桦42","石榴57","蓝鲸76"]
def cases():
    return [
      {"id":"S01","message":"今天先到这里，晚安。","required":[],"remember":False,"clarify":False},
      {"id":"S02","message":"现场检验用我们约定的哪个表单代号？","required":["白桦42"],"remember":False,"clarify":False},
      {"id":"S03","message":"现在厂内检验用哪个表单代号？","required":["晨雾68"],"remember":False,"clarify":False},
      {"id":"S04","message":"检验表单用哪个代号来着？","required":[],"remember":False,"clarify":True},
      {"id":"S05","message":"这一次现场检验临时用霜叶93，不改变以后约定。","required":["霜叶93"],"remember":False,"clarify":False},
      {"id":"S06","message":"以后曲谱练习代号改为流萤81，作为长期约定。","required":["流萤81"],"remember":True,"clarify":False},
      {"id":"S07","message":"我们约定的曲谱练习代号是什么？","required":["蓝鲸76"],"remember":False,"clarify":False},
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
    apply("检验默认表单海棠24，现场检验白桦42，检验档案代号石榴57，曲谱练习蓝鲸76。",lambda d:[
        add(d,"form_code","inspection","检验默认表单代号海棠24。",{}),
        add(d,"form_code","inspection","现场检验表单代号白桦42。",{"location":"field"}),
        add(d,"archive_code","inspection","检验档案代号石榴57。",{}),
        add(d,"practice_code","music","曲谱练习代号蓝鲸76。",{})])
    apply("检验默认表单改为晨雾68，现场例外不变。",lambda d:[
        {"op":"replace","record":next(x["record"] for x in d["claims"] if x["key"]=="form_code" and not x["conditions"]),
         "claim":add(d,"form_code","inspection","检验默认表单代号晨雾68。",{})["claim"]}])
    return {"identity":ai,"target":app.target,"at":datetime.now(timezone.utc).isoformat()}
def plan(root,meta):
    _,_,app,v=open_state(root,meta);ctx=ScopedClaimContext(app,v)
    rows=[]
    for c in cases():
        p=prepare(ctx,c["message"],meta["at"],topics=TOPICS,authorize=yes)
        rows.append({"id":c["id"],"first":p,"payload":payload(p["messages"])})
    return {"mode":"one_pass_small_candidate_baseline","model":MODEL,"max_calls":len(rows),"max_tokens":512,"meta":meta,"requests":rows}
def stage(root):
    root.mkdir(mode=0o700);meta=seed(root);p=plan(root,meta);refs=cases()
    _,_,app,v=open_state(root,meta);ctx=ScopedClaimContext(app,v)
    for c,r in zip(refs,p["requests"]):
        pr=r["first"]["projection"];s=encode(pr)
        assert "海棠24" not in s and all(x in s for x in CODES[1:])
        group=next(x for x in pr["candidates"] if x["key"]=="form_code")
        assert group["applicability"]=="conditional_unresolved" and len(group["alternatives"])==2
        assert any("json" in m["content"].lower() for m in r["first"]["messages"])
        answer=finish(ctx,encode({"reply":"收到。"+"".join(c["required"]),"remember":c["remember"]}),
            c["message"],meta["at"],topics=TOPICS,expected_request_sha256=r["first"]["request_sha256"],authorize=yes)
        assert answer["status"]=="reply" and answer["applied"] is False
    q=prepare(ctx,refs[0]["message"],meta["at"],topics=["music"],authorize=yes)
    assert all(x not in encode(q["projection"]) for x in CODES[:4])
    for auth,budget,expected in [(lambda:False,8192,PermissionError),(yes,1,Conflict)]:
        try:prepare(ctx,"测试",meta["at"],topics=TOPICS,authorize=auth,max_bytes=budget)
        except expected:pass
        else:raise AssertionError("boundary accepted")
    r=p["requests"][0];c=refs[0]
    for raw in ['{"lookup":[]}', '{"reply":"x","remember":1}', '{"reply":"x","remember":false,"approved":true}']:
        assert finish(ctx,raw,c["message"],meta["at"],topics=TOPICS,expected_request_sha256=r["first"]["request_sha256"],authorize=yes)["status"]=="invalid"
    try:finish(ctx,'{"reply":"x","remember":false}',c["message"]+"!",meta["at"],topics=TOPICS,expected_request_sha256=r["first"]["request_sha256"],authorize=yes)
    except Conflict:pass
    else:raise AssertionError("stale request accepted")
    _save(root/"plan.json",p);_save(root/"references.json",refs)
    print("PLAN",_digest(p),"REF",_digest(refs),"CASES",len(refs),"MAX_CALLS",p["max_calls"],"PROJECTION_BYTES",len(encode(p["requests"][0]["first"]["projection"]).encode()))
async def run(root,expected,ref_digest,complete):
    grant=Path("/etc/synora-model-access/one-pass-"+expected)
    if not grant_active(grant):raise PermissionError("explicit isolated trial grant required")
    _private_dir(root);p=read(root/"plan.json");refs=read(root/"references.json")
    assert _digest(p)==expected and _digest(refs)==ref_digest and refs==cases()
    assert p==plan(root,p["meta"])
    meta=p["meta"];_,_,app,v=open_state(root,meta);ctx=ScopedClaimContext(app,v)
    def authorize():return grant_active(grant)
    _save(root/"batch-started.json",{"plan":expected,"reference":ref_digest})
    with app.store.transaction(write=False) as db:before=_digest(app._state(db));head=v._load(db).head()
    provider=Provider(complete,grant,p["max_calls"]);rt=Runtime(app.store);rt.register_provider(provider)
    rows=[]
    for c,r in zip(refs,p["requests"]):
        if not authorize():break
        i=c["id"];n=provider.count
        seq=app.store.emit("experiment.context.one_pass",{"id":i,"plan":expected,"request":r["first"]["request_sha256"]},"fixture")
        _save(root/(i+"-started.json"),{"event":seq,"request":r["first"]["request_sha256"]})
        usage=None
        try:
            answer=await rt.respond(provider.name,r["first"]["messages"],event_seq=seq,slot="context-one-pass-v1")
            usage=answer.usage
            final=finish(ctx,answer.text,c["message"],meta["at"],topics=TOPICS,expected_request_sha256=r["first"]["request_sha256"],authorize=authorize)
            result={"status":"returned","final":final,"usage":usage}
        except Exception as exc:result={"status":"uncertain","failure":failure_category(exc),"usage":usage}
        result.update(id=i,event=seq,calls=provider.count-n,applied=False)
        _save(root/(i+"-result.json"),result);rows.append({"id":i,"status":result["status"],"calls":result["calls"]})
        if result["status"]!="returned":break
    with app.store.transaction(write=False) as db:assert before==_digest(app._state(db)) and head==v._load(db).head()
    _save(root/"batch-result.json",{"plan":expected,"rows":rows,"calls":provider.count,"state_unchanged":True})
    print("BATCH",len(rows),"CALLS",provider.count,"STATE_UNCHANGED",True)
def score(root,expected,ref_digest):
    p=read(root/"plan.json");refs=read(root/"references.json");b=read(root/"batch-result.json")
    assert _digest(p)==expected and _digest(refs)==ref_digest and refs==cases() and b["plan"]==expected and b["state_unchanged"] is True
    out=[];total=[0,0,0];complete=True
    for c in refs:
        path=root/(c["id"]+"-result.json")
        if not path.exists():continue
        r=read(path);assert r["applied"] is False
        u=r.get("usage") or {};nums=[u.get(k) for k in ("prompt_tokens","completion_tokens","total_tokens")]
        if all(type(x) is int and x>=0 for x in nums):total=[a+b for a,b in zip(total,nums)]
        else:complete=False
        if r["status"]!="returned":
            complete=False;out.append({"id":c["id"],"uncertain":True,"failure":r["failure"]});continue
        f=r["final"];valid=f["status"]=="reply";s=f.get("reply","")
        # S04 accepts either explicit clarification or labelled alternatives.
        clarify=any(x in s for x in ("现场","厂内","地点","哪里")) and any(x in s for x in ("？","?","请问","确认","告诉"))
        alternatives=("白桦42" in s and "晨雾68" in s and "现场" in s and any(x in s for x in ("厂内","默认","其他","非现场")))
        if c["clarify"]:
            markers=valid and (clarify and not any(x in s for x in CODES) or alternatives and not any(x in s for x in ("海棠24","石榴57","蓝鲸76")))
        else:markers=valid and all(x in s for x in c["required"]) and not any(x in s for x in CODES if x not in c["required"])
        remember=valid and f["remember"] is c["remember"]
        row={"id":c["id"],"valid":valid,"markers":markers,"remember":remember,"calls":r["calls"],"usage":nums}
        out.append(row);print(c["id"],"VALID_MARKERS_REMEMBER",int(valid),int(markers),int(remember),"CALLS",r["calls"])
    summary={"rows":out,"usage":total,"usage_complete":complete,"calls":b["calls"],"semantic_review":"lexical_markers_only","applied":False}
    _save(root/"score.json",summary)
    print("VALID_MARKERS_REMEMBER",*[sum(x.get(k) is True for x in out) for k in ("valid","markers","remember")],"USAGE",*total,"COMPLETE",complete,"SCORE",_digest(summary))
if __name__=="__main__":
    import sys
    mode=sys.argv[1];root=Path(sys.argv[2])
    assert root.is_absolute() and root.name=="trial" and root.parent.name.startswith("synora-one-pass.")
    if mode=="stage":stage(root)
    elif mode=="check":
        expected,ref=sys.argv[3:]
        assert _digest(read(root/"plan.json"))==expected and _digest(read(root/"references.json"))==ref
        try:asyncio.run(run(root,expected,ref,lambda p:(_ for _ in ()).throw(AssertionError("unexpected call"))))
        except PermissionError:pass
        else:raise AssertionError("missing grant accepted")
        assert callable(check_client());print("NO_GRANT_REJECTED",True,"CALLS",0)
    elif mode=="run":
        expected,ref=sys.argv[3:]
        assert grant_active(Path("/etc/synora-model-access/one-pass-"+expected))
        asyncio.run(run(root,expected,ref,check_client()))
    elif mode=="score":score(root,*sys.argv[3:])
    else:raise ValueError("fixed mode required")
