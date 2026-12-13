"""Explicit, event-driven model calls; no background inference."""
from __future__ import annotations
from dataclasses import dataclass, field, replace
from contextlib import closing
from contextvars import ContextVar
from pathlib import Path
import hashlib
import sqlite3
import stat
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
    reasoning_content: str | None = field(default=None, repr=False, compare=False)

# Shared, bounded temporary display cache for multiple web workers. On Linux
# the cache is in /dev/shm, separate from conversation storage and call ledger.
# If unavailable, the optional display degrades to the existing public summary.
_REASONING_TTL = 3600
_REASONING_LIMIT = 128
_REASONING_CHARS = 32768
# Scoped to one authenticated streaming POST; copied into asyncio.to_thread.
reasoning_sink = ContextVar('synora_reasoning_sink', default=None)

def _reasoning_path(store, create=False):
    uid = os.getuid()
    scope = hashlib.sha256(os.fsencode(store.path.resolve())).hexdigest()
    root = Path("/dev/shm") / ("synora-reasoning-%s-%s" % (uid, scope))
    if create:
        root.mkdir(mode=0o700, exist_ok=True)
    info = root.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid != uid or info.st_mode & 0o077:
        raise PermissionError("private reasoning cache required")
    path = root / "cache.sqlite3"
    if create:
        fd = os.open(path, os.O_RDWR | os.O_CREAT | os.O_NOFOLLOW, 0o600)
        os.close(fd)
    info = path.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid != uid or info.st_mode & 0o077:
        raise PermissionError("private reasoning cache required")
    return path

def _cache_connection(store, create=False):
    if not hasattr(os, "getuid") or not hasattr(os, "O_NOFOLLOW") or not Path("/dev/shm").is_dir():
        raise OSError("shared memory cache unavailable")
    path = _reasoning_path(store, create)
    db = sqlite3.connect(path, timeout=0.5)
    try:
        db.execute("PRAGMA secure_delete=ON")
        if create:
            db.execute("""CREATE TABLE IF NOT EXISTS reasoning(
                event INTEGER, turn TEXT, slot TEXT, expires REAL, value TEXT,
                PRIMARY KEY(event,turn,slot))""")
        return db
    except BaseException:
        db.close()
        raise

def _remember_reasoning(store, event, turn, slot, value):
    if not isinstance(turn,str) or not turn or not isinstance(value,str) or not value.strip():
        return
    if len(value) > _REASONING_CHARS:
        value = value[:_REASONING_CHARS] + "\n…（显示长度已达上限）"
    now = time.monotonic()
    try:
        with closing(_cache_connection(store, True)) as db, db:
            db.execute("DELETE FROM reasoning WHERE expires<=?", (now,))
            db.execute("INSERT OR REPLACE INTO reasoning VALUES(?,?,?,?,?)",
                       (event,turn,slot,now+_REASONING_TTL,value))
            db.execute("""DELETE FROM reasoning WHERE rowid IN
                (SELECT rowid FROM reasoning ORDER BY expires DESC,rowid DESC LIMIT -1 OFFSET ?)""",(_REASONING_LIMIT,))
    except (OSError,sqlite3.Error):
        pass  # Optional display must not fail the delivered response.

def transient_reasoning(store, event, turn, slot):
    try:
        with closing(_cache_connection(store)) as db, db:
            now = time.monotonic()
            db.execute("DELETE FROM reasoning WHERE expires<=?", (now,))
            row = db.execute("SELECT value FROM reasoning WHERE event=? AND turn=? AND slot=? AND expires>?",
                             (event,turn,slot,now)).fetchone()
            return row[0] if row else None
    except (OSError,sqlite3.Error):
        return None

def discard_reasoning(store, events):
    try:
        with closing(_cache_connection(store)) as db, db:
            db.executemany("DELETE FROM reasoning WHERE event=?",((e,) for e in events))
    except (OSError,sqlite3.Error):
        pass

def _discard_reasoning_slot(store, event, turn, slot):
    try:
        with closing(_cache_connection(store)) as db, db:
            db.execute("DELETE FROM reasoning WHERE event=? AND turn=? AND slot=?",(event,turn,slot))
    except (OSError,sqlite3.Error):
        pass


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

    @property
    def supports_live_reasoning(self):
        return type(self) is CompatibleProvider

    def _stream_key(self):
        return os.environ[self.key_env]

    async def complete_stream(self, messages, on_reasoning):
        return await asyncio.to_thread(self._complete_stream, messages, on_reasoning)

    def _complete_stream(self, messages, on_reasoning):
        payload = {**self._payload(messages), "stream": True,
                   "stream_options": {"include_usage": True}}
        req = Request(self.endpoint, data=json.dumps(payload).encode(),
                      headers={"Authorization": "Bearer " + self._stream_key(),
                               "Content-Type": "application/json", "Accept": "text/event-stream"},
                      method="POST")
        text, reasoning, usage = [], "", {}
        total, published = 0, ""
        finished, done = None, False
        with build_opener(NoRedirect()).open(req, timeout=self.timeout) as response:
            while True:
                line = response.readline(1_000_001)
                if not line:
                    break
                total += len(line)
                if len(line) > 1_000_000 or total > 8_000_000:
                    raise ValueError("provider stream too large")
                line = line.strip()
                if not line.startswith(b"data:"):
                    continue
                data = line[5:].strip()
                if data == b"[DONE]":
                    done = True
                    break
                chunk = json.loads(data)
                if chunk.get("error"):
                    raise ValueError("provider stream error")
                if isinstance(chunk.get("usage"), dict):
                    usage = chunk["usage"]
                choices = chunk.get("choices") or []
                if not choices:
                    continue
                choice = choices[0]
                delta = choice.get("delta") or {}
                fragment = delta.get("reasoning_content")
                if isinstance(fragment, str) and len(reasoning) <= _REASONING_CHARS:
                    reasoning = (reasoning + fragment)[:_REASONING_CHARS + 1]
                fragment = delta.get("content")
                if isinstance(fragment, str):
                    text.append(fragment)
                if reasoning != published:
                    on_reasoning(reasoning)
                    published = reasoning
                if choice.get("finish_reason") is not None:
                    finished = choice["finish_reason"]
                    if finished == "content_filter":
                        raise ValueError("provider filtered stream")
        if not done or finished not in ("stop", "length"):
            raise ValueError("provider stream incomplete")
        if reasoning != published:
            on_reasoning(reasoning)
        return Reply("".join(text),usage,reasoning_content=reasoning or None)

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
        return self._decode_reply(result)

    def _decode_reply(self, result):
        message = result["choices"][0]["message"]
        if not isinstance(message.get("content"), str):
            raise ValueError("provider did not return text")
        reasoning = message.get("reasoning_content")
        if self.name != "DeepSeek" or self.thinking != "enabled" or not isinstance(reasoning, str):
            reasoning = None
        return Reply(message["content"], result.get("usage") or {}, reasoning_content=reasoning)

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
        if type(event_seq) is not int or event_seq <= 0:
            raise ValueError("a real persisted triggering event is required")
        trigger = next((e for e in self.store.events(after=event_seq-1, limit=1)
                        if e["seq"] == event_seq), None)
        if trigger is None:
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
        display = (name == "DeepSeek" and getattr(provider,"thinking",None) == "enabled"
                   and slot in ("rebuild-chat","rebuild-chat-final")
                   and trigger["topic"] == "rebuild.chat.requested"
                   and trigger["payload"].get("reasoning_display") is True
                   and not trigger["payload"].get("memory_task_input_isolated"))
        turn = trigger["payload"].get("turn") if display else None
        native = (display and not trigger["payload"].get("reasoning_guest")
                   and getattr(provider,"native_mode","independent")=="native"
                  and getattr(provider,"supports_live_reasoning",False))
        if native:
            from .native_tools import native_messages, run_native
            messages = native_messages(messages)
        # The native group has a distinct identity; its receipt aggregates the
        # actual requests, and cannot be reused as an independent request.
        fingerprint_input = {"messages":messages,"native_tools":"clock-v1"} if native else messages
        ticket, cached = self.calls.begin(event_seq, provider, slot, fingerprint_input)
        if cached is not None:
            return Reply(cached["text"],cached["usage"],cached.get("remember",False),cached.get("decision_detail"))
        start = time.monotonic()
        sink = reasoning_sink.get() if display else None
        last_cache = -1.0
        def publish(value):
            nonlocal last_cache
            if sink is not None:
                # Push first. The history/fallback cache never gates delivery.
                sink(slot,value)
            now=time.monotonic()
            if now-last_cache>=0.25:
                _remember_reasoning(self.store,event_seq,turn,slot,value)
                last_cache=now
        try:
            once=getattr(provider,"complete_once",None)
            if native:
                reply=await asyncio.to_thread(run_native,provider,messages,publish)
            elif display and getattr(provider,"supports_live_reasoning",False):
                reply=await provider.complete_stream(messages,publish)
            else:
                reply=await once(messages,request_id=ticket) if once is not None else await provider.complete(messages)
            if not isinstance(reply, Reply) or not isinstance(reply.text, str) or not isinstance(reply.usage, dict):
                raise ValueError("invalid provider reply")
            if reply.decision_detail is not None and (reply.decision_detail not in ("yes","no","missing","invalid","legacy_unknown") or type(reply.remember) is not bool or reply.remember!=(reply.decision_detail=="yes")):
                raise ValueError("inconsistent provider decision")
        except BaseException:
            if display:
                _discard_reasoning_slot(self.store,event_seq,turn,slot)
            self.calls.finish(event_seq, provider, slot, ticket, elapsed=time.monotonic()-start)
            raise
        self.calls.finish(event_seq, provider, slot, ticket, reply=reply, elapsed=time.monotonic()-start)
        if display:
            _remember_reasoning(self.store,event_seq,turn,slot,reply.reasoning_content)
        return replace(reply, reasoning_content=None) if reply.reasoning_content is not None else reply
