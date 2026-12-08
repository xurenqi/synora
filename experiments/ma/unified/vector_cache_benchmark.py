"""Target-machine benchmark of owner-scoped BGE history reuse. No paid APIs."""
import argparse
import json
import os
import resource
import statistics
import time

import numpy as np
from rebuild import ma_unified

def check_scope(encoder):
    rows = [{"id":"a","parent":"","text":"虚构记录甲"}]
    encoder.begin_history("fixture-a", rows)
    x = encoder.encode([rows[0]["text"]])
    encoder.end_history()
    before = encoder.total_encoded
    encoder.begin_history("fixture-a", rows)
    np.testing.assert_allclose(x,encoder.encode([rows[0]["text"]]),rtol=1e-5,atol=1e-6)
    assert encoder.total_encoded == before
    encoder.end_history()
    encoder.begin_history("fixture-b", rows)
    assert not encoder._history_vectors
    encoder.encode([rows[0]["text"]])
    assert encoder.total_encoded == before + 1
    encoder.end_history()
    encoder.begin_history("fixture-b", [])
    assert not encoder._history_vectors
    encoder.end_history()

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--pairs",type=int,default=128,choices=(5,32,128))
    p.add_argument("--rounds",type=int,default=3,choices=(2,3,4))
    args=p.parse_args()
    encoder,_=ma_unified._models(os.environ["SYNORA_MA_MODEL_CACHE"])
    check_scope(encoder)
    now=time.time()
    subjects=["电路","外壳","测试","文档","传感器","驱动","数据采集","控制"]
    rows=[]
    parent=""
    for i in range(args.pairs):
        t=f"{i+1:032x}"
        name=subjects[i%len(subjects)]
        for role,body in [("user",f"虚构项目{i+1}的{name}模块需要完成第{i+3}项检查，先记录状态和测试安排。"),("ai",f"项目{i+1}的{name}模块检查已记录，后续依照测试安排确认结果。")]:
            ref=t+":"+role
            rows.append(dict(id=ref,text=body,parent=parent,day=(now-(args.pairs-i)*90)/86400))
            parent=ref
    queries=["之前项目1的电路检查安排是什么？","回忆一下项目2的外壳模块检查。","项目3的测试模块之前怎么安排的？","项目4的文档检查是什么？"][:args.rounds]
    visible=[f"{i+1:032x}" for i in range(max(0,args.pairs-5),args.pairs)]
    def run(clear):
        encoder._history_vectors.clear()
        results=[]
        for i,q in enumerate(queries):
            if clear:
                encoder._history_vectors.clear()
            count=encoder.total_encoded
            start=time.perf_counter()
            res=ma_unified.propose((rows,set(),{},{}),"benchmark-owner",f"{i+4096:032x}",q,{"route":"A","mode":"auto","kind":"direct"},now,visible)
            results.append({"seconds":round(time.perf_counter()-start,5),"encoded":encoder.total_encoded-count,"decision":res["reason"],"candidate_ids":[c["ref"] for c in res["candidates"]],"gate_probability":res["diagnostics"].get("gate_probability")})
        return results
    baseline=run(True)
    cached=run(False)
    for a,b in zip(baseline,cached):
        assert a["decision"]==b["decision"] and a["candidate_ids"]==b["candidate_ids"]
        if a["gate_probability"] is not None:
            np.testing.assert_allclose(a["gate_probability"],b["gate_probability"],rtol=1e-4,atol=1e-5)
    assert not encoder._mem_cache and not encoder._history_allowed
    print(json.dumps({"history_pairs":args.pairs,"scope_checks":"passed","baseline":baseline,"cached":cached,"baseline_warm_median":statistics.median(x["seconds"] for x in baseline[1:]),"cached_warm_median":statistics.median(x["seconds"] for x in cached[1:]),"peak_rss_kib":resource.getrusage(resource.RUSAGE_SELF).ru_maxrss,"api_calls":0},ensure_ascii=False))

if __name__=="__main__":
    main()
