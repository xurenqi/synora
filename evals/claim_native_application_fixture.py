"""Offline native-application acceptance fixture with explicit stage boundaries.

This module contains NO network transport. The only inference here is a
deterministic mock, identified as such in every returned artifact. All data
is synthetic, and each fixture starts with a new private SQLite store.
Run prepare, mock, review, apply, verify in separate Python processes.
"""
from __future__ import annotations
import json
import sys
from pathlib import Path
from synora.chat import Chat
from synora.cognition import CognitiveSpaces
from synora.store import Store,Conflict,encode
from synora.claim_application import ClaimApplication,KIND,EMPTY
from synora.claim_native_application import NativeApplication,SLOT
from synora.claim_native_contract import FUNCTION_NAME
from synora.claim_proposal import _digest
from synora.scope_vocabulary import ScopeVocabulary

MODE="offline_mock_not_real_provider"
OBSERVATION="以后培训材料默认使用PDF，交给编辑人员的版本使用DOCX。原图仍保留。这次先给一张PNG预览。"
SEED="培训材料默认使用HTML，并保留原图。"

def yes():return True

def _write(path,value):
    with path.open("x",encoding="utf-8") as f:
        json.dump(value,f,ensure_ascii=False,sort_keys=True)

def _load(root):
    m=json.loads((root/"fixture.json").read_text())
    if m["mode"]!=MODE or m["observation"]["body"]!=OBSERVATION or m["seed"]["body"]!=SEED:
        raise ValueError("fixed offline fixture required")
    if not (root/"chat.db").is_file() or not (root/"private").is_dir():
        raise ValueError("existing fixture database required")
    chat=Chat(Store(root/"chat.db"))
    spaces=CognitiveSpaces(chat,root/"private")
    cap=spaces.bind(m["identity"],"fixture",writable=True)
    app=ClaimApplication(spaces,m["identity"],target=m["target"],sources=["fixture"],after_event=0)
    if cap.get(m["observation"]["id"])!=m["observation"] or cap.get(m["seed"]["id"])!=m["seed"]:
        raise Conflict("fixture evidence changed")
    return m,chat,cap,app,NativeApplication(app)

def prepare(root):
    root.mkdir(mode=0o700,exist_ok=False)
    chat=Chat(Store(root/"chat.db"));identity=chat.member("Offline fixture","ai")
    spaces=CognitiveSpaces(chat,root/"private");spaces.provision(identity)
    cap=spaces.bind(identity,"fixture",writable=True)
    target=cap.create(KIND,"",EMPTY)["id"]
    app=ClaimApplication(spaces,identity,target=target,sources=["fixture"],after_event=0)
    def observe(body):
        b=spaces.record_evidence(identity,"observation",body,source="fixture")
        seq=next(e["seq"] for e in cap.events() if e["topic"]=="block.changed" and e["payload"]["id"]==b["id"])
        app.admit(seq,authorize=yes)
        return b,seq,app.input(seq,authorize=yes)
    seed,source,data=observe(SEED)
    def claim(key,text):
        return {"key":key,"topic":"training","text":text,"epistemic":"stated",
                "conditions":{},"from":data["at"],"until":None}
    p=encode({"edits":[{"op":"add","claim":claim("format","培训材料默认使用HTML。")},
                       {"op":"add","claim":claim("retention","保留原图。")}],"nonpersistent":[]})
    v=app.preview(source,p,authorize=yes)
    initial=app.apply(source,p,v["review_digest"],approved=True,authorize=yes)
    observation,seq,data=observe(OBSERVATION)
    state=cap.get(target)
    m={"mode":MODE,"identity":identity,"target":target,"source_event":seq,
       "seed":seed,"observation":observation,"seed_receipt":initial,
       "base_sha256":_digest(state),"input_sha256":_digest(data)}
    _write(root/"fixture.json",m)
    return {"mode":MODE,"status":"prepared","revision":state["revision"],"source_event":seq}

def mock(root):
    m,chat,cap,app,native=_load(root)
    seq=m["source_event"]
    calls=[]
    def complete(payload):
        calls.append(1)
        data=json.loads(payload["messages"][1]["content"])
        assert _digest(data)==m["input_sha256"]
        assert data["observation"]==OBSERVATION
        assert len(data["claims"])==2
        assert all(set(r)=={"record","key","topic","text","epistemic","conditions","from","until"} for r in data["claims"])
        assert payload["max_tokens"]==512 and payload["tools"][0]["function"]["strict"] is True
        old=next(r for r in data["claims"] if r["key"]=="format")
        def claim(text,conditions):
            return {"key":old["key"],"topic":old["topic"],"text":text,
                    "epistemic":"stated","conditions":conditions,"from":data["at"],"until":""}
        edits=[{"op":"replace","record":old["record"],"claim":claim("培训材料默认使用PDF。",[])},
               {"op":"add","claim":claim("编辑人员的培训材料使用DOCX。",[{"key":"recipient","value":"editor"}])}]
        return {"choices":[{"finish_reason":"tool_calls","message":{"content":None,
                "tool_calls":[{"type":"function","id":"offline-fixture","function":{
                    "name":FUNCTION_NAME,"arguments":encode({"edits":edits,"nonpersistent":["current_turn","redundant"]})}}]}}]}
    # No fake billing counts: the simulated response contains no usage.
    result=native.infer(seq,complete,authorize=yes)
    assert result["status"] in ("done","cached")
    if result["status"]=="done":assert result["proposal_status"]=="preview" and calls==[1]
    else:assert not calls
    assert _digest(cap.get(m["target"]))==m["base_sha256"]
    return {"mode":MODE,"status":result["status"],"mock_transport_calls":len(calls),"applied":False}

def review(root):
    m,chat,cap,app,native=_load(root)
    p=native.preview(m["source_event"],authorize=yes)
    assert p["input_sha256"]==m["input_sha256"]
    assert p["revision"]==3 and p["semantic_quality"]=="not_evaluated"
    assert _digest(cap.get(m["target"]))==m["base_sha256"]
    return {"mode":MODE,"status":"pending_explicit_fixture_approval",
            "review_digest":p["native_review_digest"],"preview":p["after"]}

def apply(root,digest):
    m,chat,cap,app,native=_load(root)
    r=native.apply(m["source_event"],digest,approved=True,authorize=yes)
    assert r["status"]=="applied" and r["revision"]==3
    state=cap.get(m["target"])
    assert _digest(state)==r["state_sha256"]
    saved={"mode":MODE,"review_digest":digest,"receipt":r,"state_sha256":_digest(state),
           "history_sha256":_digest(cap.history(m["target"]))}
    path=root/"applied.json"
    if path.exists():
        if json.loads(path.read_text())!=saved:raise Conflict("fixture receipt changed")
    else:_write(path,saved)
    return {"mode":MODE,"status":r["status"],"revision":r["revision"]}

def verify(root):
    m,chat,cap,app,native=_load(root)
    saved=json.loads((root/"applied.json").read_text())
    assert saved["mode"]==MODE
    r=native.apply(m["source_event"],saved["review_digest"],approved=True,authorize=yes)
    assert r==saved["receipt"] and r["native_call"]["native_review_digest"]==saved["review_digest"]
    state=cap.get(m["target"]);records=state["attrs"]["records"]
    assert state["revision"]==3 and len(records)==4
    assert _digest(state)==saved["state_sha256"] and _digest(cap.history(m["target"]))==saved["history_sha256"]
    assert records[0]["text"]=="培训材料默认使用HTML。" and records[0]["until"] is not None
    assert records[0]["closed_by"]["source_event"]==m["source_event"]
    assert records[1]["text"]=="保留原图。"
    assert all(x["evidence_id"]==m["observation"]["id"] for x in records[2:])
    voc=ScopeVocabulary({"training":{"recipient":{"aliases":[],"values":{"editor":[],"ordinary":[]}}}})
    at=records[2]["from"];selected={}
    for value in ("editor","ordinary"):
        q=app.select(vocabulary=voc,topics=["training"],at=at,contexts={"training":{"recipient":value}},authorize=yes)
        selected[value]=next(x["text"] for x in q["claims"] if x["key"]=="format")
    assert selected=={"editor":"编辑人员的培训材料使用DOCX。","ordinary":"培训材料默认使用PDF。"}
    unknown=app.select(vocabulary=voc,topics=["training"],at=at,contexts={"training":{}},authorize=yes)
    assert any(x["key"]=="format" and x["reason"]=="incomplete_context" for x in unknown["blocked"])
    with app.store.transaction(write=False) as db:
        calls=db.execute("SELECT status,result FROM model_calls WHERE slot=?",(SLOT,)).fetchall()
        assert len(calls)==1 and calls[0]["status"]=="done"
        result=json.loads(calls[0]["result"])
        assert result["usage"]=={} and _digest(result)==r["native_call"]["result_sha256"]
        assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
    with chat.store.transaction(write=False) as db:
        assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
    assert chat.store.list()==[]
    return {"mode":MODE,"status":"verified","revision":3,"records":4,"mock_calls":1,
            "provider_calls":0,"selected":selected,"missing_condition":"blocked","integrity":"ok"}

if __name__=="__main__":
    mode,path,*args=sys.argv[1:]
    functions={"prepare":prepare,"mock":mock,"review":review,"apply":apply,"verify":verify}
    if mode not in functions or len(args)!=(1 if mode=="apply" else 0):
        raise ValueError("explicit fixture stage and exact review digest required")
    print(json.dumps(functions[mode](Path(path),*args),ensure_ascii=False))
