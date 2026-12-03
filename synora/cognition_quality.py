"""Read-only state quality audit. No model calls, writes, or runtime integration.

Receipt/snapshot lineage is authoritative for which evidence was supplied to
an update, NOT proof that every claim in the resulting body is true.
Model-authored observation_ref is only an optional diagnostic.
"""
from __future__ import annotations
import argparse
from contextlib import closing
import json
from pathlib import Path
import re
import sqlite3

def _object(raw):
    def unique(pairs):
        result={}
        for k,v in pairs:
            if k in result:raise ValueError("duplicate key")
            result[k]=v
        return result
    v=json.loads(raw,object_pairs_hook=unique)
    if not isinstance(v,dict):raise ValueError("expected object")
    return v

def _table(db,name):
    return db.execute("SELECT 1 FROM sqlite_master WHERE type='table' AND name=?",(name,)).fetchone() is not None

def audit(path,target,*,limit=100):
    """Audit one existing state block in a consistent SQLite read snapshot.

    Return bounded metadata only, never body, attrs values or evidence IDs.
    Historical/model quality remains ungraded; anomalies are review signals.
    """
    if not isinstance(target,str) or not re.fullmatch("[0-9a-f]{32}",target):
        raise ValueError("explicit state ID required")
    if type(limit) is not int or not 1<=limit<=1000:raise ValueError("bounded revision limit")
    path=Path(path).expanduser().absolute()
    if not path.is_file():raise FileNotFoundError("existing database required")
    with closing(sqlite3.connect(path.as_uri()+"?mode=ro",uri=True)) as db:
        db.row_factory=sqlite3.Row
        db.execute("PRAGMA query_only=ON")
        db.execute("BEGIN")
        current=db.execute("SELECT * FROM blocks WHERE id=?",(target,)).fetchone()
        if current is None or current["kind"].startswith("evidence."):
            raise ValueError("existing mutable state required")
        rows=db.execute("SELECT * FROM revisions WHERE block_id=? ORDER BY revision DESC LIMIT ?",(target,limit+1)).fetchall()
        truncated=len(rows)>limit
        previous=_object(rows[-1]["snapshot"]) if truncated else None
        rows=list(reversed(rows[:limit]))
        have_experiments=_table(db,"cognitive_experiments")
        have_admissions=_table(db,"observation_admissions")
        out=[]
        for row in rows:
            rev=row["revision"];s=_object(row["snapshot"])
            if not isinstance(s.get("body"),str) or not isinstance(s.get("attrs"),dict):
                raise ValueError("invalid revision snapshot")
            issues=[]
            if s.get("id")!=target or s.get("revision")!=rev or s.get("kind")!=current["kind"]:
                issues.append("revision_snapshot_identity_mismatch")
            if previous is not None and previous.get("revision")!=rev-1 or previous is None and not truncated and rev!=1:
                issues.append("revision_gap")
            if rev==current["revision"] and (s["body"]!=current["body"] or s["attrs"]!=_object(current["attrs"])):
                issues.append("current_snapshot_mismatch")
            unchanged=previous is not None and s["body"]==previous.get("body") and s["attrs"]==previous.get("attrs")
            if unchanged:issues.append("identical_content_revision")
            receipt_count=0;lineage="not_linked";ref_status="not_applicable";event_seq=None
            if have_experiments:
                applied=db.execute("""SELECT x.event_seq,x.receipt,e.payload,e.topic FROM cognitive_experiments x
                    JOIN events e ON e.seq=x.event_seq
                    WHERE json_extract(x.receipt,'$.status')='applied'
                    AND json_extract(x.receipt,'$.block')=?
                    AND json_extract(x.receipt,'$.revision')=?
                    ORDER BY x.event_seq LIMIT 2""",(target,rev)).fetchall()
                receipt_count=len(applied)
                if receipt_count>1:issues.append("multiple_applied_receipts")
                if receipt_count==1:
                    x=applied[0];event_seq=x["event_seq"];payload=_object(x["payload"])
                    snap=payload.get("snapshot");spec=payload.get("spec")
                    if (not isinstance(spec,dict) or spec.get("target")!=target or
                        not isinstance(snap,list) or not snap or not isinstance(snap[0],dict) or
                        snap[0].get("id")!=target or snap[0].get("revision")!=rev-1 or
                        (previous is not None and any(snap[0].get(k)!=previous.get(k) for k in ("body","attrs","kind")))):
                        issues.append("applied_base_snapshot_mismatch")
                    lineage="receipt_only"
                    if have_admissions:
                        a=db.execute("SELECT * FROM observation_admissions WHERE feedback_seq=?",(event_seq,)).fetchone()
                        if a is not None:
                            evidence=db.execute("SELECT * FROM blocks WHERE id=?",(a["evidence_id"],)).fetchone()
                            ev=db.execute("SELECT topic,payload,actor FROM events WHERE seq=?",(a["source_seq"],)).fetchone()
                            hist=db.execute("SELECT actor,snapshot FROM revisions WHERE block_id=? AND revision=1",(a["evidence_id"],)).fetchone()
                            selected=[b for b in (snap if isinstance(snap,list) else []) if isinstance(b,dict) and b.get("id")==a["evidence_id"]]
                            valid=(evidence is not None and evidence["kind"]=="evidence.observation" and evidence["revision"]==1
                                and ev is not None and ev["topic"]=="block.changed" and hist is not None
                                and ev["actor"]==hist["actor"]=="external:"+str(_object(evidence["attrs"]).get("source"))
                                and _object(ev["payload"])=={"id":a["evidence_id"],"revision":1}
                                and len(selected)==1
                                and selected[0]=={k:(_object(evidence["attrs"]) if k=="attrs" else evidence[k]) for k in ("id","kind","body","attrs","revision")}
                                and all(_object(hist["snapshot"]).get(k)==selected[0][k] for k in ("id","kind","body","attrs","revision")))
                            lineage="observation_linked" if valid else "observation_mismatch"
                            if not valid:issues.append("observation_lineage_mismatch")
                            ref=s["attrs"].get("observation_ref")
                            if "observation_ref" not in s["attrs"]:ref_status="absent"
                            elif ref==a["evidence_id"]:ref_status="matches_admission"
                            elif isinstance(ref,str) and db.execute("SELECT 1 FROM blocks WHERE id=? AND kind='evidence.observation'",(ref,)).fetchone():
                                ref_status="different_observation"
                            else:ref_status="unresolved_or_invalid"
                            if ref_status in ("different_observation","unresolved_or_invalid"):
                                issues.append("model_reference_differs_from_admission")
            if row["actor"].startswith("model:") and rev>1 and not receipt_count:
                issues.append("model_revision_without_experiment_receipt")
            out.append({"revision":rev,"body_bytes":len(s["body"].encode("utf-8")),
                "attrs_bytes":len(json.dumps(s["attrs"],ensure_ascii=False,separators=(",",":")).encode("utf-8")),
                "feedback_event":event_seq,"lineage":lineage,"model_reference":ref_status,
                "review_signals":issues})
            previous=s
        if not rows or rows[-1]["revision"]!=current["revision"]:
            raise ValueError("current revision missing from history")
        counts={}
        for r in out:
            for issue in r["review_signals"]:counts[issue]=counts.get(issue,0)+1
        return {"current_revision":current["revision"],"reviewed_revisions":len(out),
                "history_truncated":truncated,"signals":counts,"revisions":out,
                "semantic_quality":"not_evaluated"}

def main():
    p=argparse.ArgumentParser(description="Read-only metadata audit of one cognitive state")
    p.add_argument("--db",required=True);p.add_argument("--target",required=True)
    p.add_argument("--limit",type=int,default=100)
    a=p.parse_args()
    print(json.dumps(audit(a.db,a.target,limit=a.limit),ensure_ascii=False,indent=2))

if __name__=="__main__":main()
