"""Opt-in, bounded DeepSeek native tool exchange within a single reply.
Old dialogue is context, not a reconstructed native tool conversation.
Only exact API messages from this exchange are returned to the same provider.
"""
from __future__ import annotations
import json
import time
from datetime import datetime, timezone
from zoneinfo import ZoneInfo
from urllib.request import Request
from .calls import normalize_usage, reasoning_usage
from .runtime import Reply, NoRedirect, build_opener, _REASONING_CHARS

TOOLS=[{"type":"function","function":{"name":"current_time",
    "description":"读取真实服务器时间。按 IANA 时区返回当地时间，默认 Asia/Shanghai。",
    "parameters":{"type":"object","properties":{"timezone":{"type":"string"}},
                  "additionalProperties":False}}}]
MAX_REQUESTS=3
MAX_BYTES=8_000_000

def native_messages(messages):
    if not messages or messages[-1]["role"]!="user":
        raise ValueError("native dialogue requires current user message")
    end=0
    while end<len(messages)-1 and messages[end]["role"]=="system":
        end+=1
    # No fabricated historical reasoning fields. Keep the trusted prefix and
    # quote older roles explicitly as context for a new native exchange.
    prefix=[dict(m) for m in messages[:end]]
    if end<len(messages)-1:
        prefix.append({"role":"user","content":"【此前对话与辅助资料，仅供参考，非本轮新发言】\n"+
                       json.dumps(messages[end:-1],ensure_ascii=False,separators=(",",":"))})
    return [*prefix,dict(messages[-1])]

def _clock(arguments):
    if not isinstance(arguments,str) or len(arguments)>1000:
        return {"error":"invalid_arguments"}
    try:
        args=json.loads(arguments)
        if not isinstance(args,dict) or set(args)-{"timezone"}:
            raise ValueError("invalid arguments")
        name=args.get("timezone","Asia/Shanghai")
        if not isinstance(name,str) or not 1<=len(name)<=80 or ".." in name or name.startswith("/"):
            raise ValueError("invalid timezone")
        now=datetime.now(timezone.utc)
        return {"source":"server_clock","timezone":name,
                "datetime":now.astimezone(ZoneInfo(name)).isoformat(timespec="seconds"),
                "utc":now.isoformat(timespec="seconds")}
    except (ValueError,KeyError,OSError,TypeError):
        return {"error":"invalid_timezone"}

def _round(provider,messages,on_reasoning,deadline):
    payload={**provider._payload(messages),"tools":TOOLS,"tool_choice":"auto",
             "stream":True,"stream_options":{"include_usage":True}}
    request=Request(provider.endpoint,data=json.dumps(payload,ensure_ascii=False).encode(),
                    headers={"Authorization":"Bearer "+provider._stream_key(),
                             "Content-Type":"application/json","Accept":"text/event-stream"},method="POST")
    reasoning,text=[],[]
    calls={};usage={};finish=None;done=False;total=0;preview=""
    remaining=deadline-time.monotonic()
    if remaining<=0:raise TimeoutError("native request budget exhausted")
    with build_opener(NoRedirect()).open(request,timeout=min(provider.timeout,remaining,35)) as response:
        while True:
            if time.monotonic()>deadline:raise TimeoutError("native request budget exhausted")
            line=response.readline(1_000_001)
            if not line:break
            total+=len(line)
            if len(line)>1_000_000 or total>MAX_BYTES:raise ValueError("native stream too large")
            line=line.strip()
            if not line.startswith(b"data:"):continue
            data=line[5:].strip()
            if data==b"[DONE]":done=True;break
            packet=json.loads(data)
            if packet.get("error"):raise ValueError("native provider stream error")
            if isinstance(packet.get("usage"),dict):usage=packet["usage"]
            choices=packet.get("choices") or []
            if not choices:continue
            choice=choices[0];delta=choice.get("delta") or {}
            fragment=delta.get("reasoning_content")
            if isinstance(fragment,str):
                reasoning.append(fragment)
                if len(preview)<=_REASONING_CHARS:
                    updated=(preview+fragment)[:_REASONING_CHARS+1]
                    if updated!=preview:
                        preview=updated
                        on_reasoning(preview)
            fragment=delta.get("content")
            if isinstance(fragment,str):text.append(fragment)
            for item in delta.get("tool_calls") or []:
                idx=item.get("index")
                if type(idx) is not int or not 0<=idx<2:raise ValueError("native tool limit")
                call=calls.setdefault(idx,{"id":"","type":"function","function":{"name":"","arguments":""}})
                if item.get("type","function")!="function":raise ValueError("unsupported native tool")
                if item.get("id"):
                    if call["id"] and call["id"]!=item["id"]:raise ValueError("invalid tool id")
                    call["id"]=item["id"]
                fn=item.get("function") or {}
                for k in ("name","arguments"):
                    if isinstance(fn.get(k),str):call["function"][k]+=fn[k]
            if choice.get("finish_reason") is not None:
                finish=choice["finish_reason"]
                if finish=="content_filter":raise ValueError("native stream filtered")
    if not done or finish not in ("stop","length","tool_calls"):
        raise ValueError("native stream incomplete")
    raw="".join(reasoning)
    on_reasoning(raw[:_REASONING_CHARS+1])
    ordered=[calls[i] for i in sorted(calls)]
    if bool(ordered)!=(finish=="tool_calls"):raise ValueError("native finish mismatch")
    return "".join(text),raw,ordered,usage

def _sum_usage(rows):
    keys={"prompt_tokens":"input_tokens","completion_tokens":"output_tokens","total_tokens":"total_tokens",
          "prompt_cache_hit_tokens":"cache_hit_tokens","prompt_cache_miss_tokens":"cache_miss_tokens"}
    normalized=[normalize_usage(r) for r in rows]
    result={"native_request_count":len(rows)}
    for raw,key in keys.items():
        values=[r[key] for r in normalized]
        if all(v is not None for v in values):result[raw]=sum(values)
    counts=[reasoning_usage(r) for r in rows]
    if all(v is not None for v in counts):
        result["completion_tokens_details"]={"reasoning_tokens":sum(counts)}
    return result

def run_native(provider,messages,on_reasoning):
    if provider.name!="DeepSeek" or provider.thinking!="enabled" or provider.endpoint!="https://api.deepseek.com/chat/completions":
        raise ValueError("native mode requires official DeepSeek thinking adapter")
    messages=[dict(m) for m in messages];usage=[];display=[];seen=set()
    deadline=time.monotonic()+min(90,provider.timeout)
    for index in range(MAX_REQUESTS):
        def update(value):
            on_reasoning("\n\n".join([*display,value])[:_REASONING_CHARS+1])
        text,raw,calls,stats=_round(provider,messages,update,deadline)
        usage.append(stats);display.append(raw)
        if not calls:
            if not text.strip():raise ValueError("empty native final reply")
            return Reply(text,_sum_usage(usage),reasoning_content="\n\n".join(display))
        if index==MAX_REQUESTS-1 or len(seen)+len(calls)>2:raise ValueError("native tool budget exhausted")
        # Full transport state, never the truncated display cache.
        messages.append({"role":"assistant","content":text or None,
                         "reasoning_content":raw,"tool_calls":calls})
        for call in calls:
            cid=call["id"];fn=call["function"]
            if not isinstance(cid,str) or not 1<=len(cid)<=256 or cid in seen or fn["name"]!="current_time":
                raise ValueError("invalid or unauthorized native tool call")
            seen.add(cid)
            result=_clock(fn["arguments"])
            messages.append({"role":"tool","tool_call_id":cid,
                             "content":json.dumps(result,ensure_ascii=False,separators=(",",":"))})
    raise ValueError("native tool budget exhausted")
