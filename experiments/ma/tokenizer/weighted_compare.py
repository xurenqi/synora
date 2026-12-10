"""Chronological checkpoint probe; only observed prefixes are used at each query."""
import json, sys, subprocess, tempfile, time, os
from pathlib import Path
from adaptive import MAX_HISTORY
from adaptive_variable import Variable as Adaptive, VariablePrior as Prior
from trained_compare import ROOT,HERE,STOP
from adaptive_compare import boundaries

def filtered(ws):
    return sorted({w.lower() for w in ws if len(w)>=2 and w.isalnum() and w.lower() not in STOP})[:32]

def classify(m,s,mode):
    if mode=="hmm":
        words=sorted({w.lower() for w in jieba.lcut(s,HMM=True) if w.isalnum() and w.lower() not in STOP and m.meaningful(w)})[:32]
        return {w:("single" if len(w)==1 else "word") for w in words}
    main=set(m.features(s,STOP,singles=True,alternatives=False))
    return {w:("alternative" if w not in main else "single" if len(w)==1 else "word" if m.prior.count(w) or w in m.personal or w.isascii() else "tentative")
            for w in m.features(s,STOP)}

# Prespecified ablation, not tuned against the new holdout.
PROFILES={
    "equal":({"word":1,"single":1,"tentative":1,"alternative":1},0),
    "moderate":({"word":1,"single":.5,"tentative":.7,"alternative":.4},0),
    "low":({"word":1,"single":.25,"tentative":.5,"alternative":.25},0),
    "moderate_gate":({"word":1,"single":.5,"tentative":.7,"alternative":.4},.25),
}

def weighted_source(source,weights,gate):
    # Only change the direct BM25-like seed for the A route.
    # Keep index, graph, forecast, and denominator unchanged.
    old="const bm=words.map(ws=>2.2*ws.reduce((s,w)=>s+(known.has(w)?idf(w):0),0)/(1+1.2*(.25+.75*ws.length/avg)));"
    assert source.count(old)==1
    replacement="""const queryWeights=new Map();
 for(const text of [query,context])for(const [w,kind] of Object.entries(TYPE_MAP[text]||{}))
    queryWeights.set(w,Math.max(queryWeights.get(w)||0,CUE_WEIGHTS[kind]));
 const queryMass=[...queryWeights].reduce((s,[w,v])=>s+idf(w)*v,0);
 const bm=words.map((ws,i)=>{
    let matched=0,weighted=0;
    for(const w of ws)if(known.has(w)){
       matched+=idf(w)*(queryWeights.get(w)||0);
       weighted+=idf(w)*Math.min(queryWeights.get(w)||0,CUE_WEIGHTS[TYPE_MAP[rows[i].text][w]]);
    }
    if(GATE>0 && queryMass>0 && matched/queryMass<GATE)return 0;
    return 2.2*weighted/(1+1.2*(.25+.75*ws.length/avg));
 });"""
    return source.replace(old,replacement)+"\nconst CUE_WEIGHTS="+json.dumps(weights)+";\nconst GATE="+str(gate)+";"

import jieba
def main():
    import jieba
    f=json.loads((HERE/os.environ.get("MA_TEMPORAL_FIXTURE","weighted_holdout.json")).read_text())
    prior=Prior(sys.argv[1]);m=Adaptive(prior)
    rows=[];checkpoints=[];trace=[]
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
                before=dict(m.personal);ws=m.cut(text,learn=True)
                rows.append(dict(id=rid,text=text,parent=e["id"]+"-"+str(turn-1) if turn else "",day=100+len(rows)/24))
                trace.append(dict(id=rid,words=ws,new=sorted(set(m.personal)-set(before))))
            if turn not in (1,3):continue
            qs=[dict(**e["queries"][turn//2],category="new_name" if e["name"] else "confusable") for e in f["episodes"]]
            qs += [dict(query=q,gold=[],category="no_gold") for q in f["negative"]]
            texts={""}|{r["text"] for r in rows}|{q["query"] for q in qs}
            saved=(dict(m.personal),list(m.history),m.observations,m.fallbacks)
            typed={k:{s:classify(m,s,k) for s in texts} for k in ('hmm','variable')}
            mappings={f'{kind}_{profile}':{s:sorted(ws) for s,ws in data.items()} for kind,data in typed.items() for profile in PROFILES}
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
                if mode!="bigram":
                    kind,profile=mode.split("_",1)
                    weights,gate=PROFILES[profile]
                    variant=weighted_source(variant,weights,gate)+"\nconst TYPE_MAP="+json.dumps(typed[kind],ensure_ascii=False)+";"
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
               fallback_count=m.fallbacks,checks=checks,results=results))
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
    report=dict(checkpoints=checkpoints,trace=trace,source_deletion_rebuild=True,expiry=True,query_read_only=True)
    (HERE/os.environ.get("MA_TEMPORAL_OUTPUT","weighted_results.json")).write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    compact=[]
    for c in checkpoints:
        compact.append({**{k:v for k,v in c.items() if k not in ("results","checks")},
           "boundary_f1":2*sum(q["hit"] for q in c["checks"])/sum(q["pred"]+q["expected"] for q in c["checks"]),
           "results":{k:dict(summary=v["summary"],edges=v["stats"]["edges"],index_bytes=v["index_bytes"],
              misses=[q["query"] for q in v["queries"] if q["gold"] and not q["matched"]])
              for k,v in c["results"].items()}})
    print("WEIGHTED "+json.dumps(compact,ensure_ascii=False))
    print("INVARIANTS deletion_rebuild=pass expiration=pass query_read_only=pass")
if __name__=="__main__":main()
