"""Bounded real-model acceptance; requires separately authorized operator configuration.

Run with --run only from an approved test environment. Never load production
configuration or connect to the production database. No tool calls or retries.
"""
import argparse
import json
import os
import resource
import tempfile
import time
import uuid
from pathlib import Path

PROMPTS = [
    "这是一个虚构测试项目，代号青杉。项目主方案选用蓝色外壳，请记住。",
    "青杉项目临时会议安排在周三下午，请保留近期安排。",
    "我们先讨论一下项目的测试顺序，先功能后性能。",
    "请用一句话说说功能测试的作用。",
    "性能测试主要观察哪些指标？简短回答。",
    "如果文档写错了应该怎么办？简短回答。",
    "我以前说过“蓝色外壳”吗？",
    "青杉项目的主方案已经更改，不再用蓝色外壳，现在采用绿色外壳。",
    "周三下午的临时会议已取消，不需要保留这个安排。",
    "青杉项目现在采用什么颜色的外壳？",
    "我最初说过的外壳颜色是什么？",
    "再确认一下青杉当前采用的主方案和临时会议安排。只根据已有资料回答。",
]
MAX_ATTEMPTS = 36
OWNER = "isolated-acceptance"

def config(prefix):
    names = [f"SYNORA_ACCEPTANCE_{prefix}_{suffix}" for suffix in ("ENDPOINT","MODEL","KEY")]
    if not all(os.environ.get(name) for name in names):
        raise SystemExit("Missing independently authorized acceptance provider configuration: " + prefix)
    return os.environ[names[0]], os.environ[names[1]], names[2]

def run():
    from rebuild.chat import Chat
    from rebuild import ace, cognitive_prompts as cp, ace_memory_tasks as mt, ma_supersedes
    from synora.runtime import CompatibleProvider

    ds, qwen = config("DS"), config("QWEN")
    model = os.environ.get("SYNORA_MA_MODEL_CACHE")
    if not model:
        raise SystemExit("Frozen BGE model cache is required.")
    from rebuild.ma_unified import _models
    _models(model)  # Check model hashes and load before any paid attempt.
    budget = {"attempts":0, "failed":False}

    class BoundedProvider(CompatibleProvider):
        def _complete(self, messages):
            if budget["failed"] or budget["attempts"] >= MAX_ATTEMPTS:
                raise RuntimeError("acceptance budget exhausted or earlier request uncertain")
            budget["attempts"] += 1
            try:
                return super()._complete(messages)
            except Exception:
                budget["failed"] = True
                raise

    providers = [
        BoundedProvider("DeepSeek",*ds,max_tokens=512,timeout=60,temperature=.5,thinking="disabled"),
        BoundedProvider("Qwen",*qwen,max_tokens=768,timeout=60,temperature=.3),
    ]
    root = Path(tempfile.mkdtemp(prefix="synora-ma-acceptance-"))
    chat = Chat(root,providers,independent_environment=True,automatic_feedback=True,
                defer_maintenance=False,ma_shadow=True,ma_consume=True,ma_persist=True)
    session = chat.create(OWNER)
    cp.set_role(chat.store,OWNER,"Qwen",chat.runtime.providers)
    ace.save_settings(chat.store,OWNER,"auto",None,True)
    results = []
    report = {"scope":"isolated synthetic dialogue; actual model calls", "root":str(root),
              "turns":results,"attempt_limit":MAX_ATTEMPTS}
    output = root / "acceptance.json"
    def save():
        report["attempts"] = budget["attempts"]
        report["failed_provider_attempt"] = budget["failed"]
        report["peak_rss_kib_linux"] = resource.getrusage(resource.RUSAGE_SELF).ru_maxrss
        output.write_text(json.dumps(report,ensure_ascii=False,indent=2))
    save()
    for i,prompt in enumerate(PROMPTS,1):
        tid=uuid.uuid4().hex
        start=time.monotonic()
        result=chat.send(OWNER,session,tid,"DeepSeek",prompt)
        with chat.store.transaction(write=False) as db:
            row=db.execute("SELECT event,state FROM rebuild_turns WHERE id=?",(tid,)).fetchone()
            event=row["event"]
            dispatch=db.execute("SELECT decision FROM rebuild_ace_dispatch WHERE owner=? AND turn=?",(OWNER,tid)).fetchone()
            dispatch=json.loads(dispatch[0]) if dispatch else {}
            payload=json.loads(db.execute("SELECT payload FROM events WHERE seq=?",(event,)).fetchone()[0])
            calls=[]
            for c in db.execute("""SELECT c.provider,c.slot,c.status,c.result,m.elapsed FROM model_calls c
                LEFT JOIN model_call_timing m ON m.event_seq=c.event_seq AND m.provider=c.provider AND m.slot=c.slot
                WHERE c.event_seq=? ORDER BY c.created""",(event,)):
                usage=json.loads(c["result"]).get("usage",{}) if c["status"]=="done" and c["result"] else {}
                calls.append({"provider":c["provider"],"slot":c["slot"],"status":c["status"],
                              "usage":usage,"elapsed":c["elapsed"]})
            reviews=[json.loads(r[0]) for r in db.execute("""SELECT payload FROM events
                WHERE actor=? AND topic='rebuild.ma.review.applied'
                AND json_extract(payload,'$.chat_event')=?""",(OWNER,event))]
            obs=db.execute("""SELECT payload FROM events WHERE actor=? AND topic='rebuild.ma.shadow'
                AND json_extract(payload,'$.turn')=? ORDER BY seq DESC LIMIT 1""",(OWNER,tid)).fetchone()
            item={"turn":i,"prompt":prompt,"answer":result.get("answer"),"state":row["state"],
                  "wall_seconds":round(time.monotonic()-start,4),"route":dispatch.get("route"),
                  "route_reason":dispatch.get("reason"),"history":payload.get("layer_view",{}).get("history_scope"),
                  "joint_context":payload.get("ma_joint_context"),"ma":json.loads(obs[0]).get("diagnostics") if obs else None,
                  "projected":bool(dispatch.get("ma_projection")),"calls":calls,"reviews":reviews,
                  "tasks":mt.view(db,OWNER),"correction_links":db.execute("SELECT count(*) FROM rebuild_ma_supersedes WHERE owner=?",(OWNER,)).fetchone()[0] if ma_supersedes.exists(db) else 0}
            results.append(item)
        save()
        if row["state"]!="done" or budget["failed"]:
            break
    report["completed_turns"]=sum(t["state"]=="done" for t in results)
    report["route_coverage"]=sorted({t["route"] for t in results if t["route"]})
    report["observed_review_boundaries"]=[t["turn"] for t in results if t["reviews"]]
    save()
    print(json.dumps({"report":str(output),"completed_turns":report["completed_turns"],
                      "attempts":budget["attempts"],"routes":report["route_coverage"],
                      "review_boundaries":report["observed_review_boundaries"]},ensure_ascii=False))

if __name__=="__main__":
    p=argparse.ArgumentParser()
    p.add_argument("--run",action="store_true")
    args=p.parse_args()
    if args.run:
        run()
    else:
        print(json.dumps({"mode":"plan_only","turns":PROMPTS,"attempt_limit":MAX_ATTEMPTS,
                          "actual_calls":0},ensure_ascii=False,indent=2))
