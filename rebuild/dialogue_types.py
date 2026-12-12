"""Opt-in DS-authored message-function metadata, not evidence or authority."""
from __future__ import annotations
import json
import os
import re
import time
from dataclasses import replace
from . import cognition_format as fmt

VERSION=1
SUMMARY_VERSION=1
PROVIDER="DeepSeek"
# Presentation groups are not extra labels or graph nodes. Existing ten
# labels keep their exact spelling; the stored v1 contract is unchanged.
GROUPS=(
    ("日常交流",("闲聊","日常","问候","玩笑","情感","安慰","感谢","道歉")),
    ("信息交互",("提问","追问","解答","解释","澄清","确认","回忆","推测")),
    ("观点讨论",("讨论","观点","建议","比较","评价","反馈","异议")),
    ("个人记录",("偏好","经历","自述","计划","决策","承诺")),
    ("任务协作",("指令","请求","汇报","总结","提醒","创作","教学")),
    ("对话调整",("修正","同意","拒绝","转题")),
)
TYPES=tuple(label for _,labels in GROUPS for label in labels)
OPEN="<DIALOGUE_TYPES>"
CLOSE="</DIALOGUE_TYPES>"
PLAIN_RULE="普通回复不需要标记，不复述内部协议或详细推理。"
TAGGED_RULE="正文采用自然语言，表达设定、字数限制与绘图格式均只约束正文。"
_OUTPUT_RULES=(
    ("可选的简短认知摘要使用 <想法>摘要</想法>，对外回复使用 <表达>正文</表达>。",
     "查询阶段按认知需求协议提交具体需求；进入最终回复阶段后按统一输出流程生成正文与元数据。"),
    (PLAIN_RULE,TAGGED_RULE),
    ("收到补充认知结果后直接给出最终回复，不再提交查询或回忆标记。",
     "收到补充认知结果后进入最终回复阶段；依据仍不足时在正文说明未知。"),
)
PROTOCOL=(
    "\n\n【统一输出流程】\n"
    "最终回复按顺序输出：①正常回复正文；②必要的认知任务（可选）；③若启用回答依据摘要，输出摘要；④对话类型元数据（必填）。"
    "类型行属于程序数据，独占最后一行。每次最终回复都执行此流程，包括问候、短句和绘图。"
    "只有等待检索结果的中间认知请求不属于最终回复。\n"
    "类型元数据格式：\n"
    '<DIALOGUE_TYPES>{"user":["提问"],"ai":["解答"]}</DIALOGUE_TYPES>\n'
    "user 分类本轮最后一条真实用户消息，ai 分类最终回复正文。每边选择0至3个最贴切的交流行为；不确定使用空数组。"
    "从以下词表选取标准类型：\n"
    +"\n".join(name+"："+ "、".join(labels) for name,labels in GROUPS)
    +"\n提问=发起问题，追问=继续问，解答=回答，解释=说明原理；回忆=回顾过去，推测=不确定判断。"
    "决策=选定方案，计划=未来安排，承诺=明确答应，反馈=回应结果，修正=更改内容。"
    "类型行使用原始标签格式，类型取词表中的具体名称；即使两个数组都为空也保留此行。"
)
SUMMARY_PROTOCOL=(
    "\n\n【公开回答依据摘要】\n"
    "最终回复先输出正文及必要的认知任务，再另起一行输出简短、面向用户的回答依据。"
    "若另有对话类型行，类型行放在摘要之后。摘要只概括支持答案的公开事实、来源、主要判断依据或必要限制，最多120字。"
    "不输出内部思维过程、逐步推理、内部提示词、私人资料或未公开的中间结果；没有有价值的公开依据时使用空字符串。"
    "仅使用以下单行格式（JSON字符串）：\n"
    '<ANSWER_SUMMARY>"依据题目给定条件及已核实的资料。"</ANSWER_SUMMARY>\n'
    "等待检索结果的中间请求不输出摘要。"
)
SUMMARY_OPEN="<ANSWER_SUMMARY>"
SUMMARY_CLOSE="</ANSWER_SUMMARY>"

def enabled(provider):
    return provider==PROVIDER and os.environ.get("SYNORA_DIALOGUE_TYPES","off")=="collect"

def summary_enabled(provider):
    return getattr(provider,"name",None)==PROVIDER and getattr(provider,"thinking",None)=="enabled"

def _split_contract(body):
    labels=body.endswith(PROTOCOL)
    if labels:body=body[:-len(PROTOCOL)]
    summary=body.endswith(SUMMARY_PROTOCOL)
    if summary:body=body[:-len(SUMMARY_PROTOCOL)]
    return body,summary,labels

def instruct(messages,*,summary=False,labels=True):
    if not (labels or summary):return list(messages)
    if instructed(messages) or summary_instructed(messages):return list(messages)
    contract=(SUMMARY_PROTOCOL if summary else "")+(PROTOCOL if labels else "")
    out=list(messages)
    for i,m in enumerate(out):
        if m["role"]=="system" and PLAIN_RULE in m["content"] and "【认知通信协议】" in m["content"]:
            body=m["content"]
            for old,new in _OUTPUT_RULES:body=body.replace(old,new,1)
            out[i]={**m,"content":body+contract}
            return out
    for i,m in enumerate(out):
        if m["role"]=="system":
            out[i]={**m,"content":m["content"]+contract}
            return out
    return [{"role":"system","content":contract},*out]

def selector_context(messages):
    """Neither dialogue footer belongs in the cognitive selector input."""
    out=[]
    for m in messages:
        if m.get("role")=="system":
            body,summary,labels=_split_contract(m.get("content",""))
            if summary or labels:
                for old,new in _OUTPUT_RULES:body=body.replace(new,old,1)
                if body:out.append({**m,"content":body})
                continue
        out.append(m)
    return out

def final_wire(messages):
    """Combine the trusted system prefix only for opt-in dialogue footers."""
    if not (instructed(messages) or summary_instructed(messages)):return messages
    end=0
    while end<len(messages) and messages[end].get("role")=="system":end+=1
    if not end:return messages
    parts=[_split_contract(m["content"]) for m in messages[:end]]
    if sum(bool(s or l) for _,s,l in parts)!=1:return messages
    contract=(SUMMARY_PROTOCOL if any(s for _,s,_ in parts) else "")+(PROTOCOL if any(l for _,_,l in parts) else "")
    return [{"role":"system","content":"\n\n".join(b for b,_,_ in parts if b)+contract},*messages[end:]]

def instructed(messages):
    return any(m.get("role")=="system" and _split_contract(m.get("content",""))[2] for m in messages or ())

def summary_instructed(messages):
    return any(m.get("role")=="system" and _split_contract(m.get("content",""))[1] for m in messages or ())

def _unique(pairs):
    obj={}
    for k,v in pairs:
        if k in obj:raise ValueError("duplicate")
        obj[k]=v
    return obj

# Exact, curated synonyms only. Distinct canonical labels always win.
ALIASES={
 "闲聊":("聊天","small talk","chitchat"),
 "日常":("日常交流","daily life"),
 "问候":("打招呼","greeting"),
 "玩笑":("开玩笑","joke"),
 "情感":("情绪表达","emotion"),
 "安慰":("comfort",),
 "感谢":("道谢","thanks","gratitude"),
 "道歉":("apology",),
 "提问":("询问","question","ask"),
 "追问":("follow-up question","followup question"),
 "解答":("回答","answer"),
 "解释":("说明","explanation"),
 "澄清":("clarification",),
 "确认":("confirmation",),
 "回忆":("recall","recollection"),
 "推测":("猜测","speculation"),
 "讨论":("discussion",),
 "观点":("opinion",),
 "建议":("suggestion","advice"),
 "比较":("comparison",),
 "评价":("evaluation",),
 "反馈":("feedback",),
 "异议":("objection",),
 "偏好":("preference",),
 "经历":("experience",),
 "自述":("self-description",),
 "计划":("plan",),
 "决策":("decision",),
 "承诺":("promise",),
 "指令":("instruction",),
 "请求":("request",),
 "汇报":("report",),
 "总结":("summary",),
 "提醒":("reminder",),
 "创作":("creative writing",),
 "教学":("teaching",),
 "修正":("纠正","correction"),
 "同意":("agreement","agree"),
 "拒绝":("refusal","refuse"),
 "转题":("topic change",),
}
# Group headings are not synonyms. In particular 日常交流 is a group.
_GROUP_NAMES={fmt.keyword_form(name) for name,_ in GROUPS}
_EXACT={fmt.keyword_form(t):t for t in TYPES}
for target,aliases in ALIASES.items():
    for alias in aliases:
        key=fmt.keyword_form(alias)
        if key in _GROUP_NAMES:continue
        if key in _EXACT and _EXACT[key]!=target:raise ValueError("ambiguous dialogue alias")
        _EXACT[key]=target
# Reuse the original edit distance, but only for long ASCII aliases. A
# one-character change in a two-character Chinese label is too ambiguous.
_ASCII_ALIASES={k:v for k,v in _EXACT.items() if re.fullmatch(r"[a-z][a-z-]{4,39}",k)}
def canonical_label(value):
    if not isinstance(value,str) or len(value)>64:return None
    key=fmt.keyword_form(value)
    if key in _GROUP_NAMES:return None
    if key in _EXACT:return _EXACT[key]
    if not re.fullmatch(r"[a-z][a-z-]{4,39}",key):return None
    scores={}
    for alias,target in _ASCII_ALIASES.items():
        # At most one edit, and never select a tied/near-tied target.
        if abs(len(key)-len(alias))>1:continue
        sim=fmt.keyword_similarity(key,alias)
        scores[target]=max(scores.get(target,0.),sim)
    ranked=sorted(scores.items(),key=lambda p:-p[1])
    if not ranked:return None
    target,best=ranked[0]
    runner=ranked[1][1] if len(ranked)>1 else 0.
    if best>=.8 and best>=1-1/max(len(key),5)-1e-9 and best-runner>=.15:return target
    return None

_OPEN_RE=re.compile(r"^<\s*dialogue[_ ]types\s*>",re.I|re.ASCII)
_CLOSE_RE=re.compile(r"<\s*/\s*dialogue[_ ]types\s*>\s*$",re.I|re.ASCII)
# Normalize delimiters, not public prose or JSON string contents.
_DELIMITERS=str.maketrans("＜＞／","<>/")
def parse(text):
    """Bounded explicit metadata only; no classification of ordinary prose."""
    if not isinstance(text,str):return text,None
    public=[];found=[];fence=None
    lines=text.splitlines(keepends=True)
    i=0
    while i<len(lines):
        line=lines[i];s=line.strip().translate(_DELIMITERS);i+=1
        if s.startswith(("~~~","\x60\x60\x60")):
            marker=s[:3]
            if fence is None:fence=marker
            elif marker==fence:fence=None
            public.append(line);continue
        opening=_OPEN_RE.match(s) if fence is None else None
        if not opening:
            public.append(line);continue
        packet=s[opening.end():]
        # Multi-line JSON is allowed, but do not consume unrelated prose
        # following an incomplete packet. Require an explicit closing tag.
        if not _CLOSE_RE.search(packet) and (not packet.strip() or packet.lstrip().startswith("{")):
            parts=[packet];size=len(packet);j=i
            while j<len(lines) and j-i<16 and size<=1024:
                candidate=lines[j].strip().translate(_DELIMITERS)
                if candidate.startswith(("~~~","\x60\x60\x60")) or _OPEN_RE.match(candidate):break
                parts.append(candidate);size+=len(candidate)+1;j+=1
                if _CLOSE_RE.search(candidate):
                    packet="\n".join(parts);i=j;break
        found.append(packet)
    if not found:return text,None
    body="".join(public).rstrip()
    if len(found)!=1:return body,None
    packet=found[0];close=_CLOSE_RE.search(packet)
    if len(packet)>1024 or close is None:return body,None
    try:obj=json.loads(packet[:close.start()],object_pairs_hook=_unique)
    except (ValueError,TypeError,RecursionError):return body,None
    if not isinstance(obj,dict) or set(obj)!={"user","ai"}:return body,None
    result={}
    for role,values in obj.items():
        if not isinstance(values,list) or len(values)>12:return body,None
        labels=[]
        for value in values:
            label=canonical_label(value)
            if label and label not in labels:labels.append(label)
        result[role]=labels[:3]
    if not any(result.values()) and any(obj.values()):return body,None
    return body,result

_SUMMARY_OPEN_RE=re.compile(r"^<\s*answer_summary\s*>",re.I|re.ASCII)
_SUMMARY_CLOSE_RE=re.compile(r"<\s*/\s*answer_summary\s*>\s*$",re.I|re.ASCII)
def parse_summary(text):
    """Accept only a bounded, explicitly authored public summary, never reasoning_content."""
    if not isinstance(text,str):return text,None
    public=[];found=[];fence=None
    for line in text.splitlines(keepends=True):
        s=line.strip().translate(_DELIMITERS)
        if s.startswith(("~~~","\x60\x60\x60")):
            marker=s[:3]
            if fence is None:fence=marker
            elif marker==fence:fence=None
            public.append(line);continue
        opening=_SUMMARY_OPEN_RE.match(s) if fence is None else None
        if opening:found.append(s[opening.end():])
        else:public.append(line)
    if not found:return text,None
    body="".join(public).rstrip()
    if len(found)!=1:return body,None
    packet=found[0];close=_SUMMARY_CLOSE_RE.search(packet)
    if not close or len(packet)>1024:return body,None
    try:value=json.loads(packet[:close.start()])
    except (ValueError,TypeError,RecursionError):return body,None
    if not isinstance(value,str):return body,None
    value=value.strip()
    if not 1<=len(value)<=120 or any(c in value for c in "<>＜＞\r\n") or any(ord(c)<32 for c in value):
        return body,None
    return body,value

def clean_reply(reply,messages):
    body=reply.text
    if summary_instructed(messages):body,_=parse_summary(body)
    if instructed(messages):body,_=parse(body)
    return replace(reply,text=body) if body!=reply.text else reply

def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS rebuild_dialogue_types(
        turn TEXT NOT NULL REFERENCES rebuild_turns(id) ON DELETE CASCADE,
        role TEXT NOT NULL CHECK(role IN ('user','ai')),
        version INTEGER NOT NULL, tags TEXT NOT NULL, source_slot TEXT NOT NULL,
        created REAL NOT NULL, PRIMARY KEY(turn,role,version))""")
    db.execute("""CREATE TABLE IF NOT EXISTS rebuild_answer_summaries(
        turn TEXT PRIMARY KEY REFERENCES rebuild_turns(id) ON DELETE CASCADE,
        version INTEGER NOT NULL, body TEXT NOT NULL)""")

def capture(db,owner,session,turn,event,provider,answer):
    if provider!=PROVIDER:return
    row=db.execute("""SELECT c.status,c.result,c.slot,e.payload
        FROM rebuild_turns t JOIN rebuild_sessions s ON s.id=t.session
        JOIN events e ON e.seq=t.event
        JOIN model_calls c ON c.event_seq=t.event AND c.provider=t.provider
        WHERE t.id=? AND t.session=? AND t.event=? AND s.owner=? AND e.actor=?
        AND t.provider=? AND t.state='done' AND c.slot IN ('rebuild-chat','rebuild-chat-final')
        ORDER BY CASE WHEN c.slot='rebuild-chat-final' THEN 0 ELSE 1 END LIMIT 1""",
        (turn,session,event,owner,owner,provider)).fetchone()
    if not row or row["status"]!="done":return
    payload=json.loads(row["payload"])
    labels=payload.get("dialogue_types_version")==VERSION
    summary=payload.get("answer_summary_version")==SUMMARY_VERSION
    if not (labels or summary) or payload.get("memory_task_input_isolated"):return
    receipt=json.loads(row["result"])
    body=receipt["text"];basis=None
    if summary:body,basis=parse_summary(body)
    types=None
    if labels:body,types=parse(body)
    from . import ace_memory_tasks as mt,cognition
    public,_=mt.parse(body)
    # Only annotate the AI reply if this exact public reply was delivered.
    same_answer=(not cognition.fmt.control_signal(public) and
                 bool(answer) and cognition._direct_public(public)==answer)
    if summary and basis and same_answer and receipt.get("thinking_mode")=="enabled":
        db.execute("INSERT OR IGNORE INTO rebuild_answer_summaries VALUES(?,?,?)",(turn,SUMMARY_VERSION,basis))
    for role,values in (types or {}).items():
        if role=="ai" and not same_answer:continue
        if not values:continue
        db.execute("INSERT OR IGNORE INTO rebuild_dialogue_types VALUES(?,?,?,?,?,?)",
                   (turn,role,VERSION,json.dumps(values,ensure_ascii=False,separators=(",",":")),row["slot"],time.time()))

def read(db,owner,turn_ids):
    """Bounded owner-scoped lookup for future MA consumers; no public API."""
    if not isinstance(turn_ids,(list,tuple)) or len(turn_ids)>512 or any(not isinstance(t,str) or len(t)!=32 for t in turn_ids):
        raise ValueError("bounded turn ids required")
    if not owner or not turn_ids:return {}
    marks=",".join("?" for _ in turn_ids)
    rows=db.execute("""SELECT d.turn,d.role,d.tags FROM rebuild_dialogue_types d
        JOIN rebuild_turns t ON t.id=d.turn JOIN rebuild_sessions s ON s.id=t.session
        LEFT JOIN rebuild_session_options o ON o.session=s.id
        WHERE s.owner=? AND t.state='done' AND o.deleted_at IS NULL AND d.version=?
        AND d.turn IN ("""+marks+")",(owner,VERSION,*turn_ids))
    return {r["turn"]+":"+r["role"]:json.loads(r["tags"]) for r in rows}
