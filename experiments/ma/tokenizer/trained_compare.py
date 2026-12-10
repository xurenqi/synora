"""Compare trained segmenters with exact MA scoring on two frozen synthetic sets."""
import json, os, pathlib, subprocess, sys, tempfile, time, resource
ROOT=pathlib.Path(__file__).resolve().parents[3]
HERE=pathlib.Path(__file__).resolve().parent
STOP={"the","and","this","that","with","我们","这个","那个"}
MODES=("jieba","jieba_hmm","pkuseg","thulac")

def worker(mode):
    texts=json.load(sys.stdin)
    t=time.perf_counter()
    if mode in ("jieba","jieba_hmm"):
        import jieba
        jieba.initialize()
        cut=lambda s:jieba.lcut(s,HMM=mode=="jieba_hmm")
    elif mode=="pkuseg":
        import spacy_pkuseg
        model=spacy_pkuseg.pkuseg(model_name="spacy_ontonotes",user_dict=None)
        cut=model.cut
    elif mode=="thulac":
        import thulac
        model=thulac.thulac(seg_only=True)
        cut=lambda s:[w for w,_ in model.cut(s)]
    else:
        raise ValueError(mode)
    load=time.perf_counter()-t
    t=time.perf_counter()
    tokens={s:cut(s) if s else [] for s in texts}
    warm=time.perf_counter()-t
    # Same filtering for every segmenter, no dictionary adaptation or tuning.
    mapping={s:sorted({w.lower() for w in ws if len(w)>=2 and w.isalnum() and w.lower() not in STOP})[:32]
             for s,ws in tokens.items()}
    # Different segmenters print startup messages. Use a single framed result.
    print("TOKEN_RESULT "+json.dumps(dict(mapping=mapping,load_seconds=load,
          tokenize_seconds=warm,rss_kib=resource.getrusage(resource.RUSAGE_SELF).ru_maxrss),ensure_ascii=False))

def fixture(name):
    f=json.loads((HERE/name).read_text())
    rows=[];questions=[]
    for e in f["episodes"]:
        for i,body in enumerate(e["turns"]):
            rows.append(dict(id=e["id"]+"-"+str(i),text=body,parent=e["id"]+"-"+str(i-1) if i else "",day=100+len(rows)/24))
        questions.append(dict(query=e["query"],gold=e["gold"],category=e["category"]))
    questions.extend(f["extra_queries"])
    return dict(rows=rows,questions=questions)

def main():
    datasets={n:fixture(n) for n in ("fixture.json","fixture_holdout.json")}
    texts=sorted({""}|{r["text"] for p in datasets.values() for r in p["rows"]}|{q["query"] for p in datasets.values() for q in p["questions"]})
    token_results={};errors={}
    for mode in MODES:
        try:
            p=subprocess.run([sys.executable,__file__,"--worker",mode],input=json.dumps(texts,ensure_ascii=False),
                             text=True,capture_output=True,timeout=180)
            if p.returncode:
                raise RuntimeError(p.stderr[-1500:] or p.stdout[-1500:])
            lines=[s for s in p.stdout.splitlines() if s.startswith("TOKEN_RESULT ")]
            if len(lines)!=1:
                raise RuntimeError("missing framed result")
            token_results[mode]=json.loads(lines[0].split(" ",1)[1])
            print("SEGMENTER",mode,"loaded",flush=True)
        except Exception as exc:
            errors[mode]=str(exc)
            print("SEGMENTER",mode,"FAILED",str(exc)[:1000],flush=True)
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
            for mode in ("bigram",*token_results):
                if mode=="bigram":
                    variant=source
                else:
                    variant=patched+"""\nexport function maCues(s){
 const words=TOKEN_MAP[s];
 if(!Array.isArray(words))throw Error('unregistered text');
 return words;
}
const TOKEN_MAP="""+json.dumps(token_results[mode]["mapping"],ensure_ascii=False)+";"
                (d/"dsh_ma.mjs").write_text(variant)
                out=subprocess.check_output(["node",str(d/"runner.mjs")],input=json.dumps(payload,ensure_ascii=False),text=True)
                results[name][mode]=json.loads(out)
    report=dict(results=results,errors=errors,tokenizers=token_results,text_count=len(texts))
    (HERE/"trained_results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")
    compact=dict(errors=errors,text_count=len(texts),tokenizers={k:{a:v[a] for a in ("load_seconds","tokenize_seconds","rss_kib")} for k,v in token_results.items()},
      datasets={name:{k:dict(summary=v["summary"],stats=v["stats"],index_bytes=v["index_bytes"],avg_query_ms=v["avg_query_ms"],
      missed=[q["query"] for q in v["queries"] if q["gold"] and not q["matched"]]) for k,v in modes.items()} for name,modes in results.items()})
    print("BENCHMARK "+json.dumps(compact,ensure_ascii=False),flush=True)
    for s in ["新项目命名为云棱舟。","云棱舟有什么用途？","我读完了科幻小说三体。","三体讲了哪些主题？","我把新工具叫作霁岚镜。","霁岚镜是做什么的？"]:
        print("CUES "+json.dumps(dict(text=s,variants={m:v["mapping"][s] for m,v in token_results.items() if s in v["mapping"]}),ensure_ascii=False))
    assert "jieba" in token_results and any(m in token_results for m in ("pkuseg","thulac")), "no trained alternative evaluated"

if __name__=="__main__":
    if len(sys.argv)>2 and sys.argv[1]=="--worker":
        worker(sys.argv[2])
    else:
        main()
