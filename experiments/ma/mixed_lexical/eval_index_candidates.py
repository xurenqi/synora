"""Fresh synthetic holdout, actual existing Synora indexes. No user data."""
import json, os, statistics, time
from datetime import datetime, timezone, timedelta
from collections import Counter
from pathlib import Path
import sys
ROOT=Path(__file__).resolve().parents[3]
sys.path.insert(0,str(ROOT))
from rebuild import ma_persistent
from rebuild.ma_runtime import lexical_adapter as la
from rebuild.ma_runtime.encoder import OkapiBM25
from index_candidates import IndexEvidence, from_index
from seed_candidates import PhraseCache

HISTORY=[
 "周五检查电源，电压记录在工程日志","会议明天召开，系统维护","系统明天继续测试","今天更新系统","系统状态正常",
 "项目叫Amber Signal Atlas，准备更新","我喜欢Amber Signal Atlas的界面","研究Amber Signal Atlas性能","我们用Amber Signal Atlas测试","Amber Signal Atlas已经完成",
 "在Rust编写驱动，版本1.8.4","Go编程语言和网络工具","Golang是另一种写法","网关地址192.0.2.19",
 "朋友设计霜羽镜匣的外观","霜羽镜匣有银色外壳","我给霜羽镜匣装了新传感器","这只霜羽镜匣今天测试",
 "我预约了陶艺课程","猫咪需要喂食","显微镜用于检查晶体","备用电池放在抽屉",
 "系统会议明天开始","系统更新明天计划","系统维护已经结束","明天会议见",
]
REFERENCE=datetime(2028,1,1,0,15,tzinfo=timezone(timedelta(hours=8)))
# Explicit key cues; other ordinary words are not labelled false positives.
CASES=[
 ("date","预约2028年2月29日",["2028-02-29"]),
 ("date","维护日是2028/03/07",["2028-03-07"]),
 ("relative","昨天会议记录在哪里",["2027-12-31","会议"]),
 ("relative","明天系统维护几点开始",["2028-01-02","明天"]),
 ("relative","后天陶艺课时间",["2028-01-03","陶艺"]),
 ("relative","tomorrow 检查电源",["2028-01-02","电源"]),
 ("version","Rust版本1.8.4修复了什么",["rust","1.8.4"]),
 ("number","电压1.25V是否正常",["电压","1.25"]),
 ("ip","网关192.0.2.19能连上吗",["网关","192.0.2.19"]),
 ("symbols","我用C#和C++写驱动",["c#","c++"]),
 ("phrase","Amber   Signal Atlas的界面",["amber signal atlas","界面"]),
 ("phrase","测试Amber\tSignal\u00a0Atlas性能",["amber signal atlas","性能"]),
 ("mixed","使用Node.js控制显微镜",["node.js","显微镜"]),
 ("unknown","霜羽镜匣的传感器是什么",["霜羽镜匣","传感器"]),
 ("unknown","新代号Zirconix在哪里",["zirconix"]),
 ("multi","陶艺课程和备用电池分别在哪里",["陶艺","电池"]),
 ("multi","Go和Golang用于网络工具",["go","golang","网络"]),
 ("long"," ".join("ordinary"+str(i) for i in range(80))+" 霜羽镜匣 C++",["霜羽镜匣","c++"]),
 ("long",("系统维护。"*450)+" 预约2028-03-07 Amber Signal Atlas",["2028-03-07","amber signal atlas"]),
 ("negative","检查非法日期2027-02-29",[]),
 ("negative","不是时间，电压3.25V",["3.25"]),
 ("negative","Amber, Signal Atlas不是完整名称",[]),
]
def report():
    os.environ["SYNORA_MA_TOKENIZER"]="lexical"
    rows=[dict(id=str(i),text=t,parent="",day=100+i/100) for i,t in enumerate(HISTORY)]
    t0=time.perf_counter()
    state=ma_persistent.invoke("sync",None,events=rows)["state"]
    bm25=OkapiBM25([r["id"] for r in rows],[r["text"] for r in rows])
    evidence=IndexEvidence(state,bm25)
    model=la.model(state["rows"]); cache=PhraseCache()
    init_ms=1000*(time.perf_counter()-t0)
    assert evidence.ma_df and bm25.df
    frozen=ma_persistent.encode(state); frozen_bm=dict(bm25.df)
    out=[];errors=Counter(); baseline_ms=[]; mixed_ms=[]
    for name,query,gold in CASES:
        t0=time.perf_counter()
        old=set(la.cues(model,query)); baseline_ms.append(1000*(time.perf_counter()-t0))
        t0=time.perf_counter()
        candidates,err=from_index(query,REFERENCE,evidence,cache,aliases=[("go","golang")],limit=32,model=model)
        mixed_ms.append(1000*(time.perf_counter()-t0));errors.update(err.keys())
        new={r["value"] for r in candidates}
        for r in candidates:
            assert query[r["start"]:r["end"]]==r["raw"]
            assert abs(r["weight"]-r["confidence"]*r["specificity"])<1e-12
            assert all(query[a:b]==raw for a,b,raw in r["occurrences"])
        out.append(dict(category=name,query=query[:100],gold=gold,old_found=sorted(set(gold)&old),
            new_found=sorted(set(gold)&new),old_count=len(old),new_count=len(new),
            top=[dict(value=r["value"],kind=r["kind"],weight=r["weight"],family=r["family"],df=r["df"],df_source=r["df_source"]) for r in candidates[:6]]))
        if name=="negative" and not gold:
            if "非法日期" in query:assert "2027-02-29" not in {r["value"] for r in candidates if r["kind"]=="date"}
            if "Amber," in query:assert "amber signal atlas" not in new
        if "Go和Golang" in query:
            selected=[r for r in candidates if r["value"] in {"go","golang"}]
            assert len(selected)==2 and len({r["family"] for r in selected})==1
    assert ma_persistent.encode(state)==frozen and dict(bm25.df)==frozen_bm
    total=sum(len(r["gold"]) for r in out)
    def metrics(key):
        hits=sum(len(r[key]) for r in out)
        return dict(hits=hits,total=total,recall=hits/total,all_cases=sum(set(r[key])==set(r["gold"]) for r in out if r["gold"]),positive_cases=sum(bool(r["gold"]) for r in out))
    print("REPORT",json.dumps(dict(cases=len(out),ma_df_terms=len(evidence.ma_df),bm25_df_terms=len(bm25.df),init_ms=init_ms,
        baseline=metrics("old_found"),mixed=metrics("new_found"),baseline_p50_ms=statistics.median(baseline_ms),mixed_p50_ms=statistics.median(mixed_ms),
        mixed_warm_p50_ms=statistics.median(mixed_ms[1:]),phrase_builds=cache.builds,errors=dict(errors),rows=out),ensure_ascii=False))
    # Explicit Jio verification with the actual dependency; no fallback credit.
    import jionlp as jio
    base=[2028,1,1,0,15,0]
    cases=[("昨天开会","2027-12-31"),("明天上午九点","2028-01-02"),("下周三安排测试","2028-01-05"),("去年十二月","2027-12-01")]
    result=[]
    for text,want in cases:
        xs=jio.ner.extract_time(text,time_base=base,with_parsing=True)
        ok=any(want in json.dumps(x.get("detail",{}),ensure_ascii=False) and text[x["offset"][0]:x["offset"][1]]==x["text"] for x in xs)
        result.append(dict(text=text,expected=want,ok=ok,details=xs))
    print("JIO",json.dumps(dict(version=jio.__version__,results=result),ensure_ascii=False))
if __name__=="__main__":report()
