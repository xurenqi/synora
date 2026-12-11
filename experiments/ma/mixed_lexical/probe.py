"""Independent mixed-language candidate probe; not imported by serving code.

Providers propose overlapping spans without precedence. No private data, model
API, or production configuration. Run python probe.py in an isolated environment.
"""
from dataclasses import dataclass, asdict
from datetime import datetime
from decimal import Decimal, InvalidOperation
import ipaddress
import json
import re

@dataclass(frozen=True)
class Candidate:
    start: int
    end: int
    raw: str
    kind: str
    value: str
    provider: str

RUN = re.compile(r"[\u3400-\u9fff]+|[A-Za-z0-9]+")
DOTTED = re.compile(r"(?<![\w.])(?:v)?[0-9]+(?:\.[0-9]+)+(?:[-+][A-Za-z0-9.]+)?(?![\w.])", re.I)
TECH = re.compile(r"(?<![A-Za-z0-9_])[A-Za-z][A-Za-z0-9_]*(?:\+{1,2}|#)(?![A-Za-z0-9_+#])")
# Candidate boundaries only: validation is delegated to maintained libraries.
DATE_SPAN = re.compile(r"(?<!\d)\d{4}[-/]\d{1,2}[-/]\d{1,2}(?!\d)|(?<!\d)\d{1,2}:\d{2}(?!\d)")

def propose(text, reference, history=()):
    if not isinstance(reference, datetime):
        raise TypeError("historical message time required")
    if len(text) > 2048:
        raise ValueError("input limit: caller must segment long text")
    out, errors = [], {}
    def emit(a, b, kind, value, provider):
        if 0 <= a < b <= len(text):
            out.append(Candidate(a,b,text[a:b],kind,str(value),provider))
    def run(name, fn):
        try:
            fn()
        except Exception as e:
            errors[name] = type(e).__name__ + ": " + str(e)[:200]
    for m in RUN.finditer(text):
        emit(*m.span(), "baseline", m.group().casefold(), "existing-run-boundaries")
    def english():
        from syntok.tokenizer import Tokenizer
        for t in Tokenizer().tokenize(text):
            a,b=t.offset,t.offset+len(t.value)
            if text[a:b] == t.value and re.search(r"[A-Za-z]", t.value):
                emit(a,b,"english",t.value.casefold(),"syntok")
    run("syntok",english)
    def comparison():
        from nltk.tokenize import TreebankWordTokenizer
        for a,b in TreebankWordTokenizer().span_tokenize(text):
            if re.search(r"[A-Za-z]",text[a:b]):
                emit(a,b,"english",text[a:b].casefold(),"nltk")
    run("nltk-comparison",comparison)
    def microsoft():
        from recognizers_date_time import recognize_datetime
        for culture in ("zh-cn","en-us"):
            for x in recognize_datetime(text,culture,reference=reference):
                a,b=x.start,x.end+1
                if 0<=a<b<=len(text) and text[a:b].casefold()==x.text.casefold():
                    emit(a,b,x.type_name,json.dumps(x.resolution,ensure_ascii=False,sort_keys=True),"recognizers:"+culture)
    run("recognizers",microsoft)
    def dates():
        from dateutil.parser import parse
        for m in DATE_SPAN.finditer(text):
            try:
                value=parse(m.group(),default=reference.replace(hour=0,minute=0,second=0,microsecond=0),yearfirst=True)
            except (ValueError,OverflowError):
                continue
            is_time=":" in m.group()
            emit(*m.span(),"time" if is_time else "date",value.time().isoformat() if is_time else value.date().isoformat(),"dateutil")
    run("dateutil-comparison",dates)
    def versions():
        from packaging.version import Version, InvalidVersion
        for m in DOTTED.finditer(text):
            try:
                emit(*m.span(),"version",Version(m.group()),"packaging")
            except InvalidVersion:
                pass
    run("packaging",versions)
    for m in DOTTED.finditer(text):
        try:
            emit(*m.span(),"ip",ipaddress.ip_address(m.group()),"stdlib")
        except ValueError:
            pass
        try:
            emit(*m.span(),"number",Decimal(m.group()),"stdlib")
        except InvalidOperation:
            pass
    for m in TECH.finditer(text):
        emit(*m.span(),"symbol-identifier",m.group().casefold(),"identifier-boundary")
    def phrases():
        # Existing Gensim phrase learner, trained on bounded prior documents
        # only; whitespace normalization is used for matching, not raw edits.
        from gensim.models.phrases import Phrases
        pattern=re.compile(r"[A-Za-z][A-Za-z0-9]*")
        def tokens(s):
            return [m.group().casefold() for m in pattern.finditer(s)]
        docs=[tokens(s[:2048]) for s in list(history)[-64:]]
        if not docs:return
        # Experiment-only knobs, not production weights.
        model=Phrases(docs,min_count=2,threshold=0.15,scoring="npmi").freeze()
        matches=list(pattern.finditer(text))
        for a,b in zip(matches,matches[1:]):
            gap=text[a.end():b.start()]
            if not gap or not gap.isspace() or "\n" in gap:continue
            pair=[a.group().casefold(),b.group().casefold()]
            if len(model[pair])==1:
                emit(a.start(),b.end(),"phrase"," ".join(pair),"gensim")
    run("gensim",phrases)
    return sorted(set(out),key=lambda c:(c.start,c.end,c.kind,c.provider,c.value)),errors

if __name__=="__main__":
    ref=datetime(2026,12,12,12,0)
    history=["I play Final Fantasy XIV","Final Fantasy XIV is fun","We discuss Final Fantasy XIV","New Final Fantasy XIV raid"]*3
    examples=["2026-12-11 15:30","2026年12月11日","昨天","Python 3.12.14","3.12","电压3.12V","C++ C# .NET Node.js","192.168.1.1","Final   Fantasy XIV","2026-02-30"," ".join(["english"]*50)+" important identifier"]
    for s in examples:
        candidates,errors=propose(s,ref,history)
        assert all(c.raw==s[c.start:c.end] for c in candidates)
        print(json.dumps({"text":s,"candidates":[asdict(c) for c in candidates],"provider_errors":errors},ensure_ascii=False))
