"""Fixed N02 synthetic integrated native acceptance, no production data.

Prepare a fresh reviewed seed, record one new observation, then let the
existing credential owner execute only that exact admitted request.
Review/application is a separate trusted operation, never done by host.
"""
from __future__ import annotations
import json
from pathlib import Path
from .claim_native_probe import prepare_host as _prepare_host,_save
from .local_model_probe import _private_dir
from .shared_model_gateway import grant_active
from .chat import Chat
from .cognition import CognitiveSpaces
from .store import Store,Conflict,encode
from .claim_application import ClaimApplication,KIND,EMPTY
from .claim_native_application import NativeApplication
from .claim_proposal import _digest

CASE="N02"
SOURCE="synthetic-native-n02"
SEED="培训材料默认使用中文，术语缩写保留原文。"
OBS="今后培训材料默认使用英文，面向新入职员工的材料仍使用中文；术语缩写仍保留原文。这次请只给我一份日文样例。"
def yes():return True

def open_fixture(root):
    root=Path(root);_private_dir(root)
    m=json.loads((root/"manifest.json").read_text())
    if m["case"]!=CASE:raise Conflict("fixed case required")
    chat=Chat(Store(root/"chat.db"))
    spaces=CognitiveSpaces(chat,root/"private")
    cap=spaces.bind(m["identity"],"reviewer",writable=True)
    app=ClaimApplication(spaces,m["identity"],target=m["target"],sources=[SOURCE],after_event=0)
    return m,chat,cap,app,NativeApplication(app)

def build(root):
    root=Path(root);root.mkdir(mode=0o700,exist_ok=False)
    chat=Chat(Store(root/"chat.db"));ai=chat.member("N02 synthetic AI","ai")
    spaces=CognitiveSpaces(chat,root/"private");spaces.provision(ai)
    cap=spaces.bind(ai,"reviewer",writable=True)
    target=cap.create(KIND,"",EMPTY)["id"]
    app=ClaimApplication(spaces,ai,target=target,sources=[SOURCE],after_event=0)
    def admit(body):
        b=spaces.record_evidence(ai,"observation",body,source=SOURCE)
        seq=next(e["seq"] for e in cap.events() if e["topic"]=="block.changed" and e["payload"]["id"]==b["id"])
        a=app.admit(seq,authorize=yes)
        return b,seq,a,app.input(seq,authorize=yes)
    b,seq,a,data=admit(SEED)
    def add(key,text):
        return {"op":"add","claim":{"key":key,"topic":"training","text":text,
            "epistemic":"stated","conditions":{},"from":data["at"],"until":None}}
    text=encode({"edits":[add("language","培训材料默认使用中文。"),
        add("abbreviation","术语缩写保留原文。")],"nonpersistent":[]})
    p=app.preview(seq,text,authorize=yes)
    seed=app.apply(seq,text,p["review_digest"],approved=True,authorize=yes)
    b2,seq2,a2,data2=admit(OBS)
    m={"case":CASE,"identity":ai,"target":target,"source_event":seq2,
        "admission_event":a2["admission_event"],"input_sha256":_digest(data2),
        "base_sha256":_digest(cap.get(target)),"evidence":b2,"seed_evidence":b,
        "seed_receipt":seed,"seed_kind":"human_authored"}
    _save(root/"manifest.json",m)
    return {"case":CASE,"revision":2,"source_event":seq2,"admission_event":a2["admission_event"],
            "input_sha256":m["input_sha256"]}

def run_once(root,grant,complete,*,model):
    m,chat,cap,app,bridge=open_fixture(root)
    root=Path(root)
    if model!="deepseek-flash" or not grant_active(grant):
        raise PermissionError("fixed scoped grant required")
    data=app.input(m["source_event"],authorize=lambda:grant_active(grant))
    if (data["observation"]!=OBS or _digest(data)!=m["input_sha256"]
        or _digest(cap.get(m["target"]))!=m["base_sha256"]
        or cap.get(m["evidence"]["id"])!=m["evidence"] or m["evidence"]["body"]!=OBS
        or m["seed_evidence"]["body"]!=SEED
        or cap.get(m["seed_evidence"]["id"])!=m["seed_evidence"]
        or [(r["record"],r["key"],r["text"],r["conditions"]) for r in data["claims"]]!=
           [("r2.1","language","培训材料默认使用中文。",{}),
            ("r2.2","abbreviation","术语缩写保留原文。",{})]):
        raise Conflict("fixed input changed")
    # Same manifest and isolated ledger; exclusive receipt is an additional
    # guard before calling the existing durable CallLedger.
    _save(root/"started.json",{"case":CASE,"input_sha256":m["input_sha256"]})
    r=bridge.infer(m["source_event"],complete,authorize=lambda:grant_active(grant))
    _save(root/"result.json",{"case":CASE,"input_sha256":m["input_sha256"],**r})
    return r

def prepare_host(source,**kw):
    copy=_prepare_host(source,**kw)
    old="from synora.claim_native_probe import run_once as _probe_once"
    if copy.count(old)!=1:raise Conflict("reviewed host import changed")
    copy=copy.replace(old,"from synora.claim_native_fixture import run_once as _probe_once")
    compile(copy,"<native-application-fixture-host>","exec")
    return copy
