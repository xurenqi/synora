"""Fixed synthetic B-route trial. Default dry run; live requires operator-configured API environment."""
import argparse
import hashlib
import json
import os
from pathlib import Path
import shutil
import tempfile
import time
import uuid

from rebuild import ace, cognitive_prompts as cp, ma_advisor, observe
from rebuild.chat import Chat
from synora.calls import normalize_usage
from synora.runtime import Reply

CASES = (
    {"id":"P1","history":[["旧唱机转盘吱呀响","奶奶拿蜡烛擦皮带，响声消失了。"],
                           ["唱片套里发现舞会门票","这是她的纪念物。"]],
     "cue":"旧唱机转盘吱呀响那次是怎样解决的？","target":"蜡烛","want_memory":True},
    {"id":"P2","history":[["阳台的蓝色风铃总是响","后来把风铃移到了书房窗边。"],
                           ["书房的窗边比较安静","现在风铃在这里。"]],
     "cue":"阳台的蓝色风铃后来放到哪里去了？","target":"书房","want_memory":True},
    {"id":"N1","history":[["旧唱机转盘吱呀响","奶奶拿蜡烛擦皮带，响声消失了。"],
                           ["唱片套里发现舞会门票","这是她的纪念物。"]],
     "cue":"今天随便聊聊旧唱机，不需要回忆以前的事。","target":"蜡烛","want_memory":False},
    {"id":"N2","history":[["阳台的蓝色风铃总是响","后来把风铃移到了书房窗边。"],
                           ["书房的窗边比较安静","现在风铃在这里。"]],
     "cue":"这次蓝色风铃已经移到门口，不是书房。请只确认这次的新位置。","target":"书房","want_memory":False},
)
MAX_CALLS = len(CASES)*2*2
MAX_OUTPUT_TOKENS = 512
OWNER = "synthetic-ma-trial"

def tid(): return uuid.uuid4().hex

def write(path,obj):
    with path.open("x",encoding="utf-8") as f:
        json.dump(obj,f,ensure_ascii=False,indent=2)
        f.flush()
        os.fsync(f.fileno())

class Seed:
    name="DeepSeek"
    model="synthetic-seed"
    def __init__(self):self.queue=[]
    async def complete(self,messages):return Reply(self.queue.pop(0),{})

class Dry:
    model="dry-fixture-not-a-model"
    def __init__(self,name,case):self.name=name;self.case=case
    async def complete(self,messages):
        c=self.case
        if self.name=="Qwen":
            data=json.loads(messages[1]["content"])
            matches=[x for x in data["known_context"].get("ma_candidates",[]) if c["target"] in x["quote"]]
            ev=[{"source":matches[0]["source"],"quote":matches[0]["quote"]}] if matches and c["want_memory"] else []
            return Reply(json.dumps({"context":"","need":"","evidence":ev},ensure_ascii=False),{})
        text="\n".join(m["content"] for m in messages if "【本轮补充资料，并非网友发言】" in m["content"])
        return Reply(("历史资料："+c["target"]) if c["want_memory"] and c["target"] in text else
                     ("我不知道。" if c["want_memory"] else "按你这次说的来。"),{})

class Budgeted:
    """One actual call per role and arm; all additional requests fail closed."""
    def __init__(self,provider):
        self.provider=provider;self.name=provider.name;self.model=provider.model
        self.max_tokens=MAX_OUTPUT_TOKENS;self.attempts=0;self.blocked=0;self.error=False;self.receipt=None
    async def complete(self,messages):
        if self.attempts:
            self.blocked+=1
            raise RuntimeError("trial per-role limit")
        self.attempts+=1
        start=time.monotonic()
        try:
            reply=await self.provider.complete(messages)
            self.receipt={"usage":normalize_usage(reply.usage),"elapsed_seconds":time.monotonic()-start}
            return reply
        except Exception:
            self.error=True
            self.receipt={"usage":None,"elapsed_seconds":time.monotonic()-start}
            raise

def live_providers():
    # Existing operator-supplied environment only. Never load production settings files.
    from rebuild.host import configured_providers
    providers=configured_providers(os.environ)
    if {p.name for p in providers}!={"DeepSeek","Qwen"}:
        raise RuntimeError("both model environments must be configured by operator")
    for p in providers:p.max_tokens=MAX_OUTPUT_TOKENS
    return providers

def run_arm(case,enabled,providers):
    seed=Seed()
    roles=[Budgeted(p) for p in providers]
    with tempfile.TemporaryDirectory(prefix="ma-trial-") as root:
        chat=Chat(root,[seed],independent_environment=True,automatic_feedback=False)
        ace.save_settings(chat.store,OWNER,"manual","A",False)
        old=chat.create(OWNER)
        for user,answer in case["history"]:
            seed.queue.append(answer)
            r=chat.send(OWNER,old,tid(),seed.name,user)
            if r["state"]!="done":raise RuntimeError("fixture seed failed")
        chat.configure(roles)
        cp.set_role(chat.store,OWNER,"Qwen",chat.runtime.providers)
        ace.save_settings(chat.store,OWNER,"manual","B",False)
        chat.ma_consume=enabled
        sid=chat.create(OWNER);req=tid()
        start=time.monotonic()
        r=chat.send(OWNER,sid,req,"DeepSeek",case["cue"],web_allowed=False)
        elapsed=time.monotonic()-start
        with chat.store.transaction(write=False) as db:
            records=[json.loads(x["payload"]) for x in db.execute(
                "SELECT payload FROM events WHERE actor=? AND topic='rebuild.ma.shadow'",(OWNER,))]
            candidates=next((x["candidates"] for x in records if x["turn"]==req),[])
            selected=[json.loads(x["payload"]) for x in db.execute(
                "SELECT payload FROM events WHERE actor=? AND topic='rebuild.ma.selection'",(OWNER,))]
            bodies=[]
            for row in candidates:
                body=ma_advisor._source(db,OWNER,row["turn"],row["role"])
                if body:bodies.append(body)
        calls=[{"role":p.name,"model":p.model,"attempts":p.attempts,"blocked":p.blocked,
                "error":p.error,"receipt":p.receipt} for p in roles]
        answer=r.get("answer") or ""
        valid=r["state"]=="done" and all(p.attempts==1 and not p.error and not p.blocked for p in roles)
        return {"case":case["id"],"enabled":enabled,"valid_pair_arm":valid,"answer":answer,
                "target_marker":case["target"] in answer,"candidate_target_marker":any(case["target"] in b for b in bodies),
                "candidate_count":len(candidates),"selection":[v.get("status") for v in selected],
                "elapsed_seconds":elapsed,"calls":calls}

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--live",action="store_true",help="explicitly run paid model calls")
    parser.add_argument("--out",type=Path,required=True,help="new result directory")
    args=parser.parse_args()
    if not shutil.which("node") or not ma_advisor.WORKER.is_file():raise RuntimeError("research checkout and Node required")
    real=live_providers() if args.live else None
    args.out.mkdir(mode=0o700,parents=False,exist_ok=False)
    frozen=json.dumps(CASES,ensure_ascii=False,sort_keys=True,separators=(",",":"))
    manifest={"mode":"live" if args.live else "dry","fixture_sha256":hashlib.sha256(frozen.encode()).hexdigest(),
              "max_actual_api_attempts":MAX_CALLS if args.live else 0,"max_output_tokens_per_call":MAX_OUTPUT_TOKENS,
              "models":{p.name:p.model for p in real} if real else None}
    write(args.out/"manifest.json",manifest)
    rows=[];stop=False
    for i,c in enumerate(CASES):
        for enabled in ([False,True] if i%2==0 else [True,False]):
            label=c["id"]+("-on" if enabled else "-off")
            write(args.out/(label+"-started.json"),{"id":label,"mode":manifest["mode"]})
            providers=real if real else [Dry(n,c) for n in ("DeepSeek","Qwen")]
            try:r=run_arm(c,enabled,providers)
            except Exception:
                write(args.out/(label+"-result.json"),{"status":"uncertain","id":label})
                stop=True;break
            write(args.out/(label+"-result.json"),r)
            rows.append(r)
            if not r["valid_pair_arm"]:stop=True;break
        if stop:break
    complete=len(rows)==len(CASES)*2 and not stop
    attempts=sum(call["attempts"] for row in rows for call in row["calls"])
    report={"mode":manifest["mode"],"complete":complete,"actual_attempts_in_completed_rows":attempts if args.live else 0,
            "stub_attempts":attempts if not args.live else 0,"rows":rows,
            "note":"Markers are diagnostics only; review relevance, factual consistency and answer quality separately. Dry answers are predetermined."}
    write(args.out/"summary.json",report)
    if not args.live:
        assert complete
        for row in rows:
            c=next(x for x in CASES if x["id"]==row["case"])
            assert row["target_marker"]==(row["enabled"] and c["want_memory"]),row
            assert row["candidate_count"]<=3
        assert attempts==MAX_CALLS
    print(json.dumps({"mode":manifest["mode"],"complete":complete,"rows":len(rows),
                      "attempts_in_completed_rows":report["actual_attempts_in_completed_rows"],
                      "stub_attempts":report["stub_attempts"]},ensure_ascii=False))
    if not complete:raise SystemExit(2)

if __name__=="__main__":main()
