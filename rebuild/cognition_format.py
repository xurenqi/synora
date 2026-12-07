"""Compatibility layer for model-authored dialogue envelopes.

The grammar is a convenience, not a semantic or security authority. It never
recovers missing permissions. Ambiguous material is not published as-is.
"""
from __future__ import annotations
from dataclasses import dataclass
import re
import unicodedata


# One bounded, deterministic edit-distance scorer for explicit command channels.
KEYWORD_THRESHOLD=0.65

def keyword_form(value):
    return "".join(c for c in unicodedata.normalize("NFKC",value).casefold() if not c.isspace())

def keyword_similarity(value,target):
    if not isinstance(value,str) or not isinstance(target,str) or len(value)>64 or len(target)>64:
        return 0.0
    a,b=keyword_form(value),keyword_form(target)
    if not a or not b: return 0.0
    row=list(range(len(b)+1))
    for i,ca in enumerate(a,1):
        nxt=[i]
        for j,cb in enumerate(b,1):
            nxt.append(min(nxt[-1]+1,row[j]+1,row[j-1]+(ca!=cb)))
        row=nxt
    return 1-row[-1]/max(len(a),len(b))

_CONTROL_TOKEN=re.compile(r"(?<![a-z0-9_])(?:<\s*)?[a-z]{4,12}(?:\s*/)?(?:\s*>)?(?![a-z0-9_])",re.I|re.ASCII)

def control_signal(text):
    """Inspect only model-authored control candidates, not user prompts.
    Bare words must occupy a line; partial tag syntax can appear beside prose.
    Never infer a tool name, arguments, or authorization from the signal.
    """
    if not isinstance(text,str) or not text.strip() or len(text)>16000:return None
    s=unicodedata.normalize("NFKC",text)
    found=set()
    fenced=False
    for line in s.splitlines():
        if line.lstrip().startswith(("\x60\x60\x60","~~~")):
            fenced=not fenced
            continue
        if fenced:continue
        # Quoted inline code is ordinary discussion, not a control channel.
        visible=re.sub(r"\x60[^\x60]*\x60","",line)
        for m in _CONTROL_TOKEN.finditer(visible):
            candidate=m.group()
            if not any(c in candidate for c in "</>") and visible.strip()!=candidate.strip():continue
            scores={k:keyword_similarity(candidate,t) for k,t in (("recall","<RECALL/>"),("unknown","<UNKNOWN/>"))}
            best=max(scores,key=scores.get)
            if scores[best]>=KEYWORD_THRESHOLD and list(scores.values()).count(scores[best])==1:
                found.add(best)
    # Ambiguous/conflicting control requests terminate rather than launch work.
    return "unknown" if "unknown" in found else "recall" if "recall" in found else None


ALIASES={
    "thought":("想法","我的想法","内部想法","内心想法","内部认知","思考","认知摘要","thought","thoughts","thinking","analysis"),
    "need":("认知需求","我的认知需求","愿望","我的愿望","信息需求","查询需求","need","wish","desire","request","information_need"),
    "reply":("表达","我的表达","对外表达","最终表达","最终回复","最终回答","回复","回答","reply","response","answer","final","public_reply"),
}
KEYS={alias.casefold():kind for kind,aliases in ALIASES.items() for alias in aliases}
NAMES="|".join(re.escape(k) for k in sorted(KEYS,key=len,reverse=True))
TAG=re.compile(r"<\s*(?P<end>/?)\s*(?P<key>"+NAMES+r")\s*>",re.I)
HEADING=re.compile(r"^\s*(?:#{1,6}\s*)?(?:[-*]\s+)?(?:\*\*|__)?(?:[\[【(（]\s*)?(?P<key>"+NAMES+r")(?:\s*[\]】)）])?(?:\*\*|__)?\s*(?::|：|\s*$)\s*(?P<body>.*)$",re.I)
BRACKET=re.compile(r"^\s*(?:[-*]\s+)?(?:\*\*)?[\[【(（]\s*(?P<key>"+NAMES+r")\s*[\]】)）](?:\*\*)?\s*(?:[:：]\s*)?(?P<body>.*)$",re.I)
HINT=re.compile(r"^\s*(?:我(?:觉得|认为)?(?:，|,)?\s*(?:现在|先|还|得|应该|可能|需要|想要|想|打算|准备|必须|希望)*\s*(?:查(?:询|找|一下|看|阅)|检索|搜索|搜一下|核实|确认一下|回忆一下|了解一下|获取|知道)|我(?:还)?(?:需要|想要|想了解)\s*[^\n。！？]{0,70}(?:天气|预报|数据|资料|记录|信息|结果|价格|日期|来源|证据)|(?:I (?:need|want|would like|should) to (?:check|search|look up|find|verify|retrieve|know)))",re.I)
BROKEN=re.compile(r"<\s*/?\s*(?:"+NAMES+r")(?=\s|>|$)|(?:^|\n)\s*(?:#{1,6}\s*)?(?:\*\*)?(?:认知需求|内部想法|认知摘要|对外表达|最终回复)\s*(?=[:：]|$)",re.I)
FENCE=re.compile(r"^\s*\x60{3}(?:json|xml|text|markdown|md)?\s*\n?|\n?\s*\x60{3}\s*$",re.I)

@dataclass(frozen=True)
class Parts:
    mode: str  # plain, structured, ambiguous
    thought: str=""
    need: str=""
    reply: str=""

def _key(value):
    return KEYS.get(unicodedata.normalize("NFKC",value).strip().casefold())

def _join(values):
    return "\n".join(v.strip() for v in values if v.strip())

def section(line):
    bracket=BRACKET.match(line)
    if bracket:
        return bracket
    m=HEADING.match(line)
    # A bare word such as "reply" is a perfectly valid ordinary message.
    if m and (re.match(r"^\s*#{1,6}\s",line) or ":" in line or "：" in line):
        return m
    return None

def explicit_signal(text):
    """Structural signal independent of natural-language lookup hints."""
    s=text.translate(str.maketrans("＜＞／","<>/"))
    return bool(TAG.search(s) or BROKEN.search(s) or any(section(line) for line in s.splitlines()) or (FENCE.sub("",s).lstrip().startswith("{") and re.search(r'["“](?:'+NAMES+r')["”]\s*[:：]',s,re.I)))

def inspect(text, parse_json):
    if not isinstance(text,str) or not text.strip():
        return Parts("ambiguous")
    if len(text)>16000:
        return Parts("ambiguous")
    original=text.strip()
    s=FENCE.sub("",original).strip()
    # Translate delimiters only: do not normalize the user's words.
    s=s.translate(str.maketrans("＜＞／","<>/"))
    obj=parse_json(s) if s.startswith("{") else {}
    if obj:
        fields={k:[] for k in ("thought","need","reply")}
        unknown=False
        for key,value in obj.items():
            kind=_key(key)
            if not kind or not (isinstance(value,str) or value is None):
                unknown=True
                continue
            if value:
                fields[kind].append(value)
        if any(fields.values()):
            return Parts("ambiguous" if unknown or any(len(v)>1 for v in fields.values()) else "structured",
                         *(_join(fields[k]) for k in ("thought","need","reply")))
    tags=list(TAG.finditer(s))
    if tags:
        fields={k:[] for k in ("thought","need","reply")}
        cursor=0
        clean=True
        i=0
        while i<len(tags):
            a=tags[i]
            if s[cursor:a.start()].strip() or a["end"] or i+1==len(tags):
                clean=False
                break
            b=tags[i+1]
            if not b["end"] or _key(a["key"])!=_key(b["key"]):
                clean=False
                break
            fields[_key(a["key"])].append(s[a.end():b.start()])
            cursor=b.end()
            i+=2
        if clean and not s[cursor:].strip():
            return Parts("structured" if all(len(v)<=1 for v in fields.values()) else "ambiguous",
                         *(_join(fields[k]) for k in ("thought","need","reply")))
        return Parts("ambiguous")
    fields={k:[] for k in ("thought","need","reply")}
    current=None
    outside=False
    saw=False
    for line in s.splitlines():
        m=section(line)
        if m:
            current=_key(m["key"])
            saw=True
            fields[current].append(re.sub(r"^(?:\*\*|__)\s*","",m["body"]))
        elif current:
            fields[current].append(line)
        elif line.strip():
            outside=True
    if saw:
        return Parts("ambiguous" if outside else "structured",
                     *(_join(fields[k]) for k in ("thought","need","reply")))
    if BROKEN.search(s) or HINT.search(s):
        return Parts("ambiguous")
    # A JSON example or code snippet is not automatically an envelope.
    if s.startswith("{") and re.search(r'["“](?:'+NAMES+r')["”]\s*[:：]',s,re.I):
        return Parts("ambiguous")
    return Parts("plain",reply=original)
