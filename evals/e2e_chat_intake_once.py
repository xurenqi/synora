"""Bounded real chat-to-native-intake experiment; no native transport assumed.

Reuse the tested isolated chat bridge, Qwen role client, existing intake
and call ledger. A single frozen synthetic human message is allowed.
Never authorize a native call or apply any claim in this phase.
"""
import asyncio
import sys
from pathlib import Path
from datetime import datetime,timezone
from synora.chat import Chat
from synora.store import Store,Conflict,encode
from synora.cognition import CognitiveSpaces
from synora.claim_application import KIND,EMPTY
from synora.claim_chat_intake import ClaimChatIntake
from synora.claim_context import ScopedClaimContext
from synora.scope_vocabulary_store import VocabularyStore
from synora.scope_vocabulary_history import VocabularyHistory
from synora.chat_choices import ChatChoices
from synora.chat_autonomy import Autonomy
from synora.chat_observation import _PREFIX
from synora.chat_router import ChatRouter
from synora.runtime import Runtime
from synora.calls import call_fingerprint
from synora.claim_proposal import _digest
from synora.claim_native_probe import _save
from synora.shared_model_gateway import grant_active
from synora.local_model_probe import _private_dir
from evals.one_pass_context import prepare
from evals.context_request_trial import Provider,payload,read,yes
from evals.context_wire_pairs import failure_category
from evals.qwen_semantic_review_once import check_client
sys.path.insert(0,str(Path(__file__).resolve().parents[1]/"tests"))
from test_one_pass_chat_source import TrialPrivate

MESSAGE="请记住，今后每周报告的固定代号是雾松64。以后我问每周报告代号，就用这个。"
MARKER="雾松64"
def build(root,meta,provider):
    chat=Chat(Store(root/"chat.db"));spaces=CognitiveSpaces(chat,root/"private")
    ai=meta["identity"];human=meta["human"];room=meta["room"];v=VocabularyStore(spaces,ai)
    policy={"room":room,"human":human,"after_chat_event":0,"principals":[provider.name]}
    choices=ChatChoices(chat,policy,ai);auto=Autonomy(choices);choices.autonomy=auto
    queue=ClaimChatIntake(chat,spaces,{"room":room,"human":human,"after_chat_event":0,
        "target":meta["target"],"max_input_bytes":8192,"ttl_seconds":3600,
        "max_pending":8,"max_message_bytes":2048},choices=choices,vocabulary=v)
    bindings={ai:provider.name};private=TrialPrivate(chat,bindings,{provider.name:provider},
        {"root":str(root/"private"),"rooms":{}})
    private.autonomy=auto;private.trial_context=ScopedClaimContext(queue.app,v)
    rt=Runtime(chat.store);rt.register_provider(provider)
    router=ChatRouter(chat,rt,bindings,private=private);router.autonomy=auto;router.chat_observations=queue
    return chat,queue,router,private.trial_context,auto

def stage(root):
    root.mkdir(mode=0o700)
    chat=Chat(Store(root/"chat.db"));spaces=CognitiveSpaces(chat,root/"private")
    ai=chat.member("Synthetic E2E AI","ai");human=chat.member("Synthetic Human");room=chat.room("Synthetic private",[human,ai])
    spaces.provision(ai);cap=spaces.bind(ai,"fixture",writable=True);target=cap.create(KIND,"",EMPTY)["id"]
    v=VocabularyStore(spaces,ai);spec={"reports":{}}
    v.initialize(spec,VocabularyHistory(ai,spec).head(),approved=True,authorize=yes)
    meta={"identity":ai,"human":human,"room":room,"target":target}
    chat,q,router,ctx,auto=build(root,meta,Provider(None,None,1))
    auto.set_enabled(room,human,True)
    m=chat.send(room,human,MESSAGE,"fixed-e2e-human",target=ai)
    e=next(x for x in chat.store.events() if x["topic"]=="chat.message" and x["payload"]["message_seq"]==m["seq"])
    at=datetime.fromtimestamp(m["created"],timezone.utc).isoformat()
    p=prepare(ctx,MESSAGE,at,topics=["reports"],authorize=yes)
    req=p["messages"][:-1]+[{"role":"system","content":"Private request binding: "+p["request_sha256"]}]+p["messages"][-1:]
    assert not p["projection"]["candidates"] and not p["projection"]["blocked"]
    plan={"mode":"isolated_e2e_chat_intake","model":Provider.model,"max_calls":1,
          "meta":meta,"event":e["seq"],"message_seq":m["seq"],"at":at,
          "request":payload(req),"request_sha256":p["request_sha256"]}
    assert q.next_review() is None and not q.choices.source_allowed(e["seq"])
    _save(root/"plan.json",plan)
    print("PLAN",_digest(plan),"CALL_LIMIT",1,"STATE_REVISION",1)

def load_plan(root,expected):
    _private_dir(root);p=read(root/"plan.json")
    assert _digest(p)==expected and p["mode"]=="isolated_e2e_chat_intake" and p["max_calls"]==1
    assert p["request"]["messages"][-1]=={"role":"user","content":MESSAGE}
    return p

async def run(root,expected,complete):
    grant=Path("/etc/synora-model-access/e2e-reply-"+expected)
    if not grant_active(grant):raise PermissionError("explicit trial grant required")
    p=load_plan(root,expected)
    def fixed(request):
        if request!=p["request"] or not grant_active(grant):raise PermissionError("fixed request required")
        return complete(request)
    provider=Provider(fixed,grant,1);chat,q,router,ctx,auto=build(root,p["meta"],provider)
    with q.store.transaction(write=False) as db:
        before=_digest(q.app._state(db))
    _save(root/"started.json",{"plan":expected,"event":p["event"]})
    try:
        r=await router.handle({"seq":p["event"]})
        assert provider.count==1
        assert "reply_seq" in r
        with chat.store.transaction(write=False) as db:
            decision=db.execute("SELECT detail FROM chat_cognition_decisions WHERE event_seq=?",(p["event"],)).fetchone()[0]
            reply=db.execute("SELECT body,reply_to FROM chat_messages WHERE seq=?",(r["reply_seq"],)).fetchone()
            assert reply["reply_to"]==p["message_seq"]
            marker=MARKER in reply["body"]
        result={"status":"reply_returned","reply_seq":r["reply_seq"],"remember_decision":decision,
                "answer_marker":marker,"intake":None,"native":None}
        if decision=="yes":
            assert q.choices.source_allowed(p["event"])
            c=q.capture_selected();assert c["status"]=="pending" and c["chat_event"]==p["event"]
            a=q.drain_one();assert a["status"]=="admitted" and a["chat_event"]==p["event"]
            review=q.next_review();assert review["input"]["observation"]==_PREFIX+MESSAGE
            with q.store.transaction(write=False) as db:
                row=q.app._row(db,review["source_event"]);_,request,identity=q.native._request(db,row)
                assert q.app._input(db,row)[2]["observation"]==_PREFIX+MESSAGE
            _save(root/"native-plan.json",{"source_event":review["source_event"],"admission_event":review["admission_event"],
                "request":request,"fingerprint":call_fingerprint(q.native.binding,identity)})
            status=q.native_status(p["event"]);assert status["call_status"]=="not_started"
            result.update(intake="admitted",native="not_started",native_plan_sha256=_digest(read(root/"native-plan.json")))
        assert await router.handle({"seq":p["event"]})==r and provider.count==1
        result["replay_no_call"]=True
    except Exception as exc:
        result={"status":"stopped_unconfirmed","failure":failure_category(exc)}
    with q.store.transaction(write=False) as db:
        assert before==_digest(q.app._state(db))
    _save(root/"result.json",{**result,"plan":expected,"calls":provider.count,"state_unchanged":True})
    print("RESULT",result["status"],"CALLS",provider.count,"DECISION",result.get("remember_decision"),
          "INTAKE",result.get("intake"),"NATIVE",result.get("native"),"STATE_UNCHANGED",True)

def verify(root,expected):
    p=load_plan(root,expected);r=read(root/"result.json");assert r["plan"]==expected
    provider=Provider(None,None,1);chat,q,router,ctx,auto=build(root,p["meta"],provider)
    with q.store.transaction(write=False) as db:
        assert db.execute("PRAGMA quick_check").fetchone()[0]=="ok"
        assert q.app._state(db)["revision"]==1
        req=db.execute("SELECT * FROM private_chat_requests WHERE source_seq=?",(p["event"],)).fetchone()
        call=db.execute("SELECT * FROM model_calls WHERE event_seq=? AND slot='room-reply'",(req["event_seq"],)).fetchone() if req else None
        if call is not None:
            assert call["fingerprint"]==call_fingerprint(provider,p["request"]["messages"])
            print("REPLY_LEDGER",call["status"])
            if call["status"]=="done":
                import json
                u=json.loads(call["result"])["usage"]
                print("OBSERVED_USAGE",*[u.get(k) for k in ("prompt_tokens","completion_tokens","total_tokens")])
        assert db.execute("SELECT count(*) FROM model_calls WHERE slot='claim-native-application-v1'").fetchone()[0]==0
        assert db.execute("SELECT count(*) FROM model_calls").fetchone()[0]<=1
    if r.get("intake")=="admitted":
        review=q.next_review();n=read(root/"native-plan.json")
        assert review["source_event"]==n["source_event"] and review["admission_event"]==n["admission_event"]
        assert review["input"]["observation"]==_PREFIX+MESSAGE and _digest(n)==r["native_plan_sha256"]
        with q.store.transaction(write=False) as db:
            row=q.app._row(db,review["source_event"]);_,req,ident=q.native._request(db,row)
            assert n["request"]==req and n["fingerprint"]==call_fingerprint(q.native.binding,ident)
        assert q.native_status(p["event"])["call_status"]=="not_started"
        print("SOURCE_AND_NATIVE_REQUEST_VERIFIED",True)
    assert not grant_active(Path("/etc/synora-model-access/e2e-reply-"+expected))
    print("RESULT_DIGEST",_digest(r),"MARKER",r.get("answer_marker"),"REPLAY",r.get("replay_no_call"),"NATIVE_CALLS",0,"STATE_REVISION",1)

if __name__=="__main__":
    mode=sys.argv[1];root=Path(sys.argv[2])
    assert root.is_absolute() and root.name=="trial" and root.parent.name.startswith("synora-e2e-reply.")
    if mode=="stage":stage(root)
    elif mode=="check":
        expected=sys.argv[3];load_plan(root,expected)
        try:asyncio.run(run(root,expected,lambda _:None))
        except PermissionError:pass
        else:raise AssertionError("no grant accepted")
        assert callable(check_client());print("NO_GRANT_REJECTED",True,"CALLS",0)
    elif mode=="run":
        expected=sys.argv[3];assert grant_active(Path("/etc/synora-model-access/e2e-reply-"+expected))
        asyncio.run(run(root,expected,check_client()))
    elif mode=="verify":verify(root,sys.argv[3])
    else:raise ValueError("fixed mode required")
