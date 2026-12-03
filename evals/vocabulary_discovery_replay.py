"""Offline application of retained real discovery results, not live inference.

Each case uses a separate experimental identity and a synthetic upstream
claim. No native model call rows or usage rows are fabricated. The existing
impact and claim transactions are used; a distinct replay audit event binds
the original discovery receipt and the synthetic application receipt.
"""
from pathlib import Path
import json
from copy import deepcopy
from synora.claim_proposal import _digest
from synora.claim_native_probe import _save
from synora.chat import Chat
from synora.store import Store,Conflict,encode
from synora.cognition import CognitiveSpaces
from synora.claim_application import ClaimApplication,KIND,EMPTY
from synora.scope_vocabulary_history import VocabularyHistory
from synora.scope_vocabulary_store import VocabularyStore
from synora.scope_vocabulary_impact import VocabularyImpactReview,IMPACT_TOPIC
from synora.claim_vocabulary_review import _check_after
from synora.vocabulary_discovery import _extend
from synora.scope_vocabulary import ScopeVocabulary,UnknownScope
from evals.vocabulary_discovery_wire_pairs import cases,plan,references

SOURCE=Path("/home/ubuntu/synora-discovery-pairs.kY4r0o")
PLAN="f4ddaf77f1c557589f904d87a1a73b9b4a99708a253c9ebbb5aae9fcd3baf3c8"
REF="9bd96b826e0f0368c16e91cb83c75562bc09ecc9b6a7c5cee80d0358bdeb8096"
REVIEW="f9c4731311e96c082f0c2f12fc5ec312db8fee2be44729e059cce2badbe26c26"
SOURCE_TAG="synthetic-discovery-replay"
AUDIT="cognition.discovery.detached_replay"
def yes():return True
def read(p):return json.loads(p.read_text())

def source_rows():
    p=read(SOURCE/"execution-plan.json");refs=read(SOURCE/"review-reference.json")
    review=read(SOURCE/"real-pairs/paired-review.json")
    assert p==plan() and _digest(p)==PLAN
    assert refs==references() and _digest(refs)==REF
    assert _digest(review)==REVIEW and review["plan_sha256"]==PLAN and review["reference_sha256"]==REF
    reqs={r["id"]:r for r in p["requests"]}
    out=[]
    for c in cases():
        i=c["id"]+"-compact-v1"
        row=next(x for x in review["rows"] if x["id"]==i)
        req=reqs[i];r=read(SOURCE/"real-pairs"/(i+"-result.json"))
        assert read(SOURCE/"real-pairs"/(i+"-started.json"))=={k:req[k] for k in ("id","request_sha256")}
        assert _digest(r)==row["receipt_sha256"] and r["request_sha256"]==_digest(req["request"])
        assert r["id"]==i and r["status"]=="provider_returned" and r["production_write"] is False
        assert row["valid"] is True and row["match"] is True and r["diagnostic"] is None
        d=r["discovery"];spec,uncertain=_extend(c["data"],d["items"])
        assert d["spec"]==spec and d["uncertain"]==uncertain
        assert d["status"]==("uncertain" if uncertain else "candidate")
        x=d["items"][0];ref=refs[c["id"]]
        assert all(x[k]==ref[k] for k in ("kind","canonical_dimension","canonical_value"))
        # Mechanical checks of reference and verbatim evidence. This is a
        # trusted synthetic fixture approval, not an independent semantic score.
        out.append((c,r,spec))
    return out

def handles(root,case_id,meta=None):
    folder=root/case_id
    if meta is None:folder.mkdir(mode=0o700)
    chat=Chat(Store(folder/"chat.db"))
    ai=chat.member("Detached replay "+case_id,"ai") if meta is None else meta["identity"]
    spaces=CognitiveSpaces(chat,folder/"private")
    if meta is None:spaces.provision(ai)
    cap=spaces.bind(ai,SOURCE_TAG,writable=True)
    target=cap.create(KIND,"",EMPTY)["id"] if meta is None else meta["target"]
    app=ClaimApplication(spaces,ai,target=target,sources=[SOURCE_TAG],after_event=0)
    return ai,spaces,cap,app,VocabularyStore(spaces,ai)

def apply(root):
    root.mkdir(mode=0o700)
    for c,r,spec in source_rows():
        i=c["id"];data=c["data"];ai,spaces,cap,app,v=handles(root,i)
        genesis=v.initialize(data["vocabulary"],VocabularyHistory(ai,data["vocabulary"]).head(),approved=True,authorize=yes)
        binding={"contract":"detached-discovery-replay-v1","case":i,
            "real_discovery_receipt_sha256":_digest(r),"real_request_sha256":r["request_sha256"],
            "frozen_plan_sha256":PLAN,"frozen_review_sha256":REVIEW,
            "synthetic_upstream_sha256":_digest(data),"new_model_calls":0}
        meta={"identity":ai,"target":app.target,"binding":binding,"genesis":genesis}
        before=cap.get(app.target)
        if r["discovery"]["status"]=="uncertain":
            assert spec==data["vocabulary"]
            assert cap.get(app.target)==before and v.read(authorize=yes)["snapshot"]["revision"]==1
            meta.update(status="uncertain_not_applied")
        else:
            impact=VocabularyImpactReview(v)
            report=impact.preview(spec,reviewer="synthetic-reference-replay",
                evidence=encode(binding),authorize=yes)
            assert not any(t["hard_blocks"] for t in report["review"]["targets"])
            assert cap.get(app.target)==before
            try:impact.commit(report,report["review_digest"],approved=False,authorize=yes)
            except PermissionError:pass
            else:raise AssertionError("approval bypass")
            assert v.read(authorize=yes)["head_sha256"]==genesis["head_sha256"]
            # Verify original source again immediately before trusted commit.
            assert _digest(read(SOURCE/"real-pairs"/(r["id"]+"-result.json")))==binding["real_discovery_receipt_sha256"]
            vr=impact.commit(report,report["review_digest"],approved=True,authorize=yes)
            assert vr["snapshot"]["revision"]==2 and cap.get(app.target)==before
            b=spaces.record_evidence(ai,"observation",data["observation"],source=SOURCE_TAG)
            seq=next(e["seq"] for e in cap.events() if e["topic"]=="block.changed" and e["payload"]["id"]==b["id"])
            app.admit(seq,authorize=yes);admitted=app.input(seq,authorize=yes)
            # Local observation time is the replay admission time, not the
            # frozen original timestamp. Original upstream remains hash-bound.
            claim={**deepcopy(data["claims"][0]),"from":admitted["at"]}
            proposal=encode({"edits":[{"op":"add","claim":claim}],"nonpersistent":[]})
            p=app.preview(seq,proposal,authorize=yes)
            try:app.apply(seq,proposal,p["review_digest"],approved=False,authorize=yes)
            except PermissionError:pass
            else:raise AssertionError("claim approval bypass")
            with app.store.transaction() as db:
                h=v._load(db)
                assert h.head()==vr["head_sha256"]
                assert _digest(read(SOURCE/"real-pairs"/(r["id"]+"-result.json")))==binding["real_discovery_receipt_sha256"]
                event=db.execute("select payload from events where seq=? and topic=?",(vr["impact_event"],IMPACT_TOPIC)).fetchone()
                audit=json.loads(event[0])
                assert audit["review"]==report["review"] and audit["review_digest"]==report["review_digest"]
                assert json.loads(h.current()["change"]["evidence"])==binding
                row=app._row(db,seq);q=app._preview(db,row,proposal)
                assert q==p
                assert not _check_after([],q["after"]["records"],q["proposal"]["proposal"]["edits"],h.vocabulary(),admitted["at"])
                cr=app._apply(db,seq,proposal,p["review_digest"],authorize=yes)
                replay=app.store._event(db,AUDIT,{**binding,"vocabulary_head":h.head(),
                    "impact_event":vr["impact_event"],"claim_receipt_sha256":_digest(cr),
                    "claim_review_digest":p["review_digest"],"source_event":seq,
                    "local_observation_at":admitted["at"]},"operator:detached-replay")
            assert cr["revision"]==2 and cr["status"]=="applied"
            meta.update(status="applied",source_event=seq,at=admitted["at"],proposal=proposal,
                claim_review_digest=p["review_digest"],claim_receipt=cr,impact_event=vr["impact_event"],
                vocabulary_head=vr["head_sha256"],replay_event=replay)
        _save(root/i/"replay-meta.json",meta)
        print(i,meta["status"])
    print("APPLY_COMPLETE",5,"NEW_MODEL_CALLS",0)

def reopen(root):
    for c,r,spec in source_rows():
        i=c["id"];data=c["data"];meta=read(root/i/"replay-meta.json")
        ai,spaces,cap,app,v=handles(root,i,meta)
        assert meta["binding"]["real_discovery_receipt_sha256"]==_digest(r)
        assert meta["binding"]["synthetic_upstream_sha256"]==_digest(data)
        state=cap.get(app.target);history=v.read(authorize=yes)
        with app.store.transaction(write=False) as db:
            assert db.execute("pragma quick_check").fetchone()[0]=="ok"
            tables={x[0] for x in db.execute("select name from sqlite_master where type='table'")}
            for name in ("model_calls","usage"):
                if name in tables:assert db.execute("select count(*) from "+name).fetchone()[0]==0
            if meta["status"]=="applied":
                audit=json.loads(db.execute("select payload from events where seq=? and topic=?",(meta["replay_event"],AUDIT)).fetchone()[0])
                assert audit["claim_receipt_sha256"]==_digest(meta["claim_receipt"])
                assert all(audit[k]==v for k,v in meta["binding"].items())
            else:
                assert db.execute("select count(*) from events where topic=?",(AUDIT,)).fetchone()[0]==0
                assert db.execute("select count(*) from claim_applications_v1").fetchone()[0]==0
        if meta["status"]=="uncertain_not_applied":
            assert state["revision"]==1 and state["attrs"]==EMPTY and len(history["history"])==1
            assert history["snapshot"]["spec"]==data["vocabulary"]
            print(i,"ABSTENTION_PRESERVED")
            continue
        assert state["revision"]==2 and len(history["history"])==2
        assert history["head_sha256"]==meta["vocabulary_head"] and history["snapshot"]["spec"]==spec
        assert _digest(state)==meta["claim_receipt"]["state_sha256"]
        assert app.apply(meta["source_event"],meta["proposal"],meta["claim_review_digest"],approved=True,authorize=yes)==meta["claim_receipt"]
        try:app.apply(meta["source_event"],meta["proposal"],"wrong",approved=True,authorize=yes)
        except Conflict:pass
        else:raise AssertionError("incorrect retry digest accepted")
        old=ScopeVocabulary(history["history"][0]["spec"]);new=ScopeVocabulary(spec)
        pair=data["unknown"][0];x=r["discovery"]["items"][0]
        def select(v,ctx):
            return app.select(vocabulary=v,topics=[pair["topic"]],at=meta["at"],contexts={pair["topic"]:ctx},authorize=yes)
        raw={pair["dimension"]:pair["value"]};canonical={x["canonical_dimension"]:x["canonical_value"]}
        for ctx in (raw,canonical):
            got=select(new,ctx)
            assert len(got["claims"])==1 and got["claims"][0]["text"]==data["claims"][0]["text"]
        assert select(old,canonical)["claims"]==[]
        assert select(new,{})["claims"]==[]
        assert cap.get(app.target)==state
        print(i,"REOPEN_RETRIEVAL_OK","RAW_CANONICAL_HISTORY_MISSING_CONTEXT_RETRY")
    print("REOPEN_COMPLETE",5,"NEW_MODEL_CALLS",0)

if __name__=="__main__":
    import sys
    mode,root=sys.argv[1:];root=Path(root)
    assert root.is_absolute() and root.name=="detached-replay" and root.parent.name.startswith("synora-discovery-replay.")
    {"apply":apply,"reopen":reopen}[mode](root)
