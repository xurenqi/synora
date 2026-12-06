"""Opt-in, read-only public search and bounded article extraction.

External requests contain a minimal approved search query, never the conversation.
Operator-owned SearXNG, official structured APIs, and optional Trafilatura.
No account sessions, arbitrary browser actions, CAPTCHA bypass or IP rotation.
"""
from __future__ import annotations

import asyncio
import http.client
import ipaddress
import json
import logging
import re
import socket
import ssl
import time
from datetime import datetime, timezone
from html import unescape
from urllib.parse import quote, urlencode, urlsplit
from urllib.robotparser import RobotFileParser

TOOL = "public_web_search"
DESCRIPTION = (
    "查询公开网页或官方公共数据，只读；选择本轮必要的最少关键词。"
    "参数 query（1至160字符），source=auto/github/wikipedia，read_article=true/false。"
    "auto 依赖已配置的通用搜索服务；github 查询公开仓库；wikipedia 查询公开百科。"
    "禁止查询私人联系方式、账号凭据、违法危险操作、规避封禁或访问控制、未公开数据。"
    "不要发送账号身份、完整聊天或长期记忆，不要从历史猜测或复制隐私。"
)
AGENT = "SynoraPublicReader/1.0"
MAX_JSON = 384_000
MAX_HTML = 384_000
MAX_EVIDENCE = 3000
MAX_RESULTS = 4

def clean_query(args):
    if not isinstance(args, dict) or set(args)-{"query","source","read_article"}:
        return None
    q=args.get("query")
    source=args.get("source","auto")
    read=args.get("read_article",False)
    if not isinstance(q,str) or source not in ("auto","github","wikipedia") or type(read) is not bool:
        return None
    q=" ".join(q.split())
    if not 1<=len(q)<=160 or re.search(r"https?://|[^\s@]+@[^\s@]+\.[^\s@]+|(?:\d[\s-]?){10,}|(?:^|\s)!|(?:api[_ -]?key|password|bearer|密码|密钥|验证码)\s*[:=：]|(?:sk|ghp|gho|github_pat)-?[A-Za-z0-9_]{18,}",q,re.I):
        return None
    return {"query":q,"source":source,"read_article":read}

def _public_ips(host):
    addresses=socket.getaddrinfo(host,443,type=socket.SOCK_STREAM)
    ips=list(dict.fromkeys(item[4][0] for item in addresses))
    if not ips or any(not ipaddress.ip_address(ip).is_global or ipaddress.ip_address(ip).is_multicast for ip in ips):
        raise ValueError("non-public address")
    return ips

def _url(value):
    if not isinstance(value,str) or len(value)>1200 or re.search(r"[\x00-\x20\\]",value):
        return None
    try:
        p=urlsplit(value)
        if p.scheme!="https" or not p.hostname or p.username or p.password or p.port not in (None,443) or p.fragment:
            return None
        # No IP literals, internal names, ambiguous hostnames, or encoded hosts.
        if not re.fullmatch(r"[a-z0-9.-]+\.[a-z]{2,63}",p.hostname,re.I):
            return None
        return p
    except ValueError:
        return None

def _read_response(conn, path, limit, *, deadline, accept):
    try:
        conn.request("GET",path,headers={"User-Agent":AGENT,"Accept":accept,"Accept-Encoding":"identity"})
        r=conn.getresponse()
        if r.status!=200:
            raise RuntimeError("public source unavailable")
        content_type=r.getheader("Content-Type","").split(";",1)[0].lower()
        if r.getheader("Content-Encoding","identity").lower() not in ("","identity"):
            raise ValueError("unsupported encoding")
        chunks=[]; length=0
        while True:
            if time.monotonic()>=deadline:
                raise TimeoutError("read deadline")
            chunk=r.read1(min(16384,limit+1-length))
            if not chunk: break
            length+=len(chunk)
            if length>limit: raise ValueError("response too large")
            chunks.append(chunk)
        return b"".join(chunks),content_type
    finally:
        conn.close()

def _https(value,limit,deadline,accept):
    p=_url(value)
    if p is None: raise ValueError("invalid public URL")
    # Pin to the validated DNS answer; TLS still validates the original host.
    ips=_public_ips(p.hostname)
    timeout=min(3,max(.1,deadline-time.monotonic()))
    conn=http.client.HTTPSConnection(p.hostname,443,timeout=timeout,context=ssl.create_default_context())
    conn._create_connection=lambda addr,timeout,source_address=None: socket.create_connection((ips[0],443),timeout,source_address)
    path=(p.path or "/")+("?" + p.query if p.query else "")
    return _read_response(conn,path,limit,deadline=deadline,accept=accept)

def _loopback_search(port,query,deadline):
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=min(4,max(.1,deadline-time.monotonic())))
    path="/search?"+urlencode({"q":query,"format":"json","safesearch":2})
    raw,kind=_read_response(conn,path,MAX_JSON,deadline=deadline,accept="application/json")
    if kind!="application/json": raise ValueError("expected JSON")
    return json.loads(raw)

def _api(value,deadline):
    raw,kind=_https(value,MAX_JSON,deadline,"application/json")
    if kind!="application/json": raise ValueError("expected JSON")
    data=json.loads(raw)
    if not isinstance(data,dict): raise ValueError("invalid public data")
    return data

def _text(value,limit):
    if not isinstance(value,str): return ""
    return " ".join(unescape(re.sub(r"<[^>]{1,200}>"," ",value)).split())[:limit]

def _item(title,url,excerpt,date=None):
    if _url(url) is None: return None
    item={"title":_text(title,160),"url":url,"excerpt":_text(excerpt,420)}
    if isinstance(date,str): item["published_or_updated"]=_text(date,40)
    return item

def _github(q,deadline):
    data=_api("https://api.github.com/search/repositories?"+urlencode({"q":q,"per_page":4}),deadline)
    return [_item(x.get("full_name"),x.get("html_url"),x.get("description"),x.get("updated_at"))
            for x in data.get("items",[])[:MAX_RESULTS] if isinstance(x,dict)]

def _wiki(q,deadline):
    host="zh.wikipedia.org" if re.search(r"[\u3400-\u9fff]",q) else "en.wikipedia.org"
    data=_api("https://"+host+"/w/api.php?"+urlencode({
        "action":"query","list":"search","srsearch":q,"srlimit":4,"format":"json","utf8":1
    }),deadline)
    return [_item(x.get("title"),"https://"+host+"/wiki/"+quote(str(x.get("title","")).replace(" ","_"),safe=""),x.get("snippet"),x.get("timestamp"))
            for x in data.get("query",{}).get("search",[])[:MAX_RESULTS] if isinstance(x,dict)]

def _searxng(port,q,deadline):
    data=_loopback_search(port,q,deadline)
    return [_item(x.get("title"),x.get("url"),x.get("content"),x.get("publishedDate"))
            for x in data.get("results",[])[:12] if isinstance(x,dict)]

def _read_article(item,hosts,deadline):
    p=_url(item["url"])
    # Operator-approved article hosts only, no authenticated/query-string URLs.
    if p is None or p.hostname not in hosts or p.query or not p.path or p.path=="/":
        return None
    if re.search(r"/(?:login|logout|signout|signin|delete|remove|edit|admin|account|subscribe|vote|like|comment)(?:/|$)",p.path,re.I):
        return None
    try:
        from trafilatura import extract
        robots,kind=_https("https://"+p.hostname+"/robots.txt",48_000,deadline,"text/plain")
        if kind!="text/plain": return None
        parser=RobotFileParser()
        parser.parse(robots.decode("utf-8",errors="replace").splitlines())
        if not parser.can_fetch(AGENT,item["url"]): return None
        # No redirect following, no scripts, no cookies, no forms or comments.
        raw,kind=_https(item["url"],MAX_HTML,deadline,"text/html")
        if kind!="text/html": return None
        body=extract(raw,url=item["url"],favor_precision=True,include_comments=False,include_tables=True,include_images=False,fast=True)
        if not isinstance(body,str) or not body.strip(): return None
        return _text(body,1200)
    except Exception:
        return None

def search(args,*,port=None,hosts=frozenset()):
    request=clean_query(args)
    if request is None: raise ValueError("invalid public query")
    deadline=time.monotonic()+8
    q=request["query"]; source=request["source"]
    if source=="github": raw=_github(q,deadline)
    elif source=="wikipedia": raw=_wiki(q,deadline)
    elif port is not None: raw=_searxng(port,q,deadline)
    else: return {"source":"public_web","status":"not_configured","results":[]}
    seen=set();items=[]
    for item in raw:
        if not item or item["url"] in seen: continue
        seen.add(item["url"]); items.append(item)
        if len(items)>=MAX_RESULTS: break
    if request["read_article"] and source=="auto" and hosts and time.monotonic()<deadline-1:
        for item in items:
            if _url(item["url"]).hostname in hosts:
                body=_read_article(item,hosts,deadline)
                if body: item["article_excerpt"]=body
                break
    # Strict character budget, not a claim about tokenizer-specific token counts.
    result={"source":source if source!="auto" else "searxng","retrieved_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),"status":"selected" if items else "no_results","results":[]}
    for item in items:
        trial={**result,"results":[*result["results"],item]}
        if len(json.dumps(trial,ensure_ascii=False))<=MAX_EVIDENCE: result=trial
        else:
            item.pop("article_excerpt",None)
            trial={**result,"results":[*result["results"],item]}
            if len(json.dumps(trial,ensure_ascii=False))<=MAX_EVIDENCE: result=trial
    if not result["results"]: result["status"]="no_results"
    return result

def configured_tools(env):
    # Off unless explicitly enabled by operator; users must also opt in per turn.
    if env.get("SYNORA_WEB_ENABLED")!="1": return {}
    try:
        raw=env.get("SYNORA_SEARXNG_PORT","")
        port=int(raw) if raw else None
        if port is not None and not 1024<=port<=65535: raise ValueError("invalid local port")
        hosts=frozenset(x.strip().lower() for x in env.get("SYNORA_ARTICLE_HOSTS","").split(",") if x.strip())
        if len(hosts)>50 or any(_url("https://"+x+"/") is None or _url("https://"+x+"/").hostname!=x for x in hosts):
            raise ValueError("invalid article hosts")
    except (ValueError,TypeError):
        logging.getLogger(__name__).warning("Invalid optional public web configuration")
        return {}
    sources=frozenset(env.get("SYNORA_WEB_SOURCES","github").split(","))
    if not sources or sources-{"github","wikipedia","auto"} or ("auto" in sources and port is None):
        return {}
    modes="；当前仅允许 source="+"/".join(sorted(sources))+"；其他来源禁止选择。retrieved_at 是实际查询时刻，published_or_updated 是来源日期，不等于当前时刻。"
    async def invoke(args):
        request=clean_query(args)
        if request is None or request["source"] not in sources:
            return {"source":"public_web","status":"not_configured","results":[]}
        return await asyncio.to_thread(search,request,port=port,hosts=hosts)
    return {TOOL:(DESCRIPTION+modes,invoke)}
