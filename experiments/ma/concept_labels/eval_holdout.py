"""Independent synthetic holdout for label nodes, using native directed MA."""
import json
from datetime import timedelta
from collections import Counter
from eval_labels import build,evidence,project,timestamp,BASE,la
from labels import active_view,reconcile,query_packet,node_id
from rebuild import ma_persistent

TEXTS=[
 ("a","系统测试"),
 ("a","项目名称：Copper Prism Ledger"),
 ("a","Copper Prism Ledger保存蓝色校准表"),
 ("a","Copper Prism Ledger发布测试"),
 ("b","Prism Copper Ledger是另一套系统"),
 ("b","网关203.0.113.54对应东侧"),
 ("b","网关203.0.54.113对应西侧"),
 ("b","固件版本3.6.9用于传感器"),
 ("b","固件版本3.9.6用于电机"),
 ("b","用C++编写灯控"),
 ("b","用C#编写温控"),
 ("c","明天预约油画课"),
 ("c","今天预约陶艺课"),
 ("c","设备检查日期2027-03-04"),
 ("c","项目代号Orvexa"),
 ("c","Orvexa负责日志分析"),
 ("c","Orvexa负责日志分析"),
 ("c","电压3.6V已检测"),
 ("c","2027-02-29日期无效"),
 ("d","只提3.6没有单位"),
 ("d","明天预约油画课"),
 ("d","Copper Prism Ledger校准表同步"),
 ("d","铜灯仪器测试"),
]
def report():
    state,sources,cache,errors,_=build(TEXTS)
    ev=evidence(state); m=la.model(ev.rows); reference=BASE+timedelta(days=5); day=reference.timestamp()/86400
    active,states=active_view(state,sources,day)
    known={k for k,v in states.items() if v["status"] in {"observed","reinforced"}}
    assert not errors,errors
    title=node_id("name","copper prism ledger")
    # Time-local activation: no future evidence retroactively reinforces a new name.
    _,first=active_view(state,sources,timestamp(1).timestamp()/86400)
    assert first[title]["status"]=="tentative"
    assert states[title]["status"]=="reinforced"
    assert all(any(t["node"]==title for t in active[str(i)]) for i in (1,2,21))
    assert node_id("name","copper") not in known
    assert states[node_id("name","orvexa")]["distinct_sources"]==2
    p=query_packet("203.0.113.54",reference,ev,cache,m,known)
    label=next(x for x in p["seeds"] if x["node"]==node_id("ip","203.0.113.54"))
    parts=[x for x in p["seeds"] if x["kind"]=="lexical" and x["value"] in {"203","113","54"}]
    assert len(parts)>=2 and all(x["family"]==label["family"] for x in parts)
    assert all(abs(x["weight"]-x["confidence"]*x["specificity"])<1e-10 for x in p["seeds"])
    assert p["scale"]=="raw" and p["family_scope"]=="query"
    # Correction goes through the actual existing MA rebuild.
    changed=[dict(r) for r in state["rows"]]
    changed[5]["text"]="东侧网关信息已撤销"
    revised=ma_persistent.invoke("sync",state,events=changed)["state"]
    rs=reconcile(revised,sources); revised_active,revised_states=active_view(revised,rs,day)
    assert "5" not in rs and node_id("ip","203.0.113.54") not in revised_states
    # New graph topology and queries; positive/negative sets fixed here.
    cases=[
      ("ip","203.0.113.54",{"5"},"mentioned",()),
      ("ip","203.0.54.113",{"6"},"mentioned",()),
      ("version","固件版本3.6.9",{"7"},"mentioned",()),
      ("version","固件版本3.9.6",{"8"},"mentioned",()),
      ("symbol","C++编写",{"9"},"mentioned",()),
      ("symbol","C#编写",{"10"},"mentioned",()),
      ("relative","2027-03-03油画课",{"11"},"mentioned",()),
      ("relative","2027-03-04油画课",{"20"},"mentioned",()),
      ("date","设备检查2027-03-04",{"13"},"mentioned",()),
      ("name","Orvexa日志分析",{"15","16"},"mentioned",()),
      ("cross-session","Copper   Prism Ledger校准表",{"2"},"mentioned",tuple(str(i) for i,(ss,_) in enumerate(TEXTS) if ss!="a")),
      ("date-role","2027-03-04",{"13","20"},"mentioned",()),
      ("negative","203.0.113.99",set(),"mentioned",()),
      ("negative","固件版本3.8.8",set(),"mentioned",()),
      ("negative","2027-02-29",set(),"mentioned",()),
      ("negative","Lunar Iridium Wheel",set(),"mentioned",()),
    ]
    records=[];last=None;frozen=ma_persistent.encode(state)
    for category,q,targets,role,visible in cases:
        packet=query_packet(q,reference,ev,cache,m,known,date_role=role)
        nodes=[x["node"] for x in packet["seeds"] if x["kind"]!="lexical" and x["mapped"]]
        r=project(state,active,q,la.cues(m,q),nodes,day,visible)
        last=r["projection"]
        records.append(dict(category=category,query=q,targets=sorted(targets),nodes=nodes,
            baseline={k:[x["id"] for x in v[:5]] for k,v in r["baseline"].items()},
            expanded={k:[x["id"] for x in v[:5]] for k,v in r["expanded"].items()}))
    assert ma_persistent.encode(state)==frozen
    def metric(side,mode):
        pos=[r for r in records if r["targets"]];neg=[r for r in records if not r["targets"]]
        return dict(top1=sum(bool(set(r[side][mode][:1])&set(r["targets"])) for r in pos),
            recall5=sum(bool(set(r[side][mode])&set(r["targets"])) for r in pos),positive=len(pos),
            negative_nonempty=sum(bool(r[side][mode]) for r in neg),negative=len(neg))
    print("HOLDOUT",json.dumps(dict(messages=len(TEXTS),metrics={mode:{s:metric(s,mode) for s in ("baseline","expanded")} for mode in ("B","A","P")},
        rows=records,states=dict(Counter(v["status"] for v in states.values())),terms=[len(state["index"]["df"]),last["words"]],
        edges=[sum(len(v) for _,v in state["index"]["pairs"]),last["edges"]],
        checks=["first-name-tentative","distinct-source-reinforcement","duplicate-not-reinforced","raw-M2-family-contract","actual-source-correction","cross-session-visible-filter","ordinary-pairs-preserved"]),ensure_ascii=False))
if __name__=="__main__":report()
