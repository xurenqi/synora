"""Direct public read tools using the existing HTTPS/robots/rate policy."""
from __future__ import annotations
import asyncio
import base64
import json
import re
import socket
import time
from datetime import datetime, timezone
from pathlib import Path
from . import web_lookup as web
from . import search_convergence as convergence

SOCKET="/run/synora-browser-read.sock"
BROWSER="browser_navigate"
FETCH="public_fetch"
NAMES=frozenset((BROWSER,FETCH))
MIME={"document":{"text/html"},"script":{"application/javascript","text/javascript","application/x-javascript"},
      "xhr":{"application/json","text/plain"},"fetch":{"application/json","text/plain"}}
BAD=re.compile(r"/(?:login|logout|signout|signin|delete|remove|edit|admin|account|subscribe|vote|like|comment|captcha|challenge|oauth|auth|private|settings|inbox|messages)(?:/|$)",re.I)

def clean(args):
    if not isinstance(args,dict) or set(args)!={"url"}:return None
    value=args["url"]
    p=web._url(value)
    if not p or len(value)>1000 or p.netloc!=p.hostname or not p.path or p.query or "%" in p.path or BAD.search(p.path):return None
    if any(x in (".","..") for x in p.path.split("/")):return None
    if re.search(r"(?i)(?:token|secret|password|api[_-]?key|ghp_|github_pat_)|[a-z0-9_-]{60,}",p.path):return None
    return value

def _result(url,source,text):
    return {"source":source,"status":"selected","retrieved_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),
            "results":[{"url":url,"article_excerpt":text[:1600]}]}

def _read(args,gate,*,browser,https=None,socket_path=SOCKET):
    url=clean(args)
    if url is None:return {"status":"unavailable"}
    https=https or web._https
    p=web._url(url)
    deadline=time.monotonic()+10
    if not gate.reserve(p.hostname,10):return {"status":"unavailable"}
    try:
        robots,kind=https("https://"+p.hostname+"/robots.txt",48000,deadline,"text/plain")
        if kind!="text/plain" or not convergence.robots_allowed(robots,url):
            gate.pause(p.hostname,86400)
            return {"status":"unavailable"}
        raw,kind=https(url,384000,deadline,"text/html")
        if kind!="text/html":return {"status":"unavailable"}
        if not browser:
            text=convergence.extract(raw)
            return _result(url,FETCH,text) if text else {"status":"unavailable"}
        if time.monotonic()>=deadline-1:return {"status":"unavailable"}
        used=0
        count=0
        initial=False
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
            conn.settimeout(max(.1,deadline-time.monotonic()))
            conn.connect(socket_path)
            with conn.makefile("rwb") as wire:
                def send(obj):
                    conn.settimeout(max(.1,deadline-time.monotonic()))
                    wire.write((json.dumps(obj,separators=(",",":"))+"\n").encode())
                    wire.flush()
                send({"url":url})
                while time.monotonic()<deadline:
                    conn.settimeout(max(.1,deadline-time.monotonic()))
                    line=wire.readline(12000)
                    if not line or len(line)>=12000:break
                    item=json.loads(line)
                    if not isinstance(item,dict):break
                    if item.get("type")=="result":
                        text=item.get("text")
                        if initial and isinstance(text,str) and 1<=len(text)<=1600:
                            return _result(url,BROWSER,text)
                        break
                    if item.get("type")!="fetch":break
                    resource=clean({"url":item.get("url")})
                    mode=item.get("kind")
                    count+=1
                    if (not resource or mode not in MIME or count>12 or web._url(resource).hostname!=p.hostname
                        or not convergence.robots_allowed(robots,resource) or (mode=="document" and resource!=url)):
                        send({"type":"denied"})
                        break
                    if not initial:
                        if mode!="document" or resource!=url:break
                        data,mime=raw,kind
                        initial=True
                    else:
                        data,mime=https(resource,384000,deadline,", ".join(sorted(MIME[mode])))
                    used+=len(data)
                    if mime not in MIME[mode] or used>2_000_000:
                        send({"type":"denied"})
                        break
                    send({"type":"resource","mime":mime,"body":base64.b64encode(data).decode("ascii")})
    except Exception as exc:
        status=getattr(exc,"status",0)
        gate.pause(p.hostname,max(convergence.retry_seconds(exc),3600 if status in (401,403,429) else 120))
    return {"status":"unavailable"}

def configured(env):
    root=env.get("SYNORA_DATA_DIR")
    if env.get("SYNORA_WEB_ENABLED")!="1" or not root:return {}
    gate=convergence.Gate(root)
    result={}
    async def fetch(args):return await asyncio.to_thread(_read,args,gate,browser=False)
    async def browser(args):return await asyncio.to_thread(_read,args,gate,browser=True)
    if env.get("SYNORA_DIRECT_FETCH_ENABLED")=="1":
        result[FETCH]=("直接读取已知公开HTTPS网页的静态正文。参数 {\"url\":\"网页地址\"}。无需搜索；仅无登录、无查询参数的公开页面。",fetch)
    if env.get("SYNORA_BROWSER_ENABLED")=="1" and Path(SOCKET).is_socket():
        result[BROWSER]=("微软Playwright MCP：打开已知的公开HTTPS网页，渲染JavaScript并读取页面快照。参数 {\"url\":\"网页地址\"}。无需先搜索，不登录、不点击、不提交表单；站点策略或资源限制可能导致无法读取。",browser)
    return result
