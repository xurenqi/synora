"""Candidate dynamic public-page renderer; NOT registered in production.

Requires an independently isolated unprivileged worker with OS-level egress
denial. An approved read-only broker must enforce DNS/TLS pinning, robots,
rate limits and no redirects on every request. No browser credentials or
access-control bypass. Do not run inside the chat service.
"""
from __future__ import annotations
import os
import re
import time
from urllib.parse import urlsplit

AGENT="SynoraPublicReader/1.0"
MAX_REQUESTS=12
MAX_BYTES=2_000_000
KINDS={"document":{"text/html"},"script":{"application/javascript","text/javascript","application/x-javascript"},
       "xhr":{"application/json","text/plain"},"fetch":{"application/json","text/plain"}}
BAD_PATH=re.compile(r"/(?:login|logout|signin|signout|account|admin|delete|remove|edit|comment|vote|like|subscribe|captcha|challenge)(?:/|$)",re.I)
CHALLENGE=re.compile(r"captcha|access denied|verify (?:that )?you are human|just a moment|请完成安全验证|人机验证|访问受限",re.I)

def origin(url):
    try:
        p=urlsplit(url)
        if (p.scheme!="https" or not p.hostname or p.username or p.password or p.port not in (None,443)
            or not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,63}",p.hostname,re.I)):return None
        return p.hostname
    except (ValueError,TypeError):return None

def eligible(target,url,method,kind):
    if method!="GET" or kind not in KINDS or not isinstance(url,str) or len(url)>1200:return False
    if re.search(r"[\x00-\x20\\]",url) or not origin(target) or origin(target)!=origin(url):return False
    p=urlsplit(url)
    return not (p.query or p.fragment or "%" in p.path or BAD_PATH.search(p.path)
                or any(x in (".","..") for x in p.path.split("/")))

def render(target,broker,*,executable_path=None,timeout=6.0):
    """Candidate only. broker(url,deadline) -> (bytes,MIME). Fail closed."""
    if os.geteuid()==0:raise PermissionError("renderer must run unprivileged")
    if not eligible(target,target,"GET","document"):raise ValueError("invalid target")
    if not 0<timeout<=10:raise ValueError("invalid timeout")
    from playwright.sync_api import sync_playwright, Error
    deadline=time.monotonic()+timeout
    requests=0;received=0;blocked=False
    with sync_playwright() as p:
        launch={"headless":True,"chromium_sandbox":True,"timeout":int(timeout*1000),
                "proxy":{"server":"http://127.0.0.1:1"}}
        if executable_path:launch["executable_path"]=executable_path
        browser=p.chromium.launch(**launch)
        try:
            context=browser.new_context(service_workers="block",accept_downloads=False,user_agent=AGENT,
                permissions=[],ignore_https_errors=False)
            context.route_web_socket("**/*",lambda ws:ws.close())
            def handle(route):
                nonlocal requests,received,blocked
                req=route.request
                if (blocked or time.monotonic()>=deadline or requests>=MAX_REQUESTS
                    or req.redirected_from is not None
                    or not eligible(target,req.url,req.method,req.resource_type)
                    or (req.is_navigation_request() and req.url!=target)):
                    route.abort();return
                requests+=1
                try:
                    body,mime=broker(req.url,deadline)
                    if not isinstance(body,bytes) or len(body)>384_000 or received+len(body)>MAX_BYTES:
                        raise ValueError("response size")
                    if mime not in KINDS[req.resource_type]:raise ValueError("response type")
                    received+=len(body)
                    route.fulfill(status=200,body=body,headers={"content-type":mime,"cache-control":"no-store"})
                except Exception:
                    blocked=True;route.abort()
            context.route("**/*",handle)
            page=context.new_page()
            page.goto(target,wait_until="domcontentloaded",timeout=max(1,int((deadline-time.monotonic())*1000)))
            if page.url!=target or blocked or CHALLENGE.search(page.title()):return None
            remaining=max(0,min(900,int((deadline-time.monotonic())*1000)))
            if remaining:page.wait_for_timeout(remaining)
            if blocked or page.url!=target:return None
            text=page.locator("body").inner_text(timeout=max(1,int((deadline-time.monotonic())*1000)))
            if CHALLENGE.search(text[:300]):return None
            text=" ".join(text.split())
            return text[:600] if len(text)>=40 else None
        except Error:
            return None
        finally:
            browser.close()
