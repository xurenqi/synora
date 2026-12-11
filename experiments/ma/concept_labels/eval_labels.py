"""Actual existing persistent MA / mixed-candidate experiment on synthetic data."""
import json
import os
from pathlib import Path
import statistics
import subprocess
import sys
import time
from datetime import datetime, timedelta, timezone

ROOT=Path(__file__).resolve().parents[3]
sys.path[:0]=[str(ROOT),str(ROOT/"experiments/ma/mixed_lexical")]
from rebuild import ma_persistent
from rebuild.ma_runtime import lexical_adapter as la
from rebuild.ma_runtime.encoder import OkapiBM25
from index_candidates import IndexEvidence
from seed_candidates import PhraseCache
from labels import observe,active_view,reconcile,query_nodes,node_id

TZ=timezone(timedelta(hours=8))
BASE=datetime(2027,3,1,10,tzinfo=TZ)
DAY=BASE.timestamp()/86400
SCRIPT=Path(__file__).with_name("project_labels.mjs")

# Independent new messages. Session ids are test metadata, not graph edges.
TEXTS=[
 ("s1","系统例行检查"),
 ("s1","星桥项目名称：Lunar Quartz Beacon"),
 ("s1","我使用Lunar Quartz Beacon做光学测试"),
 ("s1","Lunar Quartz Beacon的接口很稳定"),
 ("s1","测试Lunar Quartz Beacon的色彩"),
 ("s1","Lunar Quartz Beacon可以生成报告"),
 ("s1","Quartz样品存放在仓库"),
 ("s1","Beacon设备需要充电"),
 ("s1","Lunar观测已经结束"),
 ("s2","系统更新记录"),
 ("s2","Lunar Quartz Beacon保存的校准参数为蓝色"),
 ("s2","Quartz Lunar Beacon是另一套测试"),
 ("s2","网关192.0.2.81用于北侧设备"),
 ("s2","网关192.0.81.2用于南侧设备"),
 ("s2","Rust版本4.7.2用于甲模块"),
 ("s2","Rust版本4.2.7用于乙模块"),
 ("s2","用C++编写温度驱动"),
 ("s2","用C#编写湿度驱动"),
 ("s3","明天预约陶艺课程"),
 ("s3","今天预约摄影课程"),
 ("s3","设备到期日2027-03-07"),
 ("s3","会议改在2027-03-08"),
 ("s3","电压4.7V属于实测值"),
 ("s3","这个项目代号Zevrix"),
 ("s3","系统代号Zevrix用于控制"),
 ("s3","第一次遇到未知名栖羽璃舟"),
 ("s4","栖羽璃舟的设计采用木质外壳"),
 ("s4","我在栖羽璃舟里面放传感器"),
 ("s4","这台栖羽璃舟性能稳定"),
 ("s4","新的栖羽璃舟用于巡检"),
 ("s4","明天预约陶艺课程"), # identical wording, different timestamp
 ("s4","日期2027-02-29是无效的"),
 ("s4","只有数字4.7没有明确类型"),
]
def blank():
    code="import {PersistentHybridMA} from './rebuild/ma_runtime/persistent_ma.mjs'; console.log(JSON.stringify(new PersistentHybridMA().snapshot()))"
    s=json.loads(subprocess.check_output(["node","--input-type=module","-e",code],cwd=ROOT,text=True))
    s["tokenizer"]=la.VERSION
    return s

def evidence(state):
    rows=state["rows"]
    return IndexEvidence(state,OkapiBM25([r["id"] for r in rows],[r["text"] for r in rows]))

def timestamp(i):
    # Two identical relative expressions are deliberately on different days.
    return BASE+timedelta(days=(i//7),minutes=i)

def build(texts=TEXTS):
    os.environ["SYNORA_MA_TOKENIZER"]="lexical"
    state=blank(); sources={}; cache=PhraseCache(); errors={}; write_ms=[]
    parents={}
    for i,(session,text) in enumerate(texts):
        ref=timestamp(i); row=dict(id=str(i),text=text,parent=parents.get(session,""),day=ref.timestamp()/86400)
        parents[session]=str(i)
        ev=evidence(state); m=la.model(ev.rows)
        start=time.perf_counter()
        new=ma_persistent.invoke("sync",state,events=state["rows"]+[row])["state"]
        sources,err=observe(new,row,ref,ev,cache,m,sources)
        new["concept_labels"]=sources
        state=new
        write_ms.append((time.perf_counter()-start)*1000)
        if err:errors[str(i)]=err
    return state,sources,cache,errors,write_ms

def project(state,active,query,cues,nodes,day,visible=()):
    p=dict(snapshot=state,active=active,cues=cues,nodes=nodes,day=day,visible=list(visible))
    r=subprocess.run(["node",str(SCRIPT)],input=json.dumps(p,ensure_ascii=False),capture_output=True,text=True,check=True)
    return json.loads(r.stdout)

def report():
    state,sources,cache,errors,write_ms=build()
    assert sum(len(v) for _,v in state["index"]["pairs"])>0
    ev=evidence(state);m=la.model(ev.rows)
    reference=BASE+timedelta(days=6);day=reference.timestamp()/86400
    active,states=active_view(state,sources,day)
    # Actual source observations and lifecycle checks.
    def tags(i,kind=None):return [t for t in sources[str(i)]["tags"] if kind is None or t["kind"]==kind]
    def live(i,node):return any(t["node"]==node for t in active.get(str(i),[]))
    def has(i,kind,value):return any(t["value"]==value for t in tags(i,kind))
    assert has(12,"ip","192.0.2.81") and has(13,"ip","192.0.81.2")
    assert has(14,"version","4.7.2") and has(16,"identifier","c++")
    assert not live(22,node_id("version","4.7"))
    assert not live(32,node_id("version","4.7"))
    assert all(t["kind"]=="message-date" or t["value"]!="2027-02-29" for t in tags(31))
    for i in (18,30):
        expected=(timestamp(i).date()+timedelta(days=1)).isoformat()
        assert has(i,"date",expected) and has(i,"message-date",timestamp(i).date().isoformat())
        assert all(t["occurrences"]==[] for t in tags(i,"message-date"))
    assert tags(18,"date")[0]["value"]!=tags(30,"date")[0]["value"]
    # Repeat writes cannot count duplicate text as separate reinforcement.
    d=states[node_id("date",(timestamp(18).date()+timedelta(days=1)).isoformat())]
    assert d["distinct_sources"]>=1
    # Explicit correction/removal prunes source annotations and edges.
    corrected=json.loads(json.dumps(state));corrected["rows"][12]["text"]="网关已更正"
    assert "12" not in reconcile(corrected,sources)
    deleted=json.loads(json.dumps(state));del deleted["rows"][12]
    assert "12" not in reconcile(deleted,sources)
    future,fs=active_view(state,sources,day+180)
    assert not future and all(v["status"] in {"tentative","dormant"} for v in fs.values())
    # Same typed labels and split words share source-local family data.
    ip=next(t for t in tags(12,"ip") if t["value"]=="192.0.2.81")
    assert ip["members"] and ip["family"]>=0
    original=ma_persistent.encode(state)
    cases=[
      ("ip","192.0.2.81",{"12"},"mentioned"),
      ("ip","192.0.81.2",{"13"},"mentioned"),
      ("version","Rust版本4.7.2",{"14"},"mentioned"),
      ("version","Rust版本4.2.7",{"15"},"mentioned"),
      ("symbol","C++驱动",{"16"},"mentioned"),
      ("symbol","C#驱动",{"17"},"mentioned"),
      ("cross-session","Lunar   Quartz Beacon校准参数",{"10"},"mentioned"),
      ("date","2027-03-07到期",{"20"},"mentioned"),
      ("date","2027-03-08会议",{"21"},"mentioned"),
      ("relative","2027-03-04陶艺课程",{"18"},"mentioned"),
      ("relative","2027-03-06陶艺课程",{"30"},"mentioned"),
      ("name","Zevrix控制",{"24"},"mentioned"),
      ("learned-name","栖羽璃舟巡检",{"29"},"mentioned"),
      ("negative","198.51.100.66",set(),"mentioned"),
      ("negative","Rust版本4.9.9",set(),"mentioned"),
      ("negative","C#X未知代码",set(),"mentioned"),
      ("negative","2027-02-29",set(),"mentioned"),
    ]
    rows=[];query_ms=[];last=None
    known={k for k,v in states.items() if v["status"] in {"observed","reinforced"}}
    for category,q,targets,role in cases:
        start=time.perf_counter()
        cs,err=query_nodes(q,reference,ev,cache,m,date_role=role,known_nodes=known)
        nodes=[t["node"] for t in cs if t["node"] in states and states[t["node"]]["status"] in {"observed","reinforced"}]
        r=project(state,active,q,la.cues(m,q),nodes,day)
        query_ms.append((time.perf_counter()-start)*1000)
        last=r["projection"]
        rows.append(dict(category=category,query=q,targets=sorted(targets),nodes=nodes,
            baseline={k:[x["id"] for x in v[:5]] for k,v in r["baseline"].items()},
            expanded={k:[x["id"] for x in v[:5]] for k,v in r["expanded"].items()},errors=err))
    assert ma_persistent.encode(state)==original
    # Metadata role is explicit; identical date values never alias to mention nodes.
    meta,_=query_nodes("2027-03-05",reference,ev,cache,m,date_role="message-date")
    mention,_=query_nodes("2027-03-05",reference,ev,cache,m)
    assert any(t["node"]==node_id("message-date","2027-03-05") for t in meta)
    assert not any(t["node"]==node_id("message-date","2027-03-05") for t in mention)
    assert node_id("date","2027-03-05")!=node_id("message-date","2027-03-05")
    assert live(1,node_id("name","lunar quartz beacon")) and live(10,node_id("name","lunar quartz beacon"))
    assert states[node_id("name","lunar quartz beacon")]["distinct_sources"]>=2
    # Force retrieval from another session using the real existing visibility filter.
    cross=project(state,active,"Lunar Quartz Beacon",la.cues(m,"Lunar Quartz Beacon"),[node_id("name","lunar quartz beacon")],day,visible=[str(i) for i,(ss,_) in enumerate(TEXTS) if ss!="s1"])
    assert any(x["id"] in {"1","2","3","4","5"} for x in cross["expanded"]["B"][:5])
    assert all(int(x["id"])<9 for x in cross["expanded"]["B"])
    meta_result=project(state,active,"2027-03-05",[],[node_id("message-date","2027-03-05")],day)
    assert set(x["id"] for x in meta_result["expanded"]["B"])=={str(i) for i in range(len(TEXTS)) if timestamp(i).date().isoformat()=="2027-03-05"}
    def metrics(side,mode):
        pos=[r for r in rows if r["targets"]];neg=[r for r in rows if not r["targets"]]
        return dict(top1=sum(bool(set(r[side][mode][:1])&set(r["targets"])) for r in pos),recall5=sum(bool(set(r[side][mode])&set(r["targets"])) for r in pos),positive=len(pos),
            negative_nonempty=sum(bool(r[side][mode]) for r in neg),negative=len(neg))
    print("LABEL_REPORT",json.dumps(dict(cases=rows,metrics={mode:{side:metrics(side,mode) for side in ("baseline","expanded")} for mode in ("B","A","P")},
        source_count=len(sources),status_counts={s:sum(x["status"]==s for x in states.values()) for s in ("tentative","observed","reinforced","dormant")},
        original_terms=len(state["index"]["df"]),projected_terms=last["words"],
        original_edges=sum(len(v) for _,v in state["index"]["pairs"]),projected_edges=last["edges"],
        active_phrase_sources=[i for i in active if live(i,node_id("phrase","lunar quartz beacon"))],
        active_name_sources=[i for i in active if live(i,node_id("name","zevrix"))],
        learned_chinese_sources=[i for i in active if live(i,node_id("name","栖羽璃舟"))],
        write_p50_ms=statistics.median(write_ms),query_p50_ms=statistics.median(query_ms),provider_errors=errors,
        checks=["relative-date-roles","ambiguity","invalid-date","correction","deletion","decay","family-members","original-index-immutable","cross-session-visible-exclusion","metadata-only-retrieval","first-title-reinforced"]),ensure_ascii=False))
if __name__=="__main__":report()
