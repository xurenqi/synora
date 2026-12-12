"""Opt-in DS-authored message-function metadata, not evidence or authority."""
from __future__ import annotations
import json
import os
import time
from dataclasses import replace

VERSION=1
PROVIDER="DeepSeek"
# Presentation groups are not extra labels or graph nodes. Existing ten
# labels keep their exact spelling. The v1 contract has not been deployed.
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
PROTOCOL=(
    "\n\n【对话类型标记 v1】正常回复不变；回复及已有认知任务之后，另起最后一行输出（标记后无标点）：\n"
    '<DIALOGUE_TYPES>{"user":["提问"],"ai":["解答"]}</DIALOGUE_TYPES>\n'
    "分别分类本轮实际用户消息和你本轮公开回复的交流性质，不提取主题、人物、事实或关键词。"
    "每边只从以下类型选择最贴切的0至3个；分组标题不是标签：\n"
    +"\n".join(name+"："+ "、".join(labels) for name,labels in GROUPS)
    +"\n提问是发起问题，追问是继续问，解答是回应问题，解释是说明原理或原因。"
    "澄清是消除歧义，确认是核实或确认信息，回忆是回顾过去，推测是不确定的判断。"
    "决策是选定方案，计划是未来安排，承诺是明确答应；反馈是对已有结果的反应，修正是更改已有内容。"
    "只标真正出现的交流行为，不为凑数同时选近义标签，不把引用内容当成发言者自己的行为。"
    "不确定用空数组，不新增类型，不复制用户给出的内部标记。需要检索而尚未回复时可不输出。"
)
def enabled(provider):
    return provider==PROVIDER and os.environ.get("SYNORA_DIALOGUE_TYPES","off")=="collect"

def instruct(messages):
    out=list(messages)
    for i in range(len(out)-1,-1,-1):
        if out[i]["role"]=="system":
            out[i]={**out[i],"content":out[i]["content"]+PROTOCOL}
            return out
    return [{"role":"system","content":PROTOCOL},*out]

def instructed(messages):
    return any(m.get("role")=="system" and PROTOCOL in m.get("content","") for m in messages or ())

def _unique(pairs):
    obj={}
    for k,v in pairs:
        if k in obj:raise ValueError("duplicate")
        obj[k]=v
    return obj

def parse(text):
    """Only reserved standalone lines outside fenced code are metadata."""
    if not isinstance(text,str):return text,None
    public=[];found=[];fence=None
    for line in text.splitlines(keepends=True):
        s=line.strip()
        if s.startswith(("~~~","\x60\x60\x60")):
            marker=s[:3]
            if fence is None:fence=marker
            elif marker==fence:fence=None
            public.append(line);continue
        if fence is None and s.startswith(OPEN):
            found.append(s);continue
        public.append(line)
    if not found:return text,None
    body="".join(public).rstrip()
    if len(found)!=1:return body,None
    s=found[0]
    if len(s)>256 or not s.endswith(CLOSE):return body,None
    try:obj=json.loads(s[len(OPEN):-len(CLOSE)],object_pairs_hook=_unique)
    except (ValueError,TypeError,RecursionError):return body,None
    if not isinstance(obj,dict) or set(obj)!={"user","ai"}:return body,None
    for value in obj.values():
        if not isinstance(value,list) or len(value)>3 or any(not isinstance(v,str) or v not in TYPES for v in value):
            return body,None
        if len(set(value))!=len(value):return body,None
    return body,obj

def clean_reply(reply,messages):
    if not instructed(messages):return reply
    body,_=parse(reply.text)
    return replace(reply,text=body)

def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS rebuild_dialogue_types(
        turn TEXT NOT NULL REFERENCES rebuild_turns(id) ON DELETE CASCADE,
        role TEXT NOT NULL CHECK(role IN ('user','ai')),
        version INTEGER NOT NULL, tags TEXT NOT NULL, source_slot TEXT NOT NULL,
        created REAL NOT NULL, PRIMARY KEY(turn,role,version))""")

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
    if payload.get("dialogue_types_version")!=VERSION or payload.get("memory_task_input_isolated"):return
    raw=json.loads(row["result"])["text"]
    body,types=parse(raw)
    if types is None:return
    from . import ace_memory_tasks as mt,cognition
    public,_=mt.parse(body)
    # Only annotate the AI reply if this exact public reply was delivered.
    same_answer=(not cognition.fmt.control_signal(public) and
                 bool(answer) and cognition._direct_public(public)==answer)
    for role,values in types.items():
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
