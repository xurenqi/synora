"""Explicit, bounded model feedback over real conversation events.

The call ledger is the durable source. Interpretations are not external facts,
instructions or new user messages. No separate inference loop or history copy.
"""
from __future__ import annotations

import json
import re
from synora.store import Conflict
from . import cognitive_prompts as cp
from . import ace

MA_REVIEW_INSTRUCTION = "\n仅评价带 ma_source 的轮次。按该轮原问题评价实际引用片段是否有帮助。可选 ma_reviews 数组，每项为 {ref:轮次字符串,rating:1或-1}；无法判断时省略。若该轮用户明确纠正同一主体的同一事项，且 ma_source 是旧用户原话，可另给 ma_corrections 数组，每项 {ref:轮次字符串,old_quote:旧片段原话,new_quote:该轮用户纠正原话}。仅记录明确事实替代，不把临时情况、评价或不同事项当作纠正；不确定则省略。"

SLOT = "rebuild-feedback"
MAX_NOTE = 1200
MAX_PACKET = 2200
MAX_STATE = 400
MAX_CHAT_CONTEXT = 360
SELECTOR = cp.DEFAULT_PROVIDER


def _internal(value):
    """A small, inferred self-state only, never a configured environment write."""
    if not isinstance(value, dict) or set(value) != {"properties", "body"}:
        return None
    props, body = value["properties"], value["body"]
    if not isinstance(props, dict) or len(props) > 8 or not isinstance(body, str):
        return None
    for k,v in props.items():
        if not isinstance(k,str) or not k.strip() or len(k)>40:
            return None
        if not (v is None or type(v) in (bool, int, float, str)):
            return None
        if type(v) in (int,float) and not (-10**9 <= v <= 10**9):
            return None
    try:
        text = json.dumps(value,ensure_ascii=False,allow_nan=False,separators=(",",":"))
    except (ValueError,TypeError):
        return None
    return value if len(text)<=MAX_STATE else None


def _note(row):
    if row is None or row["status"] != "done":
        return None
    try:
        body = json.loads(row["result"])["text"]
    except (ValueError, TypeError, KeyError):
        return None
    if not isinstance(body, str) or not body.strip() or len(body) > MAX_PACKET:
        return None
    internal = None
    selected = None
    body=body.strip()
    if body.startswith("```"):
        body=re.sub(r"^```(?:json)?\s*|\s*```$","",body,flags=re.I).strip()
    proposal=None
    ma_reviews=None
    ma_corrections=None
    teaching=None
    revision=None
    suggestion=None
    if body.startswith("{"):
        try:
            packet = json.loads(body)
        except ValueError:
            return None
        if not isinstance(packet,dict) or set(packet)-{"note","internal_state","chat_context","long_term","ace_routes","memory_revision","prompt_suggestion","ma_reviews","ma_corrections"}:
            return None
        body = packet.get("note")
        if not isinstance(body,str) or not body.strip() or len(body)>MAX_NOTE:
            return None
        internal = _internal(packet.get("internal_state"))
        proposal=packet.get("long_term")
        ma_reviews=packet.get("ma_reviews")
        ma_corrections=packet.get("ma_corrections")
        teaching=packet.get("ace_routes")
        revision=packet.get("memory_revision")
        suggestion=packet.get("prompt_suggestion")
        candidate = packet.get("chat_context")
        if isinstance(candidate,str) and len(candidate)<=MAX_CHAT_CONTEXT:
            selected = candidate.strip()
    if len(body)>MAX_NOTE:
        return None
    note = {"body": body, "provider": row["provider"], "turn": row["turn"]}
    if selected is not None:
        note["chat_context"] = selected
    if isinstance(proposal,dict) and set(proposal) in ({"body","quote"},{"body","quote","ref"}) and all(isinstance(v,str) and len(v)<=240 for v in proposal.values()):
        note["long_term"]=proposal
    if isinstance(ma_reviews,list) and len(ma_reviews)<=6:
        note["ma_reviews"]=ma_reviews
    if isinstance(ma_corrections,list) and len(ma_corrections)<=6:
        note["ma_corrections"]=ma_corrections
    if isinstance(teaching,list) and len(teaching)<=6:
        note["ace_routes"]=teaching
    if isinstance(revision,dict) and set(revision)=={"id","revision","action","body","quote"}:
        if type(revision["revision"]) is int and all(isinstance(revision[k],str) and len(revision[k])<=240 for k in ("id","action","body","quote")):
            note["memory_revision"]=revision
    if isinstance(suggestion,dict) and set(suggestion)=={"name","reason","change"}:
        if isinstance(suggestion["name"],str) and suggestion["name"] in cp.DEFAULTS and all(isinstance(suggestion[k],str) and 0<len(suggestion[k].strip())<=240 for k in ("reason","change")):
            note["prompt_suggestion"]=suggestion
    if internal is not None:
        note["internal_state"] = {**internal,"turn":row["turn"]}
    return note


def perspectives(db, owner):
    """Latest valid interpretation per provider, ordered by source evidence.

    Older source turns may be examined without replacing newer evidence.
    The durable call ledger remains the only store for interpretation text.
    """
    rows = db.execute("""SELECT c.provider,c.status,c.result,t.id AS turn
        FROM model_calls c JOIN rebuild_turns t ON t.event=c.event_seq
        JOIN rebuild_sessions s ON s.id=t.session
        WHERE s.owner=? AND NOT EXISTS (SELECT 1 FROM rebuild_session_options so WHERE so.session=s.id AND so.deleted_at IS NOT NULL) AND t.state='done' AND c.slot=? AND c.status='done'
        ORDER BY c.event_seq DESC,c.created DESC,c.provider""", (owner, SLOT))
    latest_by_provider = {}
    for row in rows:
        provider = row["provider"]
        if provider in latest_by_provider and "internal_state" in latest_by_provider[provider]:
            continue
        if provider not in latest_by_provider and len(latest_by_provider) == 2:
            continue
        note = _note(row)
        if note is None:
            continue
        if provider not in latest_by_provider:
            latest_by_provider[provider] = note
        elif "internal_state" in note:
            latest_by_provider[provider]["internal_state"] = note["internal_state"]
        if len(latest_by_provider)==2 and all("internal_state" in n for n in latest_by_provider.values()):
            break
    return list(latest_by_provider.values())


def auxiliary_context(db, owner, session, now, selector=SELECTOR):
    """One recent interpretation from this session, not a fact or instruction."""
    row=db.execute("""SELECT c.provider,c.status,c.result,c.created,t.id AS turn,t.created AS source_created
        FROM model_calls c JOIN rebuild_turns t ON t.event=c.event_seq
        JOIN rebuild_sessions s ON s.id=t.session
        WHERE s.owner=? AND s.id=? AND NOT EXISTS (SELECT 1 FROM rebuild_session_options so WHERE so.session=s.id AND so.deleted_at IS NOT NULL)
        AND t.state='done' AND c.slot=? AND c.provider=?
        ORDER BY c.event_seq DESC,c.created DESC LIMIT 1""",(owner,session,SLOT,selector)).fetchone()
    if row is None or not 0 <= now-row["source_created"] <= 3600:
        return None
    note=_note(row)
    if not note:
        return None
    body=note["body"]
    # Obvious self-identification errors must not become dialogue identity.
    if re.search(r"(?i)我(?:是|叫|的名字是)\s*(?:通义千问|千问|qwen|deepseek|深度求索)",body):
        return None
    return {"body":body,"turn":note["turn"],"created":row["source_created"]}


def selected_context(db, owner, now, selector=SELECTOR):
    """Only an explicit, recent selection by Qwen reaches dialogue.

    Missing/invalid/empty selection or an unconfirmed latest attempt means
    no extra context. Legacy notes are never automatically forwarded.
    """
    row = db.execute("""SELECT c.provider,c.status,c.result,c.created,t.id AS turn,t.prompt
        FROM model_calls c JOIN rebuild_turns t ON t.event=c.event_seq
        JOIN rebuild_sessions s ON s.id=t.session
        WHERE s.owner=? AND NOT EXISTS (SELECT 1 FROM rebuild_session_options so WHERE so.session=s.id AND so.deleted_at IS NOT NULL) AND c.slot=? AND c.provider=? AND t.state='done'
        ORDER BY c.event_seq DESC,c.created DESC LIMIT 1""",(owner,SLOT,selector)).fetchone()
    if row is None or not 0 <= now-row["created"] <= 3600:
        return None
    note = _note(row)
    if not note or not note.get("chat_context"):
        return None
    # A retained quote must be actual user text, never a generated self-claim.
    if note["chat_context"] not in row["prompt"]:
        return None
    return {"body":note["chat_context"],"turn":note["turn"],"provider":selector}


def activity(db, owner):
    """Derived, owner-scoped history of actual feedback receipts; no raw reasoning."""
    rows=db.execute("""SELECT c.provider,c.status,c.result,c.created,t.id AS turn
        FROM model_calls c JOIN rebuild_turns t ON t.event=c.event_seq
        JOIN rebuild_sessions s ON s.id=t.session
        WHERE s.owner=? AND NOT EXISTS (SELECT 1 FROM rebuild_session_options so
            WHERE so.session=s.id AND so.deleted_at IS NOT NULL) AND c.slot=?
        ORDER BY c.event_seq DESC,c.created DESC""",(owner,SLOT))
    counts={"valid":0,"invalid":0,"uncertain":0,"pending":0}
    recent=[]
    for row in rows:
        note=_note(row)
        status=("valid" if note else "invalid") if row["status"]=="done" else row["status"]
        counts[status]=counts.get(status,0)+1
        if len(recent)<30:
            recent.append({"provider":row["provider"],"turn":row["turn"],"created":row["created"],
                "status":status,"note":note})
    return {"counts":counts,"recent":recent}


def latest(db, owner):
    notes = perspectives(db, owner)
    return notes[0] if notes else None


def existing(db, event, provider, turn):
    row = db.execute("""SELECT provider,status,result FROM model_calls
        WHERE event_seq=? AND provider=? AND slot=?""", (event, provider, SLOT)).fetchone()
    if row is None:
        return None
    if row["status"] != "done":
        raise Conflict("feedback pending or uncertain")
    note = _note({**dict(row), "turn": turn})
    return {"state": "done", "note": note} if note else {"state": "invalid", "note": None}


def messages(turn, layers, prior, state=None, observed_internal=None, observed_recall=None, *, select_for_chat=False, manual=None, base_cognition=None, long_term=None, prompts=None, teaching_window=None, route_options=None):
    if select_for_chat:
        prior = [{k:v for k,v in n.items() if k in ("body","turn","internal_state","chat_context")} for n in prior]
        observed_internal = [{k:v for k,v in n.items() if k!="provider"} for n in (observed_internal or [])]
        if observed_recall:
            observed_recall = {k:v for k,v in observed_recall.items() if k!="provider"}
    data = {"observation": {"user": turn["prompt"], "assistant": turn["answer"],
                           "reply_provider": turn["provider"]},
            "owner_notes": layers["L2"]["body"], "previous_interpretations": prior}
    if select_for_chat:
        data["observation"].pop("reply_provider",None)
    if manual:
        data["owner_supplement"]={k:v["body"] for k,v in manual.items() if v.get("body")}
    if observed_recall:
        data["associative_recall_at_observation"] = observed_recall
    if observed_internal:
        data["inferred_state_at_observation"] = observed_internal
    if state is not None and state["blocks"]:
        data["configured_state_at_observation"] = state["blocks"]
    if select_for_chat:
        if state is None:
            data["environment_update"]="无明显变化"
        data["existing_long_term"]=long_term or []
        data["identity_background"] = {k:layers[k]["body"] for k in ("L0","L1")}
        if base_cognition is not None:
            data["identity_background"]["base_l0"]=base_cognition
    selection_prompt=(cp.text(prompts,"selection")+cp.text(prompts,"promotion")+cp.REVISIONS) if select_for_chat else ""
    if teaching_window:
        data["recent_dialogue"]=[{k:v for k,v in row.items() if k not in ("turn","_context_pool")} for row in teaching_window]
        data["context_pool"]=teaching_window[-1].get("_context_pool",{})
        data["ace_routes"]={k:{"name":v["name"],"steps":v["steps"],"revision":v.get("revision",0)} for k,v in route_options.items()}
        selection_prompt+=ace.TEACHING_PROTOCOL
        if any(row.get("ma_source") for row in teaching_window):
            selection_prompt+=MA_REVIEW_INSTRUCTION

    # Stable background precedes changing observations; field meaning and
    # existing parser/receipt structure stay unchanged.
    order=("identity_background","owner_notes","owner_supplement","existing_long_term","ace_routes")
    ordered={k:data[k] for k in order if k in data}
    ordered.update((k,v) for k,v in data.items() if k not in ordered and k!="observation")
    ordered["observation"]=data["observation"]
    return [
        {"role":"system","content":cp.text(prompts,"feedback")+selection_prompt},
        {"role": "user", "content": json.dumps(ordered, ensure_ascii=False, separators=(",", ":"))}
    ]
