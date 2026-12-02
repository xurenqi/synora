"""Use an existing, operator-authorized stateless model client without copying credentials.

Only trusted host code supplies the callable and non-secret identity metadata.
This adapter does not discover, load, copy or manage provider credentials.
"""
from __future__ import annotations
import asyncio
import json
from urllib.parse import urlsplit
from .runtime import Reply

class ExistingClientProvider:
    def __init__(self,name,model,endpoint,call,*,max_tokens=256,structured=True):
        if not isinstance(name,str) or not name or len(name)>128:
            raise ValueError("invalid provider name")
        if not isinstance(model,str) or not model.strip() or len(model)>128:
            raise ValueError("invalid model")
        if not isinstance(endpoint,str):
            raise ValueError("invalid endpoint")
        url=urlsplit(endpoint)
        if url.scheme!="https" or not url.hostname or url.username or url.password or url.query or url.fragment:
            raise ValueError("non-secret HTTPS endpoint required")
        if not callable(call) or type(max_tokens) is not int or not 1<=max_tokens<=4096 or type(structured) is not bool:
            raise ValueError("explicit client and output budget required")
        self.name,self.model,self.endpoint=name,model,endpoint
        self.max_tokens,self.structured=max_tokens,structured
        self._call=call

    async def complete(self,messages):
        if not isinstance(messages,list) or not messages or any(
            not isinstance(m,dict) or set(m)!={"role","content"} or
            m["role"] not in ("system","user","assistant") or not isinstance(m["content"],str)
            for m in messages):
            raise ValueError("only explicit text messages allowed")
        if len(json.dumps(messages,ensure_ascii=False).encode("utf-8"))>65536:
            raise ValueError("input exceeds byte budget")
        request={"messages":[dict(m) for m in messages],"max_tokens":self.max_tokens,
                 "thinking":False,"temperature":0.1}
        if self.structured:
            request["response_format"]={"type":"json_object"}
        result=await asyncio.to_thread(self._call,request)
        if not isinstance(result,dict) or not isinstance(result.get("choices"),list) or len(result["choices"])!=1:
            raise ValueError("invalid client response")
        choice=result["choices"][0]
        if not isinstance(choice,dict) or choice.get("finish_reason")!="stop":
            raise ValueError("incomplete client response")
        message=choice.get("message")
        if not isinstance(message,dict) or message.get("tool_calls") or not isinstance(message.get("content"),str):
            raise ValueError("expected completed text response")
        body=message["content"]
        if len(body.encode("utf-8"))>16384:
            raise ValueError("client response exceeds byte budget")
        usage=result.get("usage")
        if usage is None: usage={}
        if not isinstance(usage,dict):
            raise ValueError("invalid client usage")
        return Reply(body,usage)
