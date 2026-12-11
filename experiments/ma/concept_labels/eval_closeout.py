"""Fresh closeout holdout. Real MA snapshot; diagnostic raw seed energy only.

A false strong activation is a mapped fragment with weight >=0.25 inside an
unmatched explicit structure, in a query whose intended exact value is absent.
This is NOT final retrieval rejection or a calibrated M2 threshold.
"""
from collections import Counter
from datetime import timedelta
import json
import math
from eval_labels import build,evidence,timestamp,BASE,la
from labels import active_view,reconcile,query_packet,node_id,observe
from rebuild import ma_persistent

TEXTS=[
 ("a","北侧仪器地址198.51.100.27"),
 ("a","南侧仪器地址198.51.27.100"),
 ("a","备用地址192.0.2.54"),
 ("a","固件版本6.4.9使用控制板"),
 ("a","固件版本6.9.4用于读数板"),
 ("a","固件版本2.7.8用于传感器"),
 ("b","2027-03-11安排维修"),
 ("b","2027-03-12安排检测"),
 ("b","2027-03-17安排会议"),
 ("b","电流6.4A记录在测量表"),
 ("b","温度27度，编号100"),
 ("b","编号54表示备用电池"),
 ("c","项目代号Mirvexa"),
 ("c","项目代号MIRVEXA"),
 ("c","项目代号  Mirvexa"),
 ("c","Mirvexa用于整理音频记录"),
 ("c","项目名称：Ivory Tidal Spindle"),
 ("c","Ivory Tidal Spindle生成温度报告"),
 ("d","我设计绒珀栖盘的外观"),
 ("d","绒珀栖盘采用金属外壳"),
 ("d","我在绒珀栖盘里装传感器"),
 ("d","这台绒珀栖盘用于测量"),
 ("d","绒珀栖盘今天校准完成"),
 ("d","明天检查控制板"),
 ("d","记录里有设备号27"),
 ("e","固件版本12.34.56用于压力仪"),
 ("e","固件版本12.56.34用于流量计"),
]
# Gold categories fixed before running. Each absent complete structure has
# shared parts with history, so exact intent cannot be satisfied by those parts.
MISSES=[
 "198.51.100.99","198.51.27.88","192.0.2.91",
 "固件版本6.4.7","固件版本6.9.8","固件版本2.7.9",
 "固件版本12.34.78","固件版本12.56.90",
 "2027-03-19","2027-03-21","2027-03-29","2027-02-29",
]
HITS=[
 ("198.51.100.27","ip","198.51.100.27"),
 ("198.51.27.100","ip","198.51.27.100"),
 ("固件版本6.4.9","version","6.4.9"),
 ("固件版本2.7.8","version","2.7.8"),
 ("2027-03-11","date","2027-03-11"),
 ("2027-03-17","date","2027-03-17"),
]
def run():
    state,sources,cache,errors,_=build(TEXTS)
    assert not errors,errors
    ev=evidence(state); m=la.model(ev.rows)
    reference=BASE+timedelta(days=7); day=reference.timestamp()/86400
    active,states=active_view(state,sources,day)
    known={k for k,v in states.items() if v["status"] in {"observed","reinforced"}}
    def q(text,role="mentioned"):
        p=query_packet(text,reference,ev,cache,m,known,date_role=role)
        assert not p["errors"],p["errors"]
        assert p["scale"]=="raw" and p["family_scope"]=="query"
        for x in p["seeds"]:
            assert math.isclose(x["weight"],x["confidence"]*x["specificity"],abs_tol=1e-12)
            assert x["weight"]>0
            for a,b,raw in x["occurrences"]:assert text[a:b]==raw
        return p["seeds"]
    probes=[]
    for text in MISSES:
        rows=q(text)
        assert not any(x["mapped"] and x["kind"] in {"ip","version","date"} for x in rows),text
        # Only mapped lexical fragments are considered erroneous for exact intent.
        fr=[x for x in rows if x["kind"]=="lexical" and x["mapped"] and
            (x.get("fragment_factor") or x["value"].isdigit())]
        # Single-digit components are already excluded by the existing MA
        # tokenizer in some versions. Record zero exposure rather than invent it.
        if fr:assert all(x.get("fragment_factor") for x in fr),(text,rows)
        probes.append(dict(text=text,count=len(fr),
            raw=sum(x.get("raw_weight",x["weight"]) for x in fr),
            adjusted=sum(x["weight"] for x in fr),
            strong_before=sum(x.get("raw_weight",x["weight"])>=.25 for x in fr),
            strong_after=sum(x["weight"]>=.25 for x in fr),
            items=[(x["value"],x.get("raw_weight",x["weight"]),x["weight"]) for x in fr]))
    for text,kind,value in HITS:
        xs=q(text)
        assert any(x["node"]==node_id(kind,value) and x["mapped"] for x in xs),(text,xs)
        assert not any("fragment_factor" in x for x in xs),text
    standalone=q("编号27对应198.51.100.99的备用电池")
    x=next(x for x in standalone if x["kind"]=="lexical" and x["value"]=="27")
    assert "fragment_factor" not in x
    repeated=q("198.51.27.88，编号27")
    x=next(x for x in repeated if x["kind"]=="lexical" and x["value"]=="27")
    assert "fragment_factor" not in x and len(x["occurrences"])>=2
    mixed=q("198.51.100.99的备用电池和控制板")
    for v in ("备用","电池","控制板"):
        for x in mixed:
            if x["value"]==v:assert "fragment_factor" not in x
    assert any(x["mapped"] and x["kind"]=="lexical" and not x.get("fragment_factor") and not x["value"].isdigit() for x in mixed)
    ambiguous=q("6.4")
    assert not any("fragment_factor" in x for x in ambiguous)
    relative=q("明天检查控制板")
    assert not any("fragment_factor" in x for x in relative)
    # Exact dates of the two roles are independent; a metadata hit must not
    # justify an unrelated mentioned-date query.
    meta=q("2027-03-03","message-date")
    assert any(x["node"]==node_id("message-date","2027-03-03") and x["mapped"] for x in meta)
    assert not any("fragment_factor" in x for x in meta)
    # Lifecycle: normalized duplicates must not promote names, but real context does.
    name=node_id("name","mirvexa")
    _,early=active_view(state,sources,timestamp(14).timestamp()/86400)
    assert early[name]["status"]=="tentative" and early[name]["distinct_sources"]==1,early[name]
    assert states[name]["status"]=="reinforced" and states[name]["distinct_sources"]==2
    title=node_id("name","ivory tidal spindle")
    assert states[title]["status"]=="reinforced"
    novel=node_id("name","绒珀栖盘")
    assert novel in known,states
    for value in ("Mirvexa音频记录","Ivory   Tidal Spindle温度报告","绒珀栖盘校准"):
        assert any(x["mapped"] and x["kind"] in {"name","phrase"} for x in q(value)),value
    # Revision and deletion revoke supporting sources; no stale promotion.
    changed=[dict(r) for r in state["rows"] if r["id"] not in {"15","17"}]
    changed[0]["text"]="北侧仪器地址已撤销"
    seen=set()
    for r in changed:
        if r["parent"] not in seen:r["parent"]=""
        seen.add(r["id"])
    revised=ma_persistent.invoke("sync",state,events=changed)["state"]
    rs=reconcile(revised,sources); ra,rv=active_view(revised,rs,day)
    assert not {"0","15","17"}&set(rs)
    assert rv[name]["status"]=="tentative" and rv[title]["status"]=="tentative"
    assert node_id("ip","198.51.100.27") not in rv
    assert all(t["node"] not in {name,title} for ts in ra.values() for t in ts)
    future,fs=active_view(state,sources,day+180)
    assert not future and all(v["status"] in {"tentative","dormant"} for v in fs.values())
    assert all(v["status"]!="reinforced" or any(t["node"]==k for ts in active.values() for t in ts) for k,v in states.items())
    # Same source id with a mismatched time must be rejected, not relabelled.
    bad=dict(state["rows"][0],day=state["rows"][0]["day"]+1)
    try:
        observe(state,bad,timestamp(0),evidence(revised),cache,m,sources)
    except ValueError:pass
    else:raise AssertionError("source mismatch accepted")
    total=sum(x["count"] for x in probes)
    before=sum(x["strong_before"] for x in probes);after=sum(x["strong_after"] for x in probes)
    raw=sum(x["raw"] for x in probes); adjusted=sum(x["adjusted"] for x in probes)
    print("CLOSEOUT",json.dumps(dict(messages=len(TEXTS),unmatched=len(MISSES),exact_hits=len(HITS),
      mapped_fragment_count=total,queries_with_mapped_fragments=sum(bool(x["count"]) for x in probes),strong_before=before,strong_after=after,
      strong_rate_before=before/total,strong_rate_after=after/total,raw_energy=raw,adjusted_energy=adjusted,
      raw_energy_reduction=1-adjusted/raw,probes=probes,
      concept_states={k:states[k] for k in (name,title,novel)},
      checks=["mapped-complete-labels-unchanged","standalone-and-repeated-cues-preserved","mixed-intent-preserved","ambiguous-decimal-preserved","relative-day-preserved","metadata-role","normalized-duplicate-no-promotion","independent-context-promotion","new-English-and-Chinese-concepts","actual-MA-revision-and-deletion","expiry-no-ghost","source-time-validation"],
      note="No claim of final retrieval rejection; sum1 normalization can cancel a uniform confidence attenuation."),ensure_ascii=False))
if __name__=="__main__":run()
