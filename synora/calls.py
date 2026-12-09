"""Durable idempotency for explicitly requested model calls."""
from __future__ import annotations

import hashlib
import json
import time
import uuid
from .store import Conflict, encode


def normalize_usage(raw):
    """Report observed values only; missing or contradictory data stays unknown."""
    raw = raw if isinstance(raw, dict) else {}
    def count(value):
        return value if type(value) is int and value >= 0 else None
    prompt = count(raw.get("prompt_tokens"))
    completion = count(raw.get("completion_tokens"))
    total = count(raw.get("total_tokens"))
    hit = count(raw.get("prompt_cache_hit_tokens"))
    miss = count(raw.get("prompt_cache_miss_tokens"))
    details = raw.get("prompt_tokens_details")
    detail_hit = count(details.get("cached_tokens")) if isinstance(details, dict) else None
    if hit is None:
        hit = detail_hit
    elif detail_hit is not None and detail_hit != hit:
        hit, miss = None, None
    if prompt is not None and hit is not None:
        if hit > prompt or (miss is not None and hit + miss != prompt):
            hit, miss = None, None
        elif miss is None:
            miss = prompt - hit
    if prompt is not None and miss is not None and miss > prompt:
        hit, miss = None, None
    ratio = hit / prompt if prompt and hit is not None else None
    return {"input_tokens":prompt,"output_tokens":completion,"total_tokens":total,
            "cache_hit_tokens":hit,"cache_miss_tokens":miss,"cache_hit_ratio":ratio}


def reasoning_usage(raw):
    """Only provider-reported counts; never infer from reply length."""
    if not isinstance(raw,dict):return None
    detail=raw.get("completion_tokens_details")
    n=detail.get("reasoning_tokens") if isinstance(detail,dict) else None
    total=raw.get("completion_tokens")
    if type(n) is not int or n<0 or (type(total) is int and n>total):return None
    return n


def call_fingerprint(provider,messages):
    """Exact existing call identity; native adapters may pass a full fixed payload."""
    payload = {"model":provider.model,"endpoint":getattr(provider,"endpoint",None),
               "messages":messages}
    if getattr(provider,"max_tokens",None) is not None:
        payload["max_tokens"]=provider.max_tokens
    if hasattr(provider,"structured"):
        payload["structured"]=provider.structured
    if hasattr(provider,"envelope_contract"):
        payload["envelope_contract"]=provider.envelope_contract
    return hashlib.sha256(json.dumps(payload,ensure_ascii=False,sort_keys=True,
                          allow_nan=False,separators=(",",":")).encode()).hexdigest()


class CallLedger:
    """The local key identifies one provider request, not provider-side exactly once."""
    def __init__(self, store):
        self.store = store
        with store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS model_calls(
                event_seq INTEGER NOT NULL REFERENCES events(seq),
                provider TEXT NOT NULL, slot TEXT NOT NULL, fingerprint TEXT NOT NULL,
                model TEXT NOT NULL, status TEXT NOT NULL CHECK(status IN ('pending','done','uncertain')),
                ticket TEXT, created REAL NOT NULL, result TEXT,
                PRIMARY KEY(event_seq,provider,slot)
            )""")
            db.execute("""CREATE TABLE IF NOT EXISTS model_call_timing(
                event_seq INTEGER NOT NULL, provider TEXT NOT NULL, slot TEXT NOT NULL,
                finished REAL NOT NULL, elapsed REAL NOT NULL,
                PRIMARY KEY(event_seq,provider,slot),
                FOREIGN KEY(event_seq,provider,slot) REFERENCES model_calls(event_seq,provider,slot))""")

    def begin(self, event_seq, provider, slot, messages):
        if not isinstance(slot, str) or not slot.strip() or len(slot)>128:
            raise ValueError("invalid call slot")
        digest=call_fingerprint(provider,messages)
        key=(event_seq,provider.name,slot)
        with self.store.transaction() as db:
            old=db.execute("SELECT * FROM model_calls WHERE event_seq=? AND provider=? AND slot=?",key).fetchone()
            if old:
                if old["fingerprint"]!=digest:
                    raise Conflict("call key reused with different request")
                if old["status"]=="done":
                    return None,json.loads(old["result"])
                raise Conflict("call pending or uncertain; no automatic resend")
            ticket=uuid.uuid4().hex
            db.execute("INSERT INTO model_calls VALUES(?,?,?,?,?,'pending',?,?,NULL)",
                       (*key,digest,provider.model,ticket,time.time()))
            return ticket,None

    def finish(self,event_seq,provider,slot,ticket,*,reply=None,elapsed=0):
        key=(event_seq,provider.name,slot)
        with self.store.transaction() as db:
            row=db.execute("SELECT status,ticket FROM model_calls WHERE event_seq=? AND provider=? AND slot=?",key).fetchone()
            if row is None or row["status"]!="pending" or row["ticket"]!=ticket:
                raise Conflict("invalid call ticket")
            raw=reply.usage if reply is not None else {}
            usage={"raw":raw,"normalized":normalize_usage(raw)}
            if reply is not None:
                value={"text":reply.text,"usage":raw}
                mode=getattr(provider,"thinking",None)
                if mode in ("enabled","disabled"):
                    value["thinking_mode"]=mode
                if reply.decision_detail is not None:
                    value.update(remember=reply.remember,decision_detail=reply.decision_detail)
                result=encode(value)
            else:result=None
            status="done" if reply is not None else "uncertain"
            db.execute("UPDATE model_calls SET status=?,ticket=NULL,result=? WHERE event_seq=? AND provider=? AND slot=?",
                       (status,result,*key))
            db.execute("INSERT INTO model_call_timing VALUES(?,?,?,?,?)",(*key,time.time(),elapsed))
            db.execute("INSERT INTO usage VALUES(?,?,?,?,?,?,?)",
                       (uuid.uuid4().hex,provider.name,provider.model,encode(usage),elapsed,status,time.time()))

    def status(self,event_seq,provider,slot="default"):
        with self.store.transaction(write=False) as db:
            row=db.execute("""SELECT event_seq,provider,slot,model,status,created
                FROM model_calls WHERE event_seq=? AND provider=? AND slot=?""",
                (event_seq,provider,slot)).fetchone()
            return dict(row) if row else None
