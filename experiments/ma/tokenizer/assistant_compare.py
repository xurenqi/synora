"""Assistant segmentation upper-bound probe, not a blind or deployable model."""
import json, pathlib, re, subprocess, tempfile
from trained_compare import fixture, ROOT, HERE, STOP

def main():
    datasets={n:fixture(n) for n in ("fixture.json","fixture_holdout.json")}
    raw=json.loads((HERE/"assistant_segments.json").read_text())
    needed={""}|{r["text"] for p in datasets.values() for r in p["rows"]}|{q["query"] for p in datasets.values() for q in p["questions"]}
    assert set(raw)==needed
    for s,ws in raw.items():
        assert re.sub(r"[\s，。？！、；：,.?!]","",s)=="".join(ws), (s,ws)
    mapping={s:sorted({w.lower() for w in ws if len(w)>=2 and w.isalnum() and w.lower() not in STOP})[:32] for s,ws in raw.items()}
    source=(ROOT/"rebuild/ma_runtime/dsh_ma.mjs").read_text()
    persistent=(ROOT/"rebuild/ma_runtime/persistent_ma.mjs").read_text()
    assert source.count("export function maCues(s){")==1
    patched=source.replace("export function maCues(s){","function originalCues(s){")
    results={}
    with tempfile.TemporaryDirectory() as tmp:
        d=pathlib.Path(tmp)
        (d/"persistent_ma.mjs").write_text(persistent)
        (d/"runner.mjs").write_text((HERE/"runner.mjs").read_text())
        for name,payload in datasets.items():
            results[name]={}
            for mode in ("bigram","assistant"):
                variant=source if mode=="bigram" else patched+"""\nexport function maCues(s){
 const words=TOKEN_MAP[s];
 if(!Array.isArray(words))throw Error('unregistered text');
 return words;
}
const TOKEN_MAP="""+json.dumps(mapping,ensure_ascii=False)+";"
                (d/"dsh_ma.mjs").write_text(variant)
                out=subprocess.check_output(["node",str(d/"runner.mjs")],input=json.dumps(payload,ensure_ascii=False),text=True)
                results[name][mode]=json.loads(out)
    report=dict(results=results,text_count=len(needed),contiguous_boundaries_verified=True,blind=False)
    (HERE/"assistant_results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    compact={name:{k:dict(summary=v["summary"],stats=v["stats"],index_bytes=v["index_bytes"],
      missed=[q["query"] for q in v["queries"] if q["gold"] and not q["matched"]]) for k,v in modes.items()} for name,modes in results.items()}
    print("BENCHMARK "+json.dumps(compact,ensure_ascii=False))
if __name__=="__main__":
    main()
