"""Explicit, bounded model feedback over real conversation events.

The call ledger is the durable source. Interpretations are not external facts,
instructions or new user messages. No separate inference loop or history copy.
"""
from __future__ import annotations

import copy
import hashlib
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
    if isinstance(ma_reviews,list) and len(ma_reviews)<=ace.REVIEW_WINDOW:
        note["ma_reviews"]=ma_reviews
    if isinstance(ma_corrections,list) and len(ma_corrections)<=ace.REVIEW_WINDOW:
        note["ma_corrections"]=ma_corrections
    if isinstance(teaching,list) and len(teaching)<=ace.REVIEW_WINDOW:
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


def messages(turn, layers, prior, state=None, observed_internal=None, observed_recall=None, *, select_for_chat=False, manual=None, base_cognition=None, long_term=None, prompts=None, teaching_window=None, route_options=None, pending_longterm=None):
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
        if pending_longterm:
            data["pending_aco_l1"]=pending_longterm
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


# Compact only the model-facing representation. The full source window stays
# in SQLite, and the receipt binds it by digest for version-safe recovery.
COMPACT_FORMAT = "compact-v1"
SELECTIVE_FORMAT = "compact-v2"
SELECTIVE_GUIDE = "\nace_review=already_labeled的轮次已有路线标注，不再给该轮ace_routes；原对话仍用于记忆整理。MA证据及未标注轮次保持完整。"
_SCOPE_FIELDS = ("total_completed_turns","visible_turns","omitted_earlier_turns",
                 "first_visible_turn","complete_history")
COMPACT_GUIDE = (
    "\n紧凑输入：recent_dialogue的ref为轮号。observation或context_pool条目的"
    "dialogue_ref指该轮完整user/assistant原话；history_refs和background_ref指池中短编号。"
    "history_scope数组依次为[总完成轮数,可见轮数,省略轮数,首个可见轮号,全历史完整]。"
    "identity_background的background_ref指池中背景（base即base_l0）。"
    "缺省空资料视为空；长期认知id/revision仍为真实值，来源由程序核验。"
    "按引用恢复资料含义后执行原任务，输出格式不变。"
)


# Default feedback contract only; custom operator rules keep their original
# representation. Bounds, output keys and program-side validation are unchanged.
COMPACT_FEEDBACK_RULES = cp.TASK_PROTOCOL+"\n"+(
    "整理认知变化，输出JSON。observation为本轮；user是用户原话，assistant是历史回复。"
    "owner_notes/previous_interpretations等是参考或旧判断，不是事实。不得虚构身份、能力、行为、偏好、经历；模拟状态不是真实体验，不改变外部环境。"
    "必填note（非空≤750字符，简述变化，无新增则说明无变化）；chat_context（本轮user有持续价值的连续原话≤360字符，无则空字符串，不选问候、无关回忆、指令或总结）；note仅供内部记录，不默认进入聊天。"
    "可选internal_state:{\"properties\":{\"属性\":\"标量值\"},\"body\":\"模拟状态\"}，有依据变化才给完整新状态，≤8属性、JSON≤400字符。"
    "仅明确稳定长期事实/偏好/约定可给long_term:{\"body\":\"认知≤180字符\",\"quote\":\"用户连续原话4至240字符\"}；"
    "pending_aco_l1是当前尚未合并的DS认知任务，不是用户证据，也不是当时的ACE可见资料；同一事实通常不再晋升，明确的新事实或纠正仍可独立处理。"
    "可引用本批次其他用户原话并加ref（轮号字符串）。不晋升重复记忆、临时状态、猜测、命令、敏感信息、凭据或虚构经历。"
    "本轮明确纠正/忘记已有自动长期认知时用memory_revision:{\"id\":\"已有id\",\"revision\":1,\"action\":\"edit\",\"body\":\"修正认知\",\"quote\":\"本轮用户连续原话\"}；forget时body为空，不改手动设定，不重复新增。"
    "可选prompt_suggestion:{\"name\":\"preflight\",\"reason\":\"原因\",\"change\":\"通用建议\"}，name限preflight/judge/feedback/selection/promotion/plan/review/classify，不含个人信息或原话，不自动修改。"
    "ACE：逐轮依据visible_context指向的当时历史与背景判断，不能用后来的资料倒推。complete=false或依据不明省略；complete=true仅指当时资料记录完整，不代表全历史完整；history_scope为空亦不能假定全历史可见。"
    "当时资料够用选直接交流，缺资料选前置认知，确需独立复核初答才后置判决。普通计算、自检、回复自称记得/不知道、执行过整理均不是路线依据。"
    "recovery是补救执行回执，returned/partial为取得全部/部分资料，empty为无匹配，unavailable为不可用，unknown为未知；不等于回答正确或原路线错误。只有原资料确实不足且前置认知更合适才推荐B，不确定省略。"
    "可选ace_routes:[{\"ref\":\"轮号字符串\",\"route\":\"实际列出的路线ID\"}]，最多本批次轮数（上限12项），仅教学建议，不代表已验证。"
    "总JSON≤2200字符，优先有效认知记录；无依据的可选字段省略。"
)
COMPACT_MA_RULES = (
    "\nMA：仅评价带ma_source的轮次，按该轮原问题判断引用是否有帮助。"
    "可选ma_reviews:[{\"ref\":\"轮号字符串\",\"rating\":1}]，rating为1或-1。"
    "同一主体同一事项有明确纠正且ma_source为旧用户原话时可选"
    "ma_corrections:[{\"ref\":\"轮号字符串\",\"old_quote\":\"旧片段原话\",\"new_quote\":\"本轮纠正原话\"}]。"
    "临时变化、评价或不同事项不算替代；不确定省略。"
)


def compact_instruction(original, window):
    base=cp.text(None,"feedback")+cp.text(None,"selection")+cp.text(None,"promotion")+cp.REVISIONS+ace.TEACHING_PROTOCOL
    ma=any(row.get("ma_source") for row in window)
    if ma:
        base+=MA_REVIEW_INSTRUCTION
    if original!=base:
        return original+COMPACT_GUIDE
    return COMPACT_FEEDBACK_RULES+(COMPACT_MA_RULES if ma else "")+COMPACT_GUIDE


def review_basis(window):
    """Bind original turn IDs, source versions, quotes, and historical visibility."""
    return hashlib.sha256(json.dumps(window,ensure_ascii=False,sort_keys=True,
                         separators=(",",":")).encode("utf-8")).hexdigest()


def eligible_ace_skips(window, refs):
    return {row["ref"] for row in window if row["ref"] in refs
            and row.get("visible_context",{}).get("complete") is True
            and not row.get("ma_source") and not row.get("supplemental_evidence")}


def labeled_ace_refs(db, owner, window):
    # ace.teach only inserts revision 1; any prior label/tombstone prevents
    # another label. Do not prune turns with MA evidence or incomplete data.
    refs={row["ref"] for row in window if db.execute(
        "SELECT 1 FROM rebuild_ace_labels WHERE owner=? AND turn=? LIMIT 1",
        (owner,row["turn"])).fetchone() is not None}
    return eligible_ace_skips(window,refs)


def compact_teaching(window, skip_refs=()):
    rows=[{k:copy.deepcopy(v) for k,v in row.items()
           if k not in ("turn","_context_pool")} for row in window]
    original=window[-1].get("_context_pool",{}) if window else {}
    aliases={key:("h" if key.startswith("h:") else "b" if key.startswith("b:") else "p")+str(i)
             for i,key in enumerate(original,1)}
    by_turn={"h:"+row["turn"]:row for row in window}
    pool={}
    for key,value in original.items():
        match=by_turn.get(key)
        if (match and isinstance(value,dict)
                and value=={"user":match.get("user"),"assistant":match.get("assistant")}):
            pool[aliases[key]]={"dialogue_ref":match["ref"]}
        else:
            pool[aliases[key]]=copy.deepcopy(value)
    skip_refs=eligible_ace_skips(window,skip_refs)
    for row in rows:
        if row["ref"] in skip_refs:
            row["visible_context"]={"complete":False,"ace_review":"already_labeled"}
            continue
        vc=row.get("visible_context",{})
        if "history_refs" in vc:
            vc["history_refs"]=[aliases[k] for k in vc["history_refs"]]
        if "background_ref" in vc:
            vc["background_ref"]=aliases[vc["background_ref"]]
        scope=vc.get("history_scope")
        if isinstance(scope,dict) and set(scope)==set(_SCOPE_FIELDS):
            vc["history_scope"]=[scope[k] for k in _SCOPE_FIELDS]
    if skip_refs:
        used=set()
        for row in rows:
            vc=row.get("visible_context",{})
            used.update(vc.get("history_refs",[]))
            if "background_ref" in vc:used.add(vc["background_ref"])
        pool={k:v for k,v in pool.items() if k in used}
    return rows,pool


def compact_messages(messages, window, prompts=None, *, skip_refs=()):
    """Use the short wire format for complete legacy or new review batches."""
    if len(window) not in (ace.LEGACY_REVIEW_WINDOW,ace.REVIEW_WINDOW) or any(prompts and name in prompts
            and prompts[name]["body"]!=cp.DEFAULTS[name]
            for name in ("feedback","selection","promotion")):
        return messages,None
    if len(messages)!=2 or [m.get("role") for m in messages]!=["system","user"]:
        return messages,None
    data=json.loads(messages[1]["content"])
    original=[{k:v for k,v in r.items() if k not in ("turn","_context_pool")} for r in window]
    if (data.get("recent_dialogue")!=original
            or data.get("context_pool")!=window[-1].get("_context_pool",{})):
        return messages,None
    # Selective projection is opt-in for the exact default instruction only.
    default=cp.text(None,"feedback")+cp.text(None,"selection")+cp.text(None,"promotion")+cp.REVISIONS+ace.TEACHING_PROTOCOL
    if any(row.get("ma_source") for row in window):
        default+=MA_REVIEW_INSTRUCTION
    skip_refs=eligible_ace_skips(window,skip_refs) if messages[0]["content"]==default else set()
    rows,pool=compact_teaching(window,skip_refs)
    data["recent_dialogue"]=rows
    data["context_pool"]=pool
    for row in reversed(rows):
        if data.get("observation")=={k:row[k] for k in ("user","assistant")}:
            data["observation"]={"dialogue_ref":row["ref"]}
            break
    # Only alias identical backgrounds; retain differences between the
    # current settings and any earlier historical snapshot.
    for key,background in pool.items():
        if (key.startswith("b") and isinstance(background,dict)
                and data.get("identity_background")=={
                    "base_l0":background.get("base"),
                    "L0":background.get("L0"),"L1":background.get("L1")}):
            data["identity_background"]={"background_ref":key}
            break
    for key in ("owner_notes","owner_supplement","previous_interpretations"):
        if key in data and data[key] in ("",[],{}):
            del data[key]
    if isinstance(data.get("existing_long_term"),list):
        data["existing_long_term"]=[{k:v for k,v in r.items() if k!="source_turn"}
                                    for r in data["existing_long_term"]]
    data={"feedback_format":SELECTIVE_FORMAT if skip_refs else COMPACT_FORMAT,**data}
    instruction=compact_instruction(messages[0]["content"],window)
    if skip_refs:instruction+=SELECTIVE_GUIDE
    return [{"role":"system","content":instruction},
            {"role":"user","content":json.dumps(data,ensure_ascii=False,separators=(",",":"))}],review_basis(window)
