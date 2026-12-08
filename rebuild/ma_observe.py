"""Read-only owner-scoped MA observation, projected from existing receipts.

No new model calls or learning. Missing historical receipts stay unknown.
Candidate bodies are re-resolved through the existing digest/privacy checks.
"""
import json
import math
from . import ma_learning, ma_settings

LIMIT=30
REASONS={"calibrated_candidate","calibrated_rejection","empty_or_excluded","shadow_proposed","no_candidate","empty_history","empty_query","route_ineligible","worker_unavailable"}
SELECTIONS={"projected","no_selection","other_evidence","context_budget","invalid_selection","source_changed",
            "excluded_source","selection_unavailable","no_revision"}
COUNTERS=("history_events","visible_turns","raw_candidates","archive_candidates","visible_filtered","invalid_filtered")

def obj(raw):
    try:
        x=json.loads(raw)
        return x if isinstance(x,dict) else {}
    except (TypeError,ValueError):return {}

def number(value):
    return round(value,6) if type(value) in (float,int) and math.isfinite(value) else None

def view(chat,owner,request=None):
    with chat.store.transaction(write=False) as db:
        where=" AND t.id=?" if request is not None else ""
        params=(owner,request,LIMIT) if request is not None else (owner,LIMIT)
        turns=db.execute("""SELECT t.id,t.event,t.prompt,t.created,t.state,t.provider FROM rebuild_turns t
            JOIN rebuild_sessions s ON s.id=t.session WHERE s.owner=?
            AND NOT EXISTS (SELECT 1 FROM rebuild_session_options o WHERE o.session=s.id AND o.deleted_at IS NOT NULL)
            """+where+" ORDER BY t.created DESC,t.event DESC LIMIT ?",params).fetchall()
        config=ma_settings.read(db,owner)
        if not turns:return {"mode":config["mode"],"archive":config["archive"],"limit":LIMIT,"records":[],"counts":{"turns":0,"attempted":0,"with_candidates":0,"projected":0,"no_candidate":0,"unknown":0}}
        turnids=[t["id"] for t in turns];events=[t["event"] for t in turns]
        byevent={t["event"]:t["id"] for t in turns}
        marks=",".join("?" for _ in turns)
        proposals={};selections={}
        for e in db.execute("""SELECT topic,payload,created FROM events WHERE actor=? AND seq>=?
            AND ((topic='rebuild.ma.shadow' AND json_extract(payload,'$.turn') IN ("""+marks+"""))
              OR (topic='rebuild.ma.selection' AND json_extract(payload,'$.chat_event') IN ("""+marks+""")))
            ORDER BY seq""",(owner,min(events),*turnids,*events)):
            p=obj(e["payload"])
            if e["topic"]=="rebuild.ma.shadow":
                proposals[p["turn"]]=p
            else:
                selections[byevent[p["chat_event"]]]=(p,e["created"])
        # No model text or provider reasoning read. Only completion status.
        calls={}
        for r in db.execute("SELECT event_seq,provider,slot,status,created FROM model_calls WHERE event_seq IN ("+marks+") AND slot IN ('rebuild-chat','rebuild-chat-final','rebuild-cognition-preflight','rebuild-cognition-judge')",events):
            calls.setdefault(r["event_seq"],[]).append(r)
        out=[]
        for t in turns:
            p=proposals.get(t["id"])
            record={"turn":t["id"],"created":t["created"],"state":t["state"],
                    "query":t["prompt"][:100] if ma_learning.safe(t["prompt"]) else None,
                    "recorded":p is not None,"candidates":[],"candidate_count":0,"selection":"unknown",
                    "generation":"unknown"}
            if p is not None:
                reason=p.get("reason")
                record["reason"]=reason if reason in REASONS else "unknown"
                record["route"]=p.get("route") if isinstance(p.get("route"),str) and len(p["route"])<=20 else None
                record["mode"]=p.get("mode") if p.get("mode") in ma_settings.MODES else None
                record["archive"]=p.get("archive") if type(p.get("archive")) is bool else None
                diag=p.get("diagnostics")
                if isinstance(diag,dict):
                    record["diagnostics"]={k:diag[k] for k in COUNTERS if type(diag.get(k)) is int and 0<=diag[k]<=10000}
                    for key in ("intent","gate_accepted","gate_probability","evidence_validity","conflict","sufficient","explanation_required"):
                        if key in diag:
                            record["diagnostics"][key]=diag[key]
                raw=p.get("candidates",[])
                raw=[x for x in raw[:3] if isinstance(x,dict)] if isinstance(raw,list) else []
                record["candidate_count"]=len(raw)
                # Existing offers validate source ownership, deletion, digest and sensitive content.
                safe={x["ref"]:x for x in ma_learning.options(db,owner,t["id"])} if raw else {}
                offered=p.get("offered_refs")
                selected,selected_at=selections.get(t["id"],({},None))
                status=selected.get("status")
                record["selection"]=status if status in SELECTIONS else "unknown"
                if status=="projected" and selected_at is not None:
                    matching=[r for r in calls.get(t["event"],[]) if r["provider"]==t["provider"] and r["slot"] in ("rebuild-chat","rebuild-chat-final") and r["created"]>=selected_at]
                    if any(r["status"]=="done" for r in matching):record["generation"]="completed"
                    elif matching:record["generation"]="not_confirmed"
                    else:record["generation"]="not_recorded"
                for item in raw:
                    ref=item.get("ref")
                    if not isinstance(ref,str) or ref not in safe:continue
                    option=safe[ref]
                    record["candidates"].append({"ref":ref,"role":option["role"],"quote":option["quote"],"rating":option["rating"],
                        "score":number(item.get("score")),"gain":number(item.get("gain")),
                        "origin":item.get("origin") if item.get("origin") in ("recent","archive") else None,
                        "offered":ref in offered if isinstance(offered,list) else None,
                        "projected":status=="projected" and selected.get("ref")==ref})
                # Historical receipts may establish a projection without recording previews.
                record["offered_count"]=len(offered) if isinstance(offered,list) else None
            out.append(record)
        counts={"turns":len(out),"attempted":sum(r["recorded"] for r in out),
                "with_candidates":sum(r["candidate_count"]>0 for r in out),
                "projected":sum(r["selection"]=="projected" for r in out),
                "no_candidate":sum(r.get("reason")=="no_candidate" for r in out),
                "unknown":sum(not r["recorded"] for r in out)}
        return {"mode":config["mode"],"archive":config["archive"],"limit":LIMIT,"records":out,"counts":counts}
