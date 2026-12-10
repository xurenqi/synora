"""Independent experiment: exact production MA code, alternative cue functions only."""
import json
import pathlib
import subprocess
import tempfile
import time
from jieba import posseg

ROOT=pathlib.Path(__file__).resolve().parents[3]
HERE=pathlib.Path(__file__).resolve().parent
FIXTURE=json.loads((HERE/"fixture.json").read_text())
STOP={"the","and","this","that","with","我们","这个","那个"}

def words(text):
    # Keep the same minimum length and stop list as production; no noun-only
    # restriction, so verbs and relation cues still participate.
    return sorted({w.word.lower() for w in posseg.cut(text,HMM=False)
                   if len(w.word)>=2 and w.word.isalnum() and w.word.lower() not in STOP})[:32]

def main():
    rows=[]
    questions=[]
    for e in FIXTURE["episodes"]:
        for i,body in enumerate(e["turns"]):
            rows.append(dict(id=e["id"]+"-"+str(i),text=body,parent=e["id"]+"-"+str(i-1) if i else "",day=100+len(rows)/24))
        questions.append(dict(query=e["query"],gold=e["gold"],category=e["category"]))
    questions.extend(FIXTURE["extra_queries"])
    payload=dict(rows=rows,questions=questions)
    source=(ROOT/"rebuild/ma_runtime/dsh_ma.mjs").read_text()
    persistent=(ROOT/"rebuild/ma_runtime/persistent_ma.mjs").read_text()
    anchor="export function maCues(s){"
    assert source.count(anchor)==1
    # Original code remains intact, including the baseline tokenizer.
    source=source.replace(anchor,"function originalCues(s){")
    t=time.perf_counter()
    mapping={s:words(s) for s in sorted({r["text"] for r in rows}|{q["query"] for q in questions}|{""})}
    tokenize_seconds=time.perf_counter()-t
    with tempfile.TemporaryDirectory() as d:
        d=pathlib.Path(d)
        (d/"persistent_ma.mjs").write_text(persistent)
        (d/"dsh_ma.mjs").write_text(source+"""
export function maCues(s){
 const base=originalCues(s), words=TOKEN_MAP[s];
 if(MODE==='bigram')return base;
 if(!Array.isArray(words))throw Error('unregistered text');
 if(MODE==='words')return words;
 // Prioritize whole words; preserve other bigrams as fallback under the
 // exact same 32-feature budget. No new weights or tuned thresholds.
 return [...new Set([...words,...base])].slice(0,32).sort();
}
const MODE=process.env.MA_EXPERIMENT_MODE;
const TOKEN_MAP="""+json.dumps(mapping,ensure_ascii=False)+";")
        (d/"runner.mjs").write_text((HERE/"runner.mjs").read_text())
        results={}
        import os
        for mode in ("bigram","words","hybrid"):
            raw=subprocess.check_output(["node",str(d/"runner.mjs")],input=json.dumps(payload,ensure_ascii=False),text=True,env={**os.environ,"MA_EXPERIMENT_MODE":mode})
            results[mode]=json.loads(raw)
        # Baseline parity with the untouched upstream source.
        (d/"dsh_ma.mjs").write_text((ROOT/"rebuild/ma_runtime/dsh_ma.mjs").read_text())
        raw=subprocess.check_output(["node",str(d/"runner.mjs")],input=json.dumps(payload,ensure_ascii=False),text=True)
        untouched=json.loads(raw)
        assert results["bigram"]["queries"]==untouched["queries"]
        assert results["bigram"]["stats"]==untouched["stats"]
    report=dict(fixture_episodes=len(FIXTURE["episodes"]),questions=len(questions),tokenize_seconds=tokenize_seconds,baseline_parity=True,results=results)
    print(json.dumps(report,ensure_ascii=False,indent=2))
    (HERE/"results.json").write_text(json.dumps(report,ensure_ascii=False,indent=2)+"\n")

if __name__=="__main__":
    main()
