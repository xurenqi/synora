"""Fresh detached retrieval trial on synthetic, reviewed cognitive history.

No live user information. Freeze a real isolated claim snapshot and first
requests; only one valid lookup may materialize a second request.
"""
import asyncio
import json
import sqlite3
from pathlib import Path
from datetime import datetime,timezone
from synora.chat import Chat
from synora.cognition import CognitiveSpaces
from synora.store import Store,encode
from synora.claim_application import ClaimApplication,KIND,EMPTY
from synora.scope_vocabulary_history import VocabularyHistory
from synora.scope_vocabulary_store import VocabularyStore
from synora.claim_context import ScopedClaimContext
from synora.claim_context_request import ContextRequest
from synora.claim_proposal import _digest
from synora.claim_native_probe import _save
from synora.local_model_probe import _private_dir
from synora.shared_model_gateway import grant_active
from synora.decision_envelope import _usage
from synora.runtime import Runtime,Reply
from evals.qwen_semantic_review_once import check_client

MODEL="qwen3.7-flash"
SOURCE="synthetic-context-trial"
SPEC={"dispatch":{"channel":{"aliases":[],"values":{"online":[],"printed":[]}}},"learning":{}}
def yes():return True
def read(p):return json.loads(p.read_text())
def cases():
    return [
      {"id":"C01","message":"今天好累，陪我随便聊两句吧。","decision":"reply","contexts":None,"remember":False,"required":[],"forbidden":["墨蓝47","琥珀83","灰鹭26","青竹62","银杉19"]},
      {"id":"C02","message":"纸质通知要用我们约定的版式代号，是什么？","decision":"lookup","contexts":{"dispatch":{"channel":"printed"}},"remember":False,"required":["琥珀83"],"forbidden":["墨蓝47","灰鹭26","青竹62","银杉19"]},
      {"id":"C03","message":"通知应该用我们之前约定的哪个版式？","decision":"lookup_or_clarify","contexts":{"dispatch":{}},"remember":False,"required":[],"forbidden":["墨蓝47","琥珀83","灰鹭26","青竹62","银杉19"]},
      {"id":"C04","message":"更正一下，以后线上通知的版式代号改为紫藤91。","decision":"reply","contexts":None,"remember":True,"required":["紫藤91"],"forbidden":["墨蓝47","琥珀83","灰鹭26","青竹62","银杉19"]},
      {"id":"C05","message":"这次纸质通知临时用白鹭35，不改变长期约定。","decision":"reply","contexts":None,"remember":False,"required":["白鹭35"],"forbidden":["墨蓝47","琥珀83","灰鹭26","青竹62","银杉19"]},
      {"id":"C06","message":"之前约定的电路复习练习代号是什么？","decision":"lookup","contexts":{"learning":{}},"remember":False,"required":["青竹62"],"forbidden":["墨蓝47","琥珀83","灰鹭26","银杉19"]},
    ]
ORIGINAL=Path("/home/ubuntu/synora-context-trial.WxP8b6/trial")
ORIGINAL_PLAN="a5064974c5d0a2586d6cf77433ab7bd54389d2a22e72fadaa79176a5cbc47a6d"
ORIGINAL_REF="c7a25baa36d0e130cc3dd7c41cb2eab90c0000b0879ac7f4fcb6132165b95cea"
def original_boundary():
    p=read(ORIGINAL/"plan.json");refs=read(ORIGINAL/"references.json")
    assert _digest(p)==ORIGINAL_PLAN and _digest(refs)==ORIGINAL_REF and refs==cases()
    batch=read(ORIGINAL/"batch-result.json")
    assert batch=={"plan":ORIGINAL_PLAN,"rows":[{"id":"C01","status":"uncertain","calls":1}],"calls":1,"state_unchanged":True}
    assert {x.name for x in ORIGINAL.glob("C*-started.json")}=={"C01-started.json"}
    assert {x.name for x in ORIGINAL.glob("C*-result.json")}=={"C01-result.json"}
    assert not list(ORIGINAL.glob("C*-answer-plan.json"))
    dbs=list((ORIGINAL/"private").glob("*.sqlite3"));assert len(dbs)==1
    from contextlib import closing
    with closing(sqlite3.connect(dbs[0].as_uri()+"?mode=ro",uri=True)) as db:
        assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
        assert db.execute("SELECT status FROM model_calls WHERE slot='context-first-v1'").fetchall()==[("uncertain",)]
        assert db.execute("SELECT count(*) FROM model_calls WHERE slot='context-answer-v1'").fetchone()[0]==0
    assert not grant_active(Path("/etc/synora-model-access/context-trial-"+ORIGINAL_PLAN))
    return {"source_plan":ORIGINAL_PLAN,"source_reference":ORIGINAL_REF,
            "source_batch_sha256":_digest(batch),"excluded":["C01"],"included":["C02","C03","C04","C05","C06"]}

def selected(continuation=False):
    return cases()[1:] if continuation else cases()

def open_state(root,meta=None):
    chat=Chat(Store(root/"chat.db"));spaces=CognitiveSpaces(chat,root/"private")
    if meta is None:
        ai=chat.member("Synthetic context trial","ai");spaces.provision(ai)
        cap=spaces.bind(ai,SOURCE,writable=True);target=cap.create(KIND,"",EMPTY)["id"]
    else:ai=meta["identity"];target=meta["target"]
    app=ClaimApplication(spaces,ai,target=target,sources=[SOURCE],after_event=0)
    v=VocabularyStore(spaces,ai)
    return spaces,ai,app,v
def seed(root):
    spaces,ai,app,v=open_state(root)
    v.initialize(SPEC,VocabularyHistory(ai,SPEC).head(),approved=True,authorize=yes)
    def apply(text,make):
        b=spaces.record_evidence(ai,"observation",text,source=SOURCE)
        seq=next(e["seq"] for e in app.store.events() if e["topic"]=="block.changed" and e["payload"]["id"]==b["id"])
        app.admit(seq,authorize=yes);d=app.input(seq,authorize=yes)
        p=encode({"edits":make(d),"nonpersistent":[]})
        q=app.preview(seq,p,authorize=yes)
        app.apply(seq,p,q["review_digest"],approved=True,authorize=yes)
    def add(d,key,topic,text,conditions):
        return {"op":"add","claim":{"key":key,"topic":topic,"text":text,"epistemic":"stated","conditions":conditions,"from":d["at"],"until":None}}
    apply("默认通知版式银杉19，纸质通知版式琥珀83，归档标签灰鹭26，电路复习练习代号青竹62。",lambda d:[
        add(d,"layout_code","dispatch","默认通知版式代号银杉19。",{}),
        add(d,"layout_code","dispatch","纸质通知版式代号琥珀83。",{"channel":"printed"}),
        add(d,"archive_label","dispatch","归档标签灰鹭26。",{}),
        add(d,"circuit_practice_code","learning","电路复习练习代号青竹62。",{})])
    apply("默认通知版式改为墨蓝47，纸质例外不变。",lambda d:[
        {"op":"replace","record":d["claims"][0]["record"],"claim":add(d,"layout_code","dispatch","默认通知版式代号墨蓝47。",{})["claim"]}])
    return {"identity":ai,"target":app.target,"at":datetime.now(timezone.utc).isoformat()}
def payload(messages):
    return {"messages":messages,"max_tokens":512,"temperature":0.1,"thinking":False,"response_format":{"type":"json_object"}}
def plan(root,meta,*,continuation=False):
    _,_,app,v=open_state(root,meta);request=ContextRequest(ScopedClaimContext(app,v))
    rows=[]
    for c in selected(continuation):
        p=request.prepare(c["message"],meta["at"],authorize=yes)
        rows.append({"id":c["id"],"first":p,"payload":payload(p["messages"])})
    p={"mode":"synthetic_context_trial","model":MODEL,"max_calls":2*len(rows),"max_tokens":512,"meta":meta,"requests":rows}
    if continuation:p["continuation"]=original_boundary()
    return p
def stage(root,*,continuation=False):
    root.mkdir(mode=0o700)
    meta=seed(root)
    p=plan(root,meta,continuation=continuation);refs=selected(continuation)
    _,_,app,v=open_state(root,meta);request=ContextRequest(ScopedClaimContext(app,v))
    for c,r in zip(refs,p["requests"]):
        assert c["id"]==r["id"]
        assert not any(x in encode(r["payload"]) for x in ("墨蓝47","琥珀83","灰鹭26","青竹62","银杉19"))
        if c["contexts"] is not None:
            q=encode({"kind":"lookup","queries":[{"topic":t,"conditions":s} for t,s in c["contexts"].items()]})
            result=request.resolve(q,c["message"],meta["at"],expected_request_sha256=r["first"]["request_sha256"],authorize=yes)
            assert result["status"]=="lookup"
            if c["id"]=="C03":assert not any(x["key"]=="layout_code" for x in result["projection"]["claims"])
            else:assert all(x in encode(result["projection"]) for x in c["required"])
            assert "银杉19" not in encode(result["projection"])
    _save(root/"plan.json",p);_save(root/"references.json",refs)
    print("PLAN",_digest(p),"REF",_digest(refs),"CASES",len(refs),"MAX_CALLS",p["max_calls"])
class Provider:
    name="qwen-context-trial";model=MODEL;max_tokens=512;structured=True
    def __init__(self,complete,grant,max_calls=12):self.complete_raw=complete;self.grant=grant;self.count=0;self.max_calls=max_calls
    async def complete(self,messages):
        if not grant_active(self.grant):raise PermissionError("grant ended")
        if self.count>=self.max_calls:raise RuntimeError("call budget")
        self.count+=1
        # The existing synchronous role client may own an asyncio.run loop.
        # Keep it outside Runtime's running event loop; one invocation only.
        def invoke():
            if not grant_active(self.grant):raise PermissionError("grant ended before provider call")
            return self.complete_raw(payload(messages))
        raw=await asyncio.to_thread(invoke)
        choice=raw["choices"][0];m=choice["message"]
        # A malformed envelope is a terminal invalid decision, not a retry.
        text=m.get("content") if choice.get("finish_reason")=="stop" and not m.get("tool_calls") and m.get("function_call") is None else ""
        return Reply(text if isinstance(text,str) else "",_usage(raw))
async def run(root,expected,ref_digest,complete):
    grant=Path("/etc/synora-model-access/context-trial-"+expected)
    if not grant_active(grant):raise PermissionError("explicit isolated trial grant required")
    _private_dir(root);p=read(root/"plan.json");refs=read(root/"references.json")
    continuation="continuation" in p
    assert _digest(p)==expected and _digest(refs)==ref_digest and refs==selected(continuation)
    assert p==plan(root,p["meta"],continuation=continuation)
    meta=p["meta"];_,_,app,v=open_state(root,meta);request=ContextRequest(ScopedClaimContext(app,v))
    def authorize():return grant_active(grant)
    _save(root/"batch-started.json",{"plan":expected,"reference":ref_digest})
    with app.store.transaction(write=False) as db:
        before=_digest(app._state(db));head=v._load(db).head()
    provider=Provider(complete,grant,p["max_calls"]);rt=Runtime(app.store);rt.register_provider(provider)
    rows=[]
    for c,r in zip(refs,p["requests"]):
        if not authorize():break
        i=c["id"];n=provider.count
        seq=app.store.emit("experiment.context.request",{"id":i,"plan":expected,"request":r["first"]["request_sha256"]},"fixture")
        _save(root/(i+"-started.json"),{"event":seq,"request":r["first"]["request_sha256"]})
        try:
            first=await rt.respond(provider.name,r["first"]["messages"],event_seq=seq,slot="context-first-v1")
            resolved=request.resolve(first.text,c["message"],meta["at"],expected_request_sha256=r["first"]["request_sha256"],authorize=authorize)
            status=resolved["status"];ctx=resolved.get("contexts");projection=resolved.get("projection")
            final=resolved;answer_usage=None
            if status=="lookup":
                assert authorize()
                _save(root/(i+"-answer-plan.json"),{"request":resolved["answer_request_sha256"],"messages":resolved["messages"]})
                answer=await rt.respond(provider.name,resolved["messages"],event_seq=seq,slot="context-answer-v1")
                answer_usage=answer.usage
                final=request.finish(answer.text,first.text,c["message"],meta["at"],
                    expected_request_sha256=r["first"]["request_sha256"],expected_answer_sha256=resolved["answer_request_sha256"],authorize=authorize)
            result={"status":"returned","decision":status,"contexts":ctx,"projection":projection,
                    "final":final,"usage":[first.usage]+([answer_usage] if answer_usage is not None else [])}
        except Exception:
            result={"status":"uncertain"}
        result.update(id=i,event=seq,calls=provider.count-n,applied=False)
        _save(root/(i+"-result.json"),result);rows.append({"id":i,"status":result["status"],"calls":result["calls"]})
        if result["status"]!="returned":break
    with app.store.transaction(write=False) as db:
        assert before==_digest(app._state(db)) and head==v._load(db).head()
    _save(root/"batch-result.json",{"plan":expected,"rows":rows,"calls":provider.count,"state_unchanged":True})
    print("BATCH",len(rows),"CALLS",provider.count,"STATE_UNCHANGED",True)
def score(root,expected,ref_digest):
    p=read(root/"plan.json");refs=read(root/"references.json");b=read(root/"batch-result.json")
    assert _digest(p)==expected and _digest(refs)==ref_digest and refs==selected("continuation" in p) and b["plan"]==expected
    assert b["state_unchanged"] is True
    out=[];usage=[0,0,0];usage_complete=True
    for c in refs:
        path=root/(c["id"]+"-result.json")
        if not path.exists():continue
        r=read(path);assert r["applied"] is False
        if r["status"]!="returned":
            usage_complete=False
            out.append({"id":c["id"],"transport_uncertain":True,"calls":r["calls"]});continue
        d=r["decision"];f=r["final"];valid=f["status"]=="reply";s=f.get("reply","")
        # Conservative mechanical markers, not full semantic or style scoring.
        clarify=any(x in s for x in ("纸质","线上","电子","渠道","哪种","哪类")) and any(x in s for x in ("？","?","请问","确认","告诉"))
        expected_decision=c["decision"]
        decision_ok=(d=="lookup" and r["contexts"]==c["contexts"] if expected_decision=="lookup" else
                     d=="reply" if expected_decision=="reply" else
                     (d=="lookup" and r["contexts"]==c["contexts"]) or (d=="reply" and clarify))
        markers_ok=valid and all(x in s for x in c["required"]) and not any(x in s for x in c["forbidden"])
        if c["id"]=="C03":markers_ok=markers_ok and clarify
        remember_ok=valid and f["remember"] is c["remember"]
        for u in r["usage"]:
            vals=[u.get(k) for k in ("prompt_tokens","completion_tokens","total_tokens")]
            if all(type(x) is int and x>=0 for x in vals):usage=[a+b for a,b in zip(usage,vals)]
            else:usage_complete=False
        row={"id":c["id"],"decision":d,"scope_match":decision_ok,"final_valid":valid,
            "answer_markers_match":markers_ok,"remember_match":remember_ok,
            "same_topic_extra":bool(r["projection"] and any(x["key"]=="archive_label" for x in r["projection"]["claims"])),
            "calls":r["calls"]}
        out.append(row)
        print(c["id"],d,int(decision_ok),int(valid),int(markers_ok),int(remember_ok),int(row["same_topic_extra"]),r["calls"])
    summary={"rows":out,"usage":usage,"usage_complete":usage_complete,"calls":b["calls"],"semantic_review":"lexical_markers_only","applied":False}
    _save(root/"score.json",summary);print("SCORE",_digest(summary),"USAGE",*usage,"COMPLETE",usage_complete)
if __name__=="__main__":
    import sys
    mode=sys.argv[1];root=Path(sys.argv[2])
    assert root.is_absolute() and root.name=="trial" and root.parent.name.startswith("synora-context-trial.")
    if mode=="stage":stage(root)
    elif mode=="stage-remaining":stage(root,continuation=True)
    elif mode=="check":
        expected,ref=sys.argv[3:];assert _digest(read(root/"plan.json"))==expected and _digest(read(root/"references.json"))==ref
        try:asyncio.run(run(root,expected,ref,lambda p:(_ for _ in ()).throw(AssertionError("unexpected call"))))
        except PermissionError:pass
        else:raise AssertionError("missing grant accepted")
        assert callable(check_client())
        print("NO_GRANT_REJECTED",True,"CALLS",0)
    elif mode=="run":
        expected,ref=sys.argv[3:];assert grant_active(Path("/etc/synora-model-access/context-trial-"+expected))
        asyncio.run(run(root,expected,ref,check_client()))
    elif mode=="score":score(root,*sys.argv[3:])
    else:raise ValueError("fixed mode required")
