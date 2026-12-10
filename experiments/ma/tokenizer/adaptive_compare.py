"""Evaluate new chronological corpus and unchanged MA A-route."""
import json, pathlib, subprocess, tempfile, time, sys
from adaptive import Prior, Adaptive, RUN
from trained_compare import fixture, ROOT, HERE, STOP

def boundaries(ws):
    pos=0; out=set()
    for w in ws[:-1]:
        pos+=len(w);out.add(pos)
    return out

def main():
    start=time.perf_counter()
    base=Prior()
    extended=Prior(sys.argv[1])
    load=time.perf_counter()-start
    f=json.loads((HERE/"adaptive_fixture.json").read_text())
    p=fixture("adaptive_fixture.json")
    rows=p["rows"];qs=p["questions"]
    texts=sorted({""}|{r["text"] for r in rows}|{q["query"] for q in qs})
    models={k:Adaptive(prior) for k,prior in (("prior",base),("domain",extended),("adaptive",extended))}
    learned=models["adaptive"]
    trace=[]
    t=time.perf_counter()
    for row in rows:
        before=set(learned.personal)
        ws=learned.cut(row["text"],learn=True)
        trace.append(dict(id=row["id"],words=ws,new=sorted(set(learned.personal)-before)))
    learn_seconds=time.perf_counter()-t
    # Account separation, duplicate texts don't independently promote words,
    # inference without learning does not change the personal lexicon/history.
    other=Adaptive(extended)
    for _ in range(5):other.cut("霜弦舟负责温度采集。",learn=True)
    assert not other.personal
    snapshot=(dict(learned.personal),list(learned.history),learned.observations)
    learned.cut("雾栖匣保存什么？")
    assert snapshot==(learned.personal,list(learned.history),learned.observations)
    assert not Adaptive(extended).personal
    results={};segment_results={}; mappings={}
    for name,m in models.items():
        use_context=name=="adaptive"
        raw={s:m.cut(s,context=use_context) for s in texts}
        for s,ws in raw.items():
            assert "".join(ws)=="".join(RUN.findall(s))
        mappings[name]={s:sorted({w.lower() for w in ws if len(w)>=2 and w.isalnum() and w.lower() not in STOP})[:32] for s,ws in raw.items()}
        hits=pred=gold=exact=0
        checks=[]
        for s,g in f["boundary_checks"]:
            wanted=g.split();got=m.cut(s,context=use_context)
            assert "".join(wanted)=="".join(got)
            a,b=boundaries(wanted),boundaries(got)
            hits+=len(a&b);gold+=len(a);pred+=len(b);exact+=int(wanted==got)
            checks.append(dict(text=s,gold=wanted,actual=got))
        segment_results[name]=dict(boundary_f1=2*hits/(pred+gold),exact=exact,total=len(checks),checks=checks)
    # Compare HMM and original bigrams, all use previous experiment's feature filter.
    import jieba
    mappings["jieba_hmm"]={s:sorted({w.lower() for w in jieba.lcut(s,HMM=True) if len(w)>=2 and w.isalnum() and w.lower() not in STOP})[:32] for s in texts}
    source=(ROOT/"rebuild/ma_runtime/dsh_ma.mjs").read_text()
    persistent=(ROOT/"rebuild/ma_runtime/persistent_ma.mjs").read_text()
    assert source.count("export function maCues(s){")==1
    patched=source.replace("export function maCues(s){","function originalCues(s){")
    with tempfile.TemporaryDirectory() as tmp:
        d=pathlib.Path(tmp)
        (d/"persistent_ma.mjs").write_text(persistent)
        (d/"runner.mjs").write_text((HERE/"runner.mjs").read_text())
        for mode in ("bigram",*mappings):
            variant=source if mode=="bigram" else patched+"""
export function maCues(s){
 const words=TOKEN_MAP[s];
 if(!Array.isArray(words))throw Error('unregistered text');
 return words;
}
const TOKEN_MAP="""+json.dumps(mappings[mode],ensure_ascii=False)+";"
            (d/"dsh_ma.mjs").write_text(variant)
            out=subprocess.check_output(["node",str(d/"runner.mjs")],input=json.dumps(p,ensure_ascii=False),text=True)
            results[mode]=json.loads(out)
    report=dict(results=results,segmentation=segment_results,learned=learned.personal,trace=trace,
                context_fallbacks=learned.fallbacks,observations=learned.observations,
                domain_terms=len(extended.domain),base_terms=len(base.freq),load_seconds=load,
                learning_seconds=learn_seconds,account_isolation=True,query_read_only=True,
                retrospective_reindex=True)
    (HERE/"adaptive_results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    compact={**{k:v for k,v in report.items() if k not in ("results","trace")},
        "results":{k:dict(summary=v["summary"],stats=v["stats"],index_bytes=v["index_bytes"],
                        misses=[q["query"] for q in v["queries"] if q["gold"] and not q["matched"]])
                    for k,v in results.items()}}
    print("BENCHMARK "+json.dumps(compact,ensure_ascii=False))
if __name__=="__main__":main()
