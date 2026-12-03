"""Two-process persistent acceptance fixture. No network or real user data."""
from __future__ import annotations
import json
import sys
from pathlib import Path
from synora.chat import Chat
from synora.cognition import CognitiveSpaces
from synora.store import Store,encode
from synora.claim_application import ClaimApplication,KIND,EMPTY
from synora.claim_proposal import _digest
from synora.scope_vocabulary import ScopeVocabulary

def yes():return True

def bind(root,identity,target):
    chat=Chat(Store(root/"chat.db"))
    spaces=CognitiveSpaces(chat,root/"private")
    cap=spaces.bind(identity,"fixture",writable=True)
    app=ClaimApplication(spaces,identity,target=target,sources=["fixture"],after_event=0)
    return chat,spaces,cap,app

def build(root):
    root.mkdir(mode=0o700,exist_ok=False)
    chat=Chat(Store(root/"chat.db"));identity=chat.member("Fixture AI","ai")
    spaces=CognitiveSpaces(chat,root/"private");spaces.provision(identity)
    cap=spaces.bind(identity,"fixture",writable=True)
    target=cap.create(KIND,"",EMPTY)["id"]
    app=ClaimApplication(spaces,identity,target=target,sources=["fixture"],after_event=0)
    receipts=[];evidence=[]
    def observe(body):
        b=spaces.record_evidence(identity,"observation",body,source="fixture")
        seq=next(e["seq"] for e in cap.events() if e["topic"]=="block.changed" and e["payload"]["id"]==b["id"])
        a=app.admit(seq,authorize=yes)
        evidence.append({"block":b,"source_event":seq,"admission":a})
        return seq,app.input(seq,authorize=yes)
    def claim(data,key,text,conditions=None):
        return {"key":key,"topic":"reports","text":text,"epistemic":"stated",
                "conditions":conditions or {},"from":data["at"],"until":None}
    def commit(seq,edits,labels):
        text=encode({"edits":edits,"nonpersistent":labels})
        p=app.preview(seq,text,authorize=yes)
        r=app.apply(seq,text,p["review_digest"],approved=True,authorize=yes)
        receipts.append({"source_event":seq,"text":text,"review_digest":p["review_digest"],"receipt":r})
    s,d=observe("今后巡检报告默认用CSV，保留原始记录。")
    commit(s,[{"op":"add","claim":claim(d,"format","巡检报告默认用CSV。")},
              {"op":"add","claim":claim(d,"retention","保留原始记录。")}],[])
    s,d=observe("今后巡检报告默认用XLSX，审计用CSV。这次给一份PDF样例。")
    commit(s,[{"op":"replace","record":"r2.1","claim":claim(d,"format","巡检报告默认用XLSX。")},
              {"op":"add","claim":claim(d,"format","审计报告用CSV。",{"use":"audit"})}],["current_turn"])
    s,d=observe("今天这份报告只给我一行摘要。")
    commit(s,[],["current_turn"])
    s,d=observe("这条尚未批准的测试偏好不应写入。")
    revoked=app.revoke(s,authorize=yes)
    state=cap.get(target)
    manifest={"identity":identity,"target":target,"evidence":evidence,"receipts":receipts,
              "revoked_source":s,"revoked":revoked,"state_sha256":_digest(state),
              "history_sha256":_digest(cap.history(target)),"at":d["at"],
              "fixture_proposals":"human_authored_not_model_output"}
    with (root/"manifest.json").open("x",encoding="utf-8") as f:json.dump(manifest,f,ensure_ascii=False)
    return {"revision":state["revision"],"records":len(state["attrs"]["records"]),
            "receipts":[x["receipt"]["status"] for x in receipts]+[revoked["status"]]}

def verify(root):
    m=json.loads((root/"manifest.json").read_text())
    chat,spaces,cap,app=bind(root,m["identity"],m["target"])
    state=cap.get(m["target"]);records=state["attrs"]["records"]
    assert _digest(state)==m["state_sha256"] and _digest(cap.history(m["target"]))==m["history_sha256"]
    assert state["revision"]==3 and len(records)==4
    assert records[0]["until"] is not None and records[0]["closed_by"]["source_event"]==m["evidence"][1]["source_event"]
    assert records[1]["text"]=="保留原始记录。"
    for e in m["evidence"]:assert cap.get(e["block"]["id"])==e["block"]
    for p in m["receipts"]:
        assert app.apply(p["source_event"],p["text"],p["review_digest"],approved=True,authorize=yes)==p["receipt"]
    assert app.revoke(m["revoked_source"],authorize=yes)==m["revoked"]
    assert _digest(cap.get(m["target"]))==m["state_sha256"]
    assert len(cap.history(m["target"]))==3
    assert len([e for e in cap.events() if e["topic"]=="cognition.claim.finished"])==4
    voc=ScopeVocabulary({"reports":{"use":{"aliases":[],"values":{"audit":[],"ordinary":[]}}}})
    selected={}
    for ctx in ("audit","ordinary"):
        q=app.select(vocabulary=voc,topics=["reports"],at=m["at"],contexts={"reports":{"use":ctx}},authorize=yes)
        selected[ctx]=next(x["text"] for x in q["claims"] if x["key"]=="format")
    assert selected=={"audit":"审计报告用CSV。","ordinary":"巡检报告默认用XLSX。"}
    q=app.select(vocabulary=voc,topics=["reports"],at=m["at"],contexts={"reports":{}},authorize=yes)
    assert any(x["key"]=="format" and x["reason"]=="incomplete_context" for x in q["blocked"])
    with app.store.transaction(write=False) as db:
        assert db.execute("pragma quick_check").fetchone()[0]=="ok"
        assert db.execute("select count(*) from claim_applications_v1").fetchone()[0]==4
    with chat.store.transaction(write=False) as db:assert db.execute("pragma quick_check").fetchone()[0]=="ok"
    assert chat.store.list()==[]
    return {"revision":state["revision"],"historical_records":len(records),"observations":len(m["evidence"]),
            "terminal_receipts":4,"state_sha256":m["state_sha256"],"selected":selected,
            "missing_condition":"blocked","integrity":"ok","fixture_proposals":m["fixture_proposals"]}

if __name__=="__main__":
    mode,path=sys.argv[1:]
    if mode not in ("build","verify"):raise ValueError("explicit fixture mode required")
    print(json.dumps((build if mode=="build" else verify)(Path(path)),ensure_ascii=False))
