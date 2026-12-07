"""Explicit, event-driven model calls; no background inference."""
from __future__ import annotations
from dataclasses import dataclass
import asyncio
import json
import os
import time
from urllib.request import Request, build_opener, HTTPRedirectHandler
from urllib.parse import urlparse
from .calls import CallLedger

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self, req, fp, code, msg, headers, newurl):
        return None


@dataclass(frozen=True)
class Reply:
    text: str
    usage: dict
    remember: bool = False
    decision_detail: str | None = None

class CompatibleProvider:
    """OpenAI-compatible endpoint configured by the operator, never by a model."""
    def __init__(self, name, endpoint, model, key_env, *, max_tokens=None, timeout=90, temperature=None, thinking=None):
        url = urlparse(endpoint)
        if url.scheme != "https" or not url.hostname or url.username or url.password or url.fragment:
            raise ValueError("provider requires an HTTPS endpoint")
        if max_tokens is not None and (type(max_tokens) is not int or not 1 <= max_tokens <= 32768):
            raise ValueError("invalid output token limit")
        self.name, self.endpoint, self.model, self.key_env = name, endpoint, model, key_env
        if temperature is not None and (type(temperature) not in (int,float) or not 0 <= temperature <= 2):
            raise ValueError("invalid temperature")
        if thinking is not None and thinking not in ("enabled", "disabled"):
            raise ValueError("invalid thinking mode")
        self.max_tokens = max_tokens
        self.timeout = timeout
        self.temperature = temperature
        self.thinking = thinking

    async def complete(self, messages):
        return await asyncio.to_thread(self._complete, messages)

    def _payload(self, messages):
        payload = {"model": self.model, "messages": messages, "stream": False}
        if self.max_tokens is not None:
            payload["max_tokens"] = self.max_tokens
        if self.temperature is not None:
            payload["temperature"] = self.temperature
        if self.thinking is not None:
            payload["thinking"] = {"type": self.thinking}
        return payload

    def _complete(self, messages):
        key = os.environ[self.key_env]
        req = Request(self.endpoint, data=json.dumps(self._payload(messages)).encode(), headers={"Authorization": "Bearer " + key,
                             "Content-Type": "application/json"}, method="POST")
        with build_opener(NoRedirect()).open(req, timeout=self.timeout) as response:
            raw = response.read(8_000_001)
        if len(raw) > 8_000_000:
            raise ValueError("provider response too large")
        result = json.loads(raw)
        message = result["choices"][0]["message"]
        if not isinstance(message.get("content"), str):
            raise ValueError("provider did not return text")
        return Reply(message["content"], result.get("usage") or {})

class MockProvider:
    name, model = "mock", "echo"
    async def complete(self, messages):
        return Reply(messages[-1]["content"], {})

class Runtime:
    def __init__(self, store):
        self.store = store
        self.calls = CallLedger(store)
        self.providers = {}
        self.handlers = {}
        self.tools = {}

    def register_provider(self, provider):
        self.providers[provider.name] = provider

    def subscribe(self, topic, handler):
        self.handlers.setdefault(topic, []).append(handler)

    async def dispatch(self, event):
        # Explicit dispatch only. Handlers are trusted application code.
        for handler in self.handlers.get(event["topic"], ()):
            await handler(event)

    def register_tool(self, name, handler):
        if name in self.tools:
            raise ValueError("duplicate tool")
        self.tools[name] = handler

    async def call_tool(self, name, args, *, allowed):
        if name not in allowed:
            raise PermissionError("tool not authorized")
        return await self.tools[name](args)

    def context(self, block_ids, messages=()):
        # Caller controls order; no hidden prompt, summarization or tool schema.
        context = [{"role":"system","content":block["body"]} for block in self.store.snapshot(block_ids)]
        for item in messages:
            if item.get("role") not in ("system","user","assistant") or not isinstance(item.get("content"), str):
                raise ValueError("invalid message")
            context.append({"role":item["role"],"content":item["content"]})
        return context

    async def respond(self, name, messages, *, event_seq, slot="default", structured=False, envelope=None):
        if type(event_seq) is not int or event_seq <= 0 or not any(
            e["seq"] == event_seq for e in self.store.events(after=event_seq-1, limit=1)
        ):
            raise ValueError("a real persisted triggering event is required")
        if not messages or any(not isinstance(m, dict) or m.get("role") not in ("system","user","assistant") or not isinstance(m.get("content"), str) for m in messages):
            raise ValueError("valid messages required")
        provider = self.providers[name]
        if envelope is not None:
            from .shared_model_gateway import SharedGatewayProvider
            if structured or slot!="room-reply" or not isinstance(provider,SharedGatewayProvider):
                raise PermissionError("native decision only for configured room reply")
            provider=provider.for_envelope(envelope)
        if structured:
            from .shared_model_gateway import SharedGatewayProvider
            if isinstance(provider,SharedGatewayProvider):
                provider=SharedGatewayProvider(provider.name,provider.model,provider.path,
                    max_tokens=provider.max_tokens,structured=True)
        # Snapshot the request before any await; the caller cannot mutate it mid-flight.
        messages = json.loads(json.dumps(messages, ensure_ascii=False, allow_nan=False))
        ticket, cached = self.calls.begin(event_seq, provider, slot, messages)
        if cached is not None:
            return Reply(cached["text"], cached["usage"],cached.get("remember",False),cached.get("decision_detail"))
        start = time.monotonic()
        try:
            once=getattr(provider,"complete_once",None)
            reply=await once(messages,request_id=ticket) if once is not None else await provider.complete(messages)
            if not isinstance(reply, Reply) or not isinstance(reply.text, str) or not isinstance(reply.usage, dict):
                raise ValueError("invalid provider reply")
            if reply.decision_detail is not None and (reply.decision_detail not in ("yes","no","missing","invalid","legacy_unknown") or type(reply.remember) is not bool or reply.remember!=(reply.decision_detail=="yes")):
                raise ValueError("inconsistent provider decision")
        except BaseException:
            self.calls.finish(event_seq, provider, slot, ticket, elapsed=time.monotonic()-start)
            raise
        self.calls.finish(event_seq, provider, slot, ticket, reply=reply, elapsed=time.monotonic()-start)
        return reply
