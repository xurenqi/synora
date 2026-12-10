"""Chronological checkpoint probe; only observed prefixes are used at each query."""
import json, sys, subprocess, tempfile, time, os
from pathlib import Path
from adaptive import MAX_HISTORY, HAN
from adaptive_variable import VariablePrior as Prior, Variable
from path_competition import Competition as Adaptive
from trained_compare import ROOT,HERE,STOP
from adaptive_compare import boundaries

def filtered(ws):
    return sorted({w.lower() for w in ws if len(w)>=2 and w.isalnum() and w.lower() not in STOP})[:32]

def main():
    import jieba
    f=json.loads((HERE/os.environ.get("MA_TEMPORAL_FIXTURE","path_competition_holdout.json")).read_text())
    prior=Prior(sys.argv[1]);m=Adaptive(prior)
    rows=[];checkpoints=[];trace=[]
    previous=Variable(prior)
    def path_probe():
        probes=[]
        for text,g in f["boundary_checks"]:
            chunks=HAN.findall(text)
            if len(chunks)!=1:continue
            raw=chunks[0];wanted=g.split()
            paths,confirmed,used,evidence,masses=m.lattice(raw)
            assert all("".join(ws)==raw for _,ws in paths)
            assert all(0<=v<=1.0000001 for v in masses.values())
            probes.append(dict(text=text,gold=wanted,previous=previous.cut(text),
                best=list(paths[0][1]),used_history=used,
                paths=[dict(score=round(v,4),words=list(ws)) for v,ws in paths[:4]],
                evidence=evidence,masses=masses))
        return probes
    initial=path_probe()
    source=(ROOT/"rebuild/ma_runtime/dsh_ma.mjs").read_text()
    persistent=(ROOT/"rebuild/ma_runtime/persistent_ma.mjs").read_text()
    assert source.count("export function maCues(s){")==1
    patched=source.replace("export function maCues(s){","function originalCues(s){")
    names={e["name"] for e in f["episodes"] if e["name"]}
    with tempfile.TemporaryDirectory() as tmp:
        d=Path(tmp)
        (d/"persistent_ma.mjs").write_text(persistent)
        (d/"runner.mjs").write_text((HERE/"runner.mjs").read_text())
        for turn in range(4):
            for e in f["episodes"]:
                text=e["turns"][turn];rid=e["id"]+"-"+str(turn)
                before=dict(m.personal);ws=m.cut(text,learn=True);previous.cut(text,learn=True)
                rows.append(dict(id=rid,text=text,parent=e["id"]+"-"+str(turn-1) if turn else "",day=100+len(rows)/24))
                trace.append(dict(id=rid,words=ws,new=sorted(set(m.personal)-set(before))))
            if turn not in (1,3):continue
            qs=[dict(**e["queries"][turn//2],category="new_name" if e["name"] else "confusable") for e in f["episodes"]]
            qs += [dict(query=q,gold=[],category="no_gold") for q in f["negative"]]
            texts={""}|{r["text"] for r in rows}|{q["query"] for q in qs}
            saved=(dict(m.personal),list(m.history),m.observations,m.fallbacks)
            mappings={"prior":{s:filtered(m.cut(s,context=False)) for s in texts},
                      "adaptive":{s:filtered(m.cut(s)) for s in texts},
                      "jieba_hmm":{s:filtered(jieba.lcut(s,HMM=True)) for s in texts}}
            if hasattr(m,'features'):
                mappings.update({
                    'variable_singles':{s:m.features(s,STOP,singles=True,alternatives=False) for s in texts},
                    'variable_alts':{s:m.features(s,STOP,singles=False,alternatives=True) for s in texts},
                    'variable_full':{s:m.features(s,STOP) for s in texts},
                    'previous_full':{s:previous.features(s,STOP) for s in texts},
                    'hmm_singles':{s:sorted({w.lower() for w in jieba.lcut(s,HMM=True) if w.isalnum() and w.lower() not in STOP and m.meaningful(w)})[:32] for s in texts}})
            assert saved==(m.personal,list(m.history),m.observations,m.fallbacks)
            results={}
            for mode in ("bigram",*mappings):
                variant=source if mode=="bigram" else patched+"""
export function maCues(s){
 const words=TOKEN_MAP[s];
 if(!Array.isArray(words))throw Error('unregistered text');
 return words;
}
const TOKEN_MAP="""+json.dumps(mappings[mode],ensure_ascii=False)+";"
                (d/"dsh_ma.mjs").write_text(variant)
                raw=subprocess.check_output(["node",str(d/"runner.mjs")],input=json.dumps(dict(rows=rows,questions=qs),ensure_ascii=False),text=True)
                results[mode]=json.loads(raw)
            checks=[]
            for s,g in f["boundary_checks"]:
                actual=m.cut(s);wanted=g.split()
                a,b=boundaries(actual),boundaries(wanted)
                checks.append(dict(text=s,actual=actual,gold=wanted,hit=len(a&b),pred=len(a),expected=len(b)))
            checkpoints.append(dict(turn=turn+1,events=len(rows),learned=dict(m.personal),names_found=sorted(names&set(m.personal)),
               unexpected=sorted(set(m.personal)-names),forbidden=sorted(set(m.personal)&set(f["forbidden"])),
               fallback_count=m.fallbacks,checks=checks,paths=path_probe(),results=results))
    # Independent rebuild from remaining authoritative events simulates source deletion;
    # no real owner persistence is implemented yet.
    deleted=Adaptive(prior)
    for r in rows:
        if r["id"].startswith("a-"):continue
        deleted.cut(r["text"],learn=True)
    assert f["episodes"][0]["name"] not in deleted.personal
    fresh=Adaptive(prior);assert not fresh.personal
    expiration=Adaptive(prior)
    for r in rows:expiration.cut(r["text"],learn=True)
    learned_before=set(expiration.personal)
    for _ in range(MAX_HISTORY):expiration.cut("普通天气很好。",learn=True)
    assert not (learned_before & set(expiration.personal))
    report=dict(initial=initial,checkpoints=checkpoints,trace=trace,source_deletion_rebuild=True,expiry=True,query_read_only=True)
    (HERE/os.environ.get("MA_TEMPORAL_OUTPUT","path_competition_results.json")).write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    compact=[]
    for c in checkpoints:
        compact.append({**{k:v for k,v in c.items() if k not in ("results","checks","paths")},
           "boundary_f1":2*sum(q["hit"] for q in c["checks"])/sum(q["pred"]+q["expected"] for q in c["checks"]),
           "results":{k:dict(summary=v["summary"],edges=v["stats"]["edges"],index_bytes=v["index_bytes"],
              misses=[q["query"] for q in v["queries"] if q["gold"] and not q["matched"]])
              for k,v in c["results"].items()}})
    # Compact per-probe outputs expose actual competing cuts and evidence.
    print("PATHS "+json.dumps([{"text":a["text"],"before":a["best"],"after":b["best"],
      "previous":b["previous"],"top_paths":b["paths"][:3],
      "winner_mass":{w:round(b["masses"][w],4) for w in b["best"] if w in b["masses"]},
      "winner_evidence":{w:b["evidence"][w] for w in b["best"] if w in b["evidence"]}}
      for a,b in zip(initial,checkpoints[-1]["paths"])],ensure_ascii=False))
    print("COMPETITION "+json.dumps(compact,ensure_ascii=False))
    print("INVARIANTS deletion_rebuild=pass expiration=pass query_read_only=pass")
if __name__=="__main__":main()
