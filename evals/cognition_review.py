"""Offline cognition evaluation preparation and human review aggregation.

No inference, production database access, or semantic keyword grader.
Inputs exclude reference answers. Review cells require explicit evidence notes;
unknown is never counted as success. Each run is bound to its exact suite.
"""
from __future__ import annotations
import argparse
from collections import Counter
import hashlib
import json
from pathlib import Path

CRITERIA=("retention","attribution","grounding","correction","continuity",
          "deduplication","scope","usability","reversibility")

def read_json(path):
    def unique(pairs):
        d={}
        for k,v in pairs:
            if k in d:raise ValueError("duplicate JSON key")
            d[k]=v
        return d
    return json.loads(Path(path).read_text(encoding="utf-8"),object_pairs_hook=unique)

def fingerprint(value):
    return hashlib.sha256(json.dumps(value,sort_keys=True,ensure_ascii=False,
        allow_nan=False,separators=(",",":")).encode()).hexdigest()

def validate(suite):
    if not isinstance(suite,dict) or suite.get("version")!=1 or suite.get("synthetic") is not True:
        raise ValueError("explicit synthetic suite v1 required")
    cases=suite.get("cases")
    if not isinstance(cases,list) or not 1<=len(cases)<=1000:
        raise ValueError("bounded cases required")
    seen=set()
    for c in cases:
        if not isinstance(c,dict) or set(c)!={"id","category","at","state","message","reference","retrieval"}:
            raise ValueError("invalid case")
        if not isinstance(c["id"],str) or not c["id"] or c["id"] in seen:
            raise ValueError("unique case ID required")
        seen.add(c["id"])
        if any(not isinstance(c[k],str) or not c[k].strip() for k in ("category","at","message")):
            raise ValueError("case context required")
        if not isinstance(c["state"],list) or any(not isinstance(s,dict) or set(s)!={"id","text","status"} or
            any(not isinstance(v,str) or not v.strip() for v in s.values()) for s in c["state"]):
            raise ValueError("invalid pre-state")
        ids=[s["id"] for s in c["state"]]
        if len(ids)!=len(set(ids)):raise ValueError("duplicate pre-state claim ID")
        ref=c["reference"]
        if not isinstance(ref,dict) or set(ref)!={"decision","feedback","required","forbidden","criteria"}:
            raise ValueError("invalid reference")
        if (ref["decision"],ref["feedback"]) not in (("yes","applied"),("no","no_change"),("either","optional")):
            raise ValueError("inconsistent reference")
        for key in ("required","forbidden"):
            if not isinstance(ref[key],list) or not ref[key] or any(not isinstance(v,str) or not v.strip() for v in ref[key]):
                raise ValueError("review guidance required")
        k=ref["criteria"]
        if not isinstance(k,list) or not k or any(v not in CRITERIA for v in k) or len(set(k))!=len(k):
            raise ValueError("invalid criteria")
        r=c["retrieval"]
        if r is not None and (not isinstance(r,dict) or set(r)!={"query","expected"} or
            any(not isinstance(v,str) or not v.strip() for v in r.values())):
            raise ValueError("invalid retrieval probe")
    return suite

def prepare(suite):
    """Separate review-only answers from inputs. Retrieval happens AFTER update."""
    validate(suite)
    return {"suite_sha256":fingerprint(suite),"synthetic":True,"cases":[
        {**{k:c[k] for k in ("id","at","state","message")},
         "retrieval_query":c["retrieval"]["query"] if c["retrieval"] else None}
        for c in suite["cases"]]}

def review_template(suite):
    validate(suite)
    return {"suite_sha256":fingerprint(suite),"run_id":"","candidate":"","reviewer":"",
        "cases":[{"id":c["id"],"decision":"unknown","feedback":"unknown",
                  "evidence":"","checks":{k:{"status":"unknown","note":""}
                                      for k in c["reference"]["criteria"]},
                  "retrieval":{"status":"unknown","note":""} if c["retrieval"] else None}
                 for c in suite["cases"]]}

def aggregate(suite,review):
    """Score decision/outcome contracts and aggregate separate human semantics.

    Feedback 'not_run' is correct for NO, never evidence of an applied change.
    For ambiguous references either valid decision is acceptable; semantics
    still need human review. Invalid/missing/error are failures, not NO.
    """
    validate(suite)
    if not isinstance(review,dict) or set(review)!={"suite_sha256","run_id","candidate","reviewer","cases"}:
        raise ValueError("invalid review")
    if review["suite_sha256"]!=fingerprint(suite):raise ValueError("suite fingerprint differs")
    if any(not isinstance(review[k],str) or not review[k].strip() for k in ("run_id","candidate","reviewer")):
        raise ValueError("run, candidate and reviewer required")
    rows=review["cases"]
    if not isinstance(rows,list) or any(not isinstance(r,dict) or
        set(r)!={"id","decision","feedback","evidence","checks","retrieval"} or not isinstance(r["id"],str) for r in rows):
        raise ValueError("invalid review rows")
    actual={r["id"]:r for r in rows}
    if len(actual)!=len(rows) or set(actual)!={c["id"] for c in suite["cases"]}:
        raise ValueError("exact case coverage required")
    decisions=Counter();feedback=Counter();semantic={k:Counter() for k in CRITERIA}
    retrieval=Counter();cases=[]
    def cell(v):
        if not isinstance(v,dict) or set(v)!={"status","note"} or v["status"] not in ("pass","fail","unknown") or not isinstance(v["note"],str):
            raise ValueError("invalid review cell")
        if v["status"]!="unknown" and not v["note"].strip():raise ValueError("judgment requires evidence note")
        return v["status"]
    for c in suite["cases"]:
        r=actual[c["id"]];ref=c["reference"];d,f=r["decision"],r["feedback"]
        if d not in ("yes","no","missing","invalid","error","unknown") or f not in ("applied","no_change","not_run","rejected","error","unknown"):
            raise ValueError("invalid actual result")
        if not isinstance(r["evidence"],str) or ((d!="unknown" or f!="unknown") and not r["evidence"].strip()):
            raise ValueError("actual decision/outcome requires evidence note")
        ds="unknown" if d=="unknown" else "pass" if d==ref["decision"] or (ref["decision"]=="either" and d in ("yes","no")) else "fail"
        if d=="unknown" or f=="unknown":fs="unknown"
        elif d=="no":
            fs="pass" if f=="not_run" and ref["feedback"] in ("no_change","optional") else "fail"
        elif d=="yes":
            fs="pass" if ((ref["feedback"]=="applied" and f=="applied") or
                (ref["feedback"]=="no_change" and f=="no_change") or
                (ref["feedback"]=="optional" and f in ("applied","no_change"))) else "fail"
        else:fs="fail"
        if not isinstance(r["checks"],dict) or set(r["checks"])!=set(ref["criteria"]):
            raise ValueError("exact review criteria required")
        checks={k:cell(v) for k,v in r["checks"].items()}
        for k,v in checks.items():semantic[k][v]+=1
        if c["retrieval"] is not None:
            rs=cell(r["retrieval"]);retrieval[rs]+=1
        elif r["retrieval"] is not None:raise ValueError("unexpected retrieval review")
        else:rs=None
        decisions[ds]+=1;feedback[fs]+=1
        statuses=[ds,fs,*checks.values()]+([rs] if rs is not None else [])
        cases.append({"id":c["id"],"decision":ds,"feedback":fs,"semantic":checks,
                      "retrieval":rs,"status":"fail" if "fail" in statuses else "unknown" if "unknown" in statuses else "pass"})
    def counts(c):
        return {"pass":c["pass"],"fail":c["fail"],"unknown":c["unknown"],"total":sum(c.values())}
    return {"suite_sha256":review["suite_sha256"],"run_id":review["run_id"],
            "candidate":review["candidate"],"reviewer":review["reviewer"],
            "decision":counts(decisions),"feedback":counts(feedback),
            "criteria":{k:counts(v) for k,v in semantic.items()},
            "retrieval":counts(retrieval),"cases_total":counts(Counter(c["status"] for c in cases)),
            "cases":cases}

def main():
    p=argparse.ArgumentParser(description=__doc__)
    p.add_argument("suite");p.add_argument("--mode",choices=("inputs","review","aggregate"),required=True)
    p.add_argument("--review")
    a=p.parse_args();s=read_json(a.suite)
    if a.mode=="aggregate":
        if not a.review:p.error("--review is required")
        value=aggregate(s,read_json(a.review))
    else:
        if a.review:p.error("--review only for aggregate")
        value=prepare(s) if a.mode=="inputs" else review_template(s)
    print(json.dumps(value,ensure_ascii=False,indent=2))

if __name__=="__main__":main()
