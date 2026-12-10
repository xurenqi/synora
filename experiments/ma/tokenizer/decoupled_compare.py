"""Frozen holdout: compare boundary quality and full warm inference latency.
No tuning on this fixture. No production or LLM access.
"""
import json,sys,time,statistics
from adaptive_variable import VariablePrior,Variable
from family_competition import FamilyCompetition
from local_uncertainty import LocalFamilyCompetition
from local_uncertainty_expand import ExpandingLocalCompetition
from adaptive_compare import boundaries
from trained_compare import HERE
import jieba
from family_evidence import FamilyEvidence
from decoupled_competition import DecoupledCompetition

def main():
    f=json.loads((HERE/"decoupled_fixture.json").read_text())
    prior=VariablePrior(sys.argv[1])
    models={"variable":Variable(prior),"whole":FamilyCompetition(prior),"local":LocalFamilyCompetition(prior),"expand":ExpandingLocalCompetition(prior),"fixed":DecoupledCompetition(prior)}
    names={e["name"] for e in f["episodes"] if e["name"]}
    probes=[dict(text=e["probe"],gold=e["gold"],kind="seen",name=e["name"]) for e in f["episodes"]]
    probes += [dict(**e,kind="unseen",name=next((w for w in e["gold"] if w in names),None)) for e in f["transfer"]]
    checkpoints=[]
    def metrics(rows):
        return dict(f1=2*sum(r["hit"] for r in rows)/sum(r["pred"]+r["expected"] for r in rows),
                    exact=sum(r["actual"]==r["gold"] for r in rows),total=len(rows),
                    name_hits=sum(r["name"] in r["actual"] for r in rows if r["name"]),
                    name_total=sum(bool(r["name"]) for r in rows),
                    forbidden=sorted({w for r in rows for w in r["actual"] if w in f["forbidden"]}))
    def measure(turn):
        out={}
        for k,m in {"jieba":None,**models}.items():
            cut=m.cut if m else lambda t:jieba.lcut(t,HMM=True)
            rows=[]
            for p in probes:
                actual=cut(p["text"])
                assert "".join(actual)==p["text"]
                a,b=boundaries(actual),boundaries(p["gold"])
                rows.append(dict(**p,actual=actual,hit=len(a&b),pred=len(a),expected=len(b)))
            out[k]=dict(seen=metrics([r for r in rows if r["kind"]=="seen"]),
                        unseen=metrics([r for r in rows if r["kind"]=="unseen"]),rows=rows)
        checkpoints.append(dict(turn=turn,models=out))
    # A previously diagnosed name must work before any observation.
    from unittest.mock import patch
    fixed=models["fixed"]
    with patch.object(fixed,"raw_evidence",side_effect=AssertionError("history access")),patch.object(fixed,"candidates",side_effect=AssertionError("history access")):
        for t,g in [("绫栩",["绫栩"]),("绫栩喜欢桃",["绫栩","喜欢","桃"]),("绫栩今天需要喝水",["绫栩","今天","需要","喝水"])]:
            actual=fixed.cut(t,context=False)
            assert actual==g,(t,actual,g)
            assert fixed.cut(t)==g
            print("FIX_FIRST "+json.dumps(dict(text=t,words=actual),ensure_ascii=False))
        for t in f["stable"]:
            fixed.cut(t)
    measure(0)
    learn_ms={k:0. for k in models}
    for turn in range(4):
        for e in f["episodes"]:
            for k,m in models.items():
                t=time.process_time_ns()
                m.cut(e["turns"][turn],learn=True)
                learn_ms[k]+=(time.process_time_ns()-t)/1e6
        if turn in (1,3):measure(turn+1)
    # No cache shared across invocations: actual full cut, including gate,
    # extension, candidate scan, family scoring and path decoding.
    latency={};counts={}
    for k,m in {"jieba":None,**models}.items():
        cut=m.cut if m else lambda t:jieba.lcut(t,HMM=True)
        groups={"familiar":[p["text"] for p in probes if not p["name"]],
                "novel":[p["text"] for p in probes if p["name"]]}
        before=(dict(m.personal),list(m.history),m.observations) if m else None
        for texts in groups.values():
            for t in texts:cut(t)
        latency[k]={}
        for g,texts in groups.items():
            times=[]
            for _ in range(7):
                for t in texts:
                    a=time.process_time_ns();cut(t);times.append((time.process_time_ns()-a)/1e6)
            latency[k][g]=dict(median_ms=statistics.median(times),mean_ms=statistics.mean(times),
                p95_ms=sorted(times)[int(.95*(len(times)-1))],samples=len(times))
        if m:assert before==(m.personal,list(m.history),m.observations)
    # Instrument actual historical access, not only region counters.
    # The inherited methods raw_evidence/candidates and expansion graph
    # constructor count are distinct observations; do not sum as CPU proxy.
    import local_uncertainty_expand as expmod
    from unittest.mock import patch
    for k in ("whole","local","expand","fixed"):
        m=models[k]; rows=[]
        for p in probes:
            with patch.object(m,"raw_evidence",wraps=m.raw_evidence) as raw, \
                 patch.object(m,"candidates",wraps=m.candidates) as cand, \
                 patch.object(expmod,"FamilyEvidence",wraps=FamilyEvidence) as ext:
                actual=m.cut(p["text"])
                rows.append(dict(text=p["text"],name=p["name"],raw=raw.call_count,candidate=cand.call_count,expand=ext.call_count,words=actual))
        counts[k]=rows
    # Verify no-history mode on a populated history, plus original heldout
    # stable controls. Do not mutate learned observations during inference.
    with patch.object(fixed,"raw_evidence",side_effect=AssertionError("history access")),patch.object(fixed,"candidates",side_effect=AssertionError("history access")),patch.object(fixed,"expand_regions",side_effect=AssertionError("history access")):
        for p in probes:
            assert "".join(fixed.cut(p["text"],context=False))==p["text"]
        for t in f["stable"]:fixed.cut(t)
    report=dict(checkpoints=checkpoints,learn_cpu_ms=learn_ms,latency=latency,history=counts)
    (HERE/"decoupled_results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2))
    for c in checkpoints:
        print("BOUNDARY "+json.dumps(dict(turn=c["turn"],models={k:{a:b for a,b in v.items() if a!="rows"} for k,v in c["models"].items()}),ensure_ascii=False))
    print("LATENCY "+json.dumps(dict(learn=learn_ms,query=latency),ensure_ascii=False))
    print("HISTORY "+json.dumps({k:dict(no_history=sum(not (r["raw"] or r["candidate"] or r["expand"]) for r in rs),total=len(rs),raw=sum(r["raw"] for r in rs),candidate=sum(r["candidate"] for r in rs),expand=sum(r["expand"] for r in rs)) for k,rs in counts.items()},ensure_ascii=False))
    print("MISSES "+json.dumps({k:[dict(text=r["text"],actual=r["actual"],name=r["name"]) for r in v["rows"] if r["actual"]!=r["gold"]] for k,v in checkpoints[-1]["models"].items()},ensure_ascii=False))
    print("INVARIANTS query_read_only=pass concatenation=pass")
if __name__=="__main__":main()
