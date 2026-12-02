"""Explicit, event-driven model calls; no background inference."""
from __future__ import annotations
from dataclasses import dataclass
import asyncio
import json
import os
import time
from urllib.request import Request, urlopen
from urllib.parse import urlparse

@dataclass(frozen=True)
class Reply:
    text: str
    usage: dict

class CompatibleProvider:
    """OpenAI-compatible endpoint configured by the operator, never by a model."""
    def __init__(self, name, endpoint, model, key_env):
        url = urlparse(endpoint)
        if url.scheme != "https" or not url.hostname or url.username or url.password:
            raise ValueError("provider requires an HTTPS endpoint")
        self.name, self.endpoint, self.model, self.key_env = name, endpoint, model, key_env

    async def complete(self, messages):
        return await asyncio.to_thread(self._complete, messages)

    def _complete(self, messages):
        key = os.environ[self.key_env]
        req = Request(self.endpoint, data=json.dumps(
            {"model": self.model, "messages": messages, "stream": False}
        ).encode(), headers={"Authorization": "Bearer " + key,
                             "Content-Type": "application/json"}, method="POST")
        with urlopen(req, timeout=90) as response:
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
        context = [{"role":"system","content":self.store.get(key)["body"]} for key in block_ids]
        for item in messages:
            if item.get("role") not in ("system","user","assistant") or not isinstance(item.get("content"), str):
                raise ValueError("invalid message")
            context.append({"role":item["role"],"content":item["content"]})
        return context

    async def respond(self, name, messages, *, event_seq):
        if type(event_seq) is not int or event_seq <= 0 or not any(
            e["seq"] == event_seq for e in self.store.events(after=event_seq-1, limit=1)
        ):
            raise ValueError("a real persisted triggering event is required")
        if not messages:
            raise ValueError("messages required")
        provider = self.providers[name]
        start = time.monotonic()
        try:
            reply = await provider.complete(messages)
        except Exception:
            self.store.record_usage(provider.name, provider.model, {}, time.monotonic()-start, "error")
            raise
        self.store.record_usage(provider.name, provider.model, reply.usage, time.monotonic()-start, "ok")
        return reply
