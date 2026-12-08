"""One-shot, best-effort startup of already-enabled public tools.

No user query, chat context, model call, credentials, repeated health polling
or automatic enabling of an optional provider. Requests retain their own opt-in.
"""
from __future__ import annotations
import logging
import os
import threading
import time
from . import exa_public, search_convergence, web_lookup, direct_web

log=logging.getLogger("gunicorn.error")
_lock=threading.Lock()
_started_pid=None

def _warm_exa(root):
    deadline=time.monotonic()+12
    gate=search_convergence.Gate(root)
    try:
        # Respect the same cross-worker minimum interval and all cooldowns.
        if not gate.reserve("mcp.exa.ai",2):
            time.sleep(2.05)
            if not gate.reserve("mcp.exa.ai",2):
                log.info("tool_startup exa cooldown")
                return "cooldown"
        try:
            reusable=exa_public._pool.run(deadline,lambda session:bool(session.sid))
        except Exception as exc:
            code=getattr(exc,"status",getattr(exc,"code",0))
            retry=search_convergence.retry_seconds(exc)
            if retry or code in (401,403,429):
                gate.pause("mcp.exa.ai",max(retry,3600 if code in (401,403,429) else 0))
            # A failed optional startup probe must not permanently disable chat
            # or suppress future ordinary, permitted lookups.
            reason=web_lookup.failure_reason(exc)
            log.warning("tool_startup exa unavailable %s",reason)
            return reason
        state="session_ready" if reusable else "stateless"
        log.info("tool_startup exa %s",state)
        return state
    except Exception:
        log.warning("tool_startup exa unavailable local_error")
        return "local_error"

def start(env,tools):
    global _started_pid
    if env.get("SYNORA_WEB_ENABLED")!="1" or web_lookup.TOOL not in tools:
        return
    with _lock:
        pid=os.getpid()
        if _started_pid==pid:return
        _started_pid=pid
    if env.get("SYNORA_BROWSER_ENABLED")=="1":
        # The existing systemd socket is ready; keep per-request Chrome sandbox
        # and fresh context. Do not keep a cross-account browser page alive.
        log.info("tool_startup browser %s","socket_ready" if direct_web.BROWSER in tools else "socket_unavailable")
    root=env.get("SYNORA_DATA_DIR")
    requested=set(x.strip() for x in env.get("SYNORA_WEB_SOURCES","github").split(","))
    if root and env.get("SYNORA_EXA_MCP_ENABLED")=="1" and requested.intersection(("auto","bilibili")):
        try:
            threading.Thread(target=_warm_exa,args=(root,),name="synora-tool-startup",daemon=True).start()
        except RuntimeError:
            log.warning("tool_startup exa unavailable thread_error")
