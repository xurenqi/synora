"""Replay confirmed versioned review writes without repeating model calls.

Use the original prompt receipt and revalidate the reconstructed window.
No replay of ambiguous provider attempts and no replay of long-term promotion.
"""
import json
from . import ace, feedback, ma_learning, ma_supersedes

TOPIC = "rebuild.ma.review.applied"

def marked(db, owner, event, provider):
    return db.execute("""SELECT 1 FROM events WHERE actor=? AND topic=?
        AND json_extract(payload,'$.chat_event')=? AND json_extract(payload,'$.provider')=?""",
        (owner,TOPIC,event,provider)).fetchone() is not None

def apply_completed(db, store, owner, session, event, provider):
    if marked(db,owner,event,provider):
        return "already_applied"
    row = db.execute("""SELECT t.id,e.payload,c.created FROM rebuild_turns t
        JOIN rebuild_sessions s ON s.id=t.session JOIN events e ON e.seq=t.event
        JOIN model_calls c ON c.event_seq=t.event
        WHERE s.owner=? AND s.id=? AND t.event=? AND t.state='done'
        AND e.actor=? AND c.provider=? AND c.slot=? AND c.status='done'
        AND NOT EXISTS (SELECT 1 FROM rebuild_session_options o
            WHERE o.session=s.id AND o.deleted_at IS NOT NULL)""",
        (owner,session,event,owner,provider,feedback.SLOT)).fetchone()
    if not row or json.loads(row["payload"]).get("ma_review_due") is not True:
        return "unavailable"
    def finish(status):
        store._event(db,TOPIC,{"chat_event":event,"provider":provider,"status":status},owner)
        return status
    note = feedback.existing(db,event,provider,row["id"])
    if not note or not note.get("note"):
        return finish("invalid_receipt")
    prompt = db.execute("""SELECT payload FROM events WHERE actor=? AND topic='rebuild.cognition.prompt.used'
        AND json_extract(payload,'$.chat_event')=? AND json_extract(payload,'$.provider')=?
        AND json_extract(payload,'$.slot')=? AND created<=? ORDER BY seq DESC LIMIT 1""",
        (owner,event,provider,feedback.SLOT,row["created"])).fetchone()
    if not prompt:
        return finish("missing_snapshot")
    snapshot = json.loads(prompt[0]).get("context") or {}
    data = snapshot.get("data") or {}
    window = ace.teaching_window(db,owner,session,event,provider)
    if len(window)!=ace.review_window_size(json.loads(row["payload"])):
        return finish("changed_window")
    ma_learning.review_sources(db,owner,window)
    dialogue = [{k:v for k,v in r.items() if k not in ("turn","_context_pool")} for r in window]
    skip_refs=set()
    if data.get("feedback_format") in (feedback.COMPACT_FORMAT,feedback.SELECTIVE_FORMAT):
        # Compact aliases are not source IDs. Bind the full uncompressed
        # original window and validate the actual model-facing projection.
        if snapshot.get("review_basis")!=feedback.review_basis(window):
            return finish("changed_window")
        if data.get("feedback_format")==feedback.SELECTIVE_FORMAT:
            actual=data.get("recent_dialogue")
            if not isinstance(actual,list) or any(not isinstance(r,dict) for r in actual):
                return finish("changed_window")
            skip_refs={r.get("ref") for r in actual
                       if r.get("visible_context")=={"complete":False,"ace_review":"already_labeled"}
                       and isinstance(r.get("ref"),str)}
            if not skip_refs or skip_refs!=feedback.eligible_ace_skips(window,skip_refs):
                return finish("changed_window")
            # Confirm those labels still exist; new labels since the call do
            # not change the original projection or MA source receipt.
            if not skip_refs.issubset(feedback.labeled_ace_refs(db,owner,window)):
                return finish("changed_window")
        compact_dialogue,compact_pool=feedback.compact_teaching(window,skip_refs)
        if compact_dialogue!=data.get("recent_dialogue") or compact_pool!=data.get("context_pool"):
            return finish("changed_window")
    elif ("feedback_format" in data or dialogue!=data.get("recent_dialogue")
            or window[-1].get("_context_pool",{})!=data.get("context_pool")):
        return finish("changed_window")
    routes=ace.routes(db,owner)
    current={k:{f:v[f] for f in ("name","steps","revision")} for k,v in routes.items()}
    n=note["note"]
    # Caller owns transaction/savepoint. All learning writes and marker commit together.
    ma_learning.apply_review(db,owner,window,n.get("ma_reviews"))
    ma_supersedes.apply_review(db,owner,window,n.get("ma_corrections"))
    # Independent route labels require the exact route revision used by the teacher.
    if current==data.get("ace_routes"):
        proposals=n.get("ace_routes")
        if skip_refs and isinstance(proposals,list):
            proposals=[p for p in proposals if isinstance(p,dict)
                       and isinstance(p.get("ref"),str) and p["ref"] not in skip_refs]
        ace.teach(db,owner,event,window,proposals,routes)
        return finish("applied")
    return finish("ma_applied_route_changed")

def recover_oldest(db,store,owner,session,provider,before_event):
    row=db.execute("""SELECT t.event FROM rebuild_turns t JOIN rebuild_sessions s ON s.id=t.session
        JOIN events e ON e.seq=t.event JOIN model_calls c ON c.event_seq=t.event
        WHERE s.owner=? AND s.id=? AND e.actor=? AND t.state='done' AND t.event<=?
        AND json_extract(e.payload,'$.ma_review_due')=1 AND c.provider=? AND c.slot=? AND c.status='done'
        AND NOT EXISTS (SELECT 1 FROM events a WHERE a.actor=? AND a.topic=?
            AND json_extract(a.payload,'$.chat_event')=t.event AND json_extract(a.payload,'$.provider')=?)
        ORDER BY t.event LIMIT 1""",(owner,session,owner,before_event,provider,feedback.SLOT,owner,TOPIC,provider)).fetchone()
    if row:
        return apply_completed(db,store,owner,session,row[0],provider)
