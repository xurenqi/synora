"""Independent boundary-only comparison, no MA formula changes."""
import json,sys,os
from adaptive_variable import VariablePrior,Variable
from path_competition import Competition
from path_competition_cohesion import CohesionCompetition
from family_competition import FamilyCompetition
from local_uncertainty import LocalFamilyCompetition
from local_uncertainty_expand import ExpandingLocalCompetition
from family_evidence import FamilyEvidence
from adaptive_compare import boundaries
from trained_compare import HERE
import jieba

def main():
    f=json.loads((HERE/"local_uncertainty_fixture.json").read_text())
    prior=VariablePrior(sys.argv[1])
    models={"previous":Variable(prior),"lattice":Competition(prior),"conditional":CohesionCompetition(prior),"family":FamilyCompetition(prior),"local":LocalFamilyCompetition(prior),"expanding":ExpandingLocalCompetition(prior)}
    names={e["name"] for e in f["episodes"] if e["name"]}
    probes=[dict(text=e["probe"],gold=e["gold"],kind="historical",name=e["name"]) for e in f["episodes"]]
    probes += [dict(**e,kind="unseen",name=next((w for w in e["gold"] if w in names),None)) for e in f["transfer"]]
    checkpoints=[]
    def measure(turn):
        out={}
        for k,m in {"jieba_hmm":None,**models}.items():
            rows=[]
            for p in probes:
                actual=m.cut(p["text"]) if m else jieba.lcut(p["text"],HMM=True)
                assert "".join(actual)==p["text"]
                a,b=boundaries(actual),boundaries(p["gold"])
                rows.append(dict(**p,actual=actual,hit=len(a&b),pred=len(a),expected=len(b)))
            def metrics(rows):
                return dict(f1=2*sum(r["hit"] for r in rows)/sum(r["pred"]+r["expected"] for r in rows),
                    exact=sum(r["actual"]==r["gold"] for r in rows),total=len(rows),
                    name_hits=sum(r["name"] in r["actual"] for r in rows if r["name"]),
                    name_total=sum(bool(r["name"]) for r in rows),
                    forbidden=sorted({w for r in rows for w in r["actual"] if w in f["forbidden"]}))
            out[k]=dict(historical=metrics([r for r in rows if r["kind"]=="historical"]),
                        unseen=metrics([r for r in rows if r["kind"]=="unseen"]),
                        learned=dict(m.personal) if m else {},rows=rows)
        checkpoints.append(dict(turn=turn,models=out))
    measure(0)
    for turn in range(4):
        for e in f["episodes"]:
            for m in models.values():m.cut(e["turns"][turn],learn=True)
        if turn in (1,3):measure(turn+1)
    # Explicitly inspect the ranking of entire alternatives after new evidence.
    traces=[]
    for e in f["episodes"][:6]:
        for k in ("family","local","expanding"):
            m=models[k];paths,_,used,evidence,masses=m.lattice(e["probe"])
            assert all("".join(ws)==e["probe"] for _,ws in paths)
            assert all(0<=p<=1.000001 for p in masses.values())
            traces.append(dict(model=k,text=e["probe"],paths=[dict(score=round(v,3),words=list(ws)) for v,ws in paths[:3]],evidence={w:evidence[w] for w in paths[0][1] if w in evidence}))
    local=models["expanding"]
    gate=[]
    for p in probes:
        a,b=local.history_regions,local.history_chars
        actual=local.cut(p["text"])
        words,offsets,regions=local.regions(p["text"])
        gate.append(dict(text=p["text"],words=actual,regions=[p["text"][offsets[i]:offsets[j]] for i,j,u in regions if u],
                         calls=local.history_regions-a,chars=local.history_chars-b))
        assert all(0<=i<j<=len(words) for i,j,u in regions)
    print("LOCAL_GATE "+json.dumps(gate,ensure_ascii=False))
    # Stable common-only inputs must avoid historical candidate scans.
    for t in f["stable"]:
        a=local.history_regions
        local.cut(t)
        assert a==local.history_regions,(t,local.regions(t))
    # Read-only inference and bounded history must remain intact.
    for m in models.values():
        before=(dict(m.personal),list(m.history),m.observations)
        m.cut(f["transfer"][0]["text"])
        assert before==(m.personal,list(m.history),m.observations)
        for _ in range(64):m.cut("普通天气很好。",learn=True)
        assert not (names&set(m.personal))
    # Controlled evidence updates distinguish containment and independent
    # usage, with the SAME raw source set and no extra generated counts.
    docs=["新设备叫璃川星图记录仪。","璃川星图记录仪保存数据。","打开璃川星图记录仪。"]
    a,b="璃川星图","记录仪"
    g1=FamilyEvidence(docs);r1=g1.relation(a,b)
    g2=FamilyEvidence(docs+["璃川星图是系列名。","介绍璃川星图。","记录仪已经充电。","借来一台记录仪。"]);r2=g2.relation(a,b)
    assert r1["parent_docs"]==r2["parent_docs"]==3
    assert r1["a_outside"]==r1["b_outside"]==0
    assert r2["a_outside"]==r2["b_outside"]==2
    assert r2["merge_log_odds"]<r1["merge_log_odds"]
    assert g2.child_credit(a,[r2])>g1.child_credit(a,[r1])
    assert g2.child_credit(a,[r2,r2])==g2.child_credit(a,[r2])
    assert FamilyEvidence(docs+docs).relation(a,b)==r1
    control=[dict(stage="contained",relation=r1,child_credit=g1.child_credit(a,[r1])),
             dict(stage="independent",relation=r2,child_credit=g2.child_credit(a,[r2]))]
    print("FAMILY_CONTROL "+json.dumps(control,ensure_ascii=False))
    report=dict(checkpoints=checkpoints,traces=traces,control=control,gate=gate)
    (HERE/"local_uncertainty_results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    for c in checkpoints:
        print("BOUNDARY "+json.dumps(dict(turn=c["turn"],models={k:{a:b for a,b in v.items() if a!="rows"} for k,v in c["models"].items()}),ensure_ascii=False))
    print("TRACES "+json.dumps(traces,ensure_ascii=False))
    print("INVARIANTS read_only=pass expiry=pass")
if __name__=="__main__":main()
