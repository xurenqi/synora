"""Bounded read-only client for the official Exa free MCP search/fetch endpoint.

Only approved public search keywords leave Synora. Endpoints and tool names are
fixed; no model-supplied headers, accounts, URLs, sessions or arbitrary methods.
"""
from __future__ import annotations
import json
import re
import time
import threading
import socket
import ssl
import http.client
from urllib.error import HTTPError, URLError
from urllib.request import Request, build_opener, HTTPRedirectHandler, ProxyHandler

ENDPOINT="https://mcp.exa.ai/mcp"
MAX_RESPONSE=384_000
SESSION_IDLE=120
SESSION_USES=20

class SessionExpired(RuntimeError):
    pass

def retryable(error):
    if (getattr(error,'headers',None) or {}).get('Retry-After'):return False
    if isinstance(error,SessionExpired):return True
    code=getattr(error,'status',getattr(error,'code',None))
    if type(code) is int:return code in (408,502,503,504)
    cause=error.reason if isinstance(error,URLError) else error
    if isinstance(cause,ssl.SSLError):return False
    if isinstance(cause,socket.gaierror):return cause.errno==socket.EAI_AGAIN
    return isinstance(cause,(TimeoutError,ConnectionError,http.client.RemoteDisconnected))

class SessionPool:
    # Public-only, process-local protocol session, serialized and bounded.
    # No chat context, credentials, result cache or background keepalive.
    def __init__(self):
        self.lock=threading.Lock()
        self.session=None
        self.last=0.0
        self.uses=0
    def reset(self):
        self.session=None
        self.last=0.0
        self.uses=0
    def run(self,deadline,fn,factory=None):
        left=deadline-time.monotonic()
        if left<=0 or not self.lock.acquire(timeout=left):raise TimeoutError('search deadline')
        try:
            if self.session is None or time.monotonic()-self.last>=SESSION_IDLE or self.uses>=SESSION_USES:
                self.reset()
                session=(factory or Session)(deadline)
                session.initialize()
                self.session=session
            session=self.session
            session.deadline=deadline
            try:
                result=fn(session)
            except Exception:
                self.reset()
                raise
            self.last=time.monotonic()
            self.uses+=1
            # Stateless servers may omit a session ID. Do not assume reuse.
            if not session.sid:self.reset()
            return result
        finally:self.lock.release()

_pool=SessionPool()

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,req,fp,code,msg,headers,newurl):
        return None

class Session:
    def __init__(self,deadline):
        self.deadline=deadline
        self.sid=None
        self.version=None
        self.seq=0
        self.opener=build_opener(ProxyHandler({}),NoRedirect())

    def rpc(self,method,params=None,*,notification=False):
        if time.monotonic()>=self.deadline:raise TimeoutError("search deadline")
        body={"jsonrpc":"2.0","method":method}
        if params is not None:body["params"]=params
        if not notification:
            self.seq+=1
            body["id"]=self.seq
        h={"Content-Type":"application/json","Accept":"application/json, text/event-stream",
           "Accept-Encoding":"identity","User-Agent":"SynoraPublicReader/1.0"}
        if self.sid:h["Mcp-Session-Id"]=self.sid
        if self.version:h["MCP-Protocol-Version"]=self.version
        req=Request(ENDPOINT,data=json.dumps(body,ensure_ascii=False).encode(),headers=h,method="POST")
        try:
            response=self.opener.open(req,timeout=min(10,max(.1,self.deadline-time.monotonic())))
        except HTTPError as exc:
            if exc.code==404 and self.sid and not (exc.headers or {}).get('Retry-After'):
                exc.close()
                raise SessionExpired('MCP session expired') from None
            raise
        with response as r:
            if not self.sid:
                sid=r.headers.get("Mcp-Session-Id")
                if sid and (len(sid)>256 or re.search(r"[\x00-\x20\x7f]",sid)):
                    raise ValueError("invalid session metadata")
                self.sid=sid
            if r.headers.get("Content-Encoding","identity").lower() not in ("","identity"):
                raise ValueError("unsupported encoding")
            if notification:
                if r.status not in (200,202):raise ValueError("notification failed")
                return None
            kind=r.headers.get("Content-Type","").split(";",1)[0].strip().lower()
            if r.status!=200:raise ValueError("public search unavailable")
            if kind=="application/json":
                raw=r.read(MAX_RESPONSE+1)
                if len(raw)>MAX_RESPONSE:raise ValueError("response too large")
                reply=json.loads(raw)
            elif kind=="text/event-stream":
                total=0; data=[];reply=None
                while time.monotonic()<self.deadline:
                    line=r.readline(MAX_RESPONSE+1-total)
                    total+=len(line)
                    if total>MAX_RESPONSE:raise ValueError("response too large")
                    if not line:break
                    if line.startswith(b"data:"):
                        data.append(line[5:].strip())
                    elif not line.strip() and data:
                        obj=json.loads(b"\n".join(data))
                        data=[]
                        if isinstance(obj,dict) and obj.get("id")==body["id"]:
                            reply=obj;break
            else:raise ValueError("unexpected MCP response type")
        if not isinstance(reply,dict) or reply.get("id")!=body["id"] or "error" in reply:
            raise RuntimeError("public search failed")
        if not isinstance(reply.get("result"),dict):raise ValueError("invalid MCP response")
        return reply["result"]

    def initialize(self):
        info=self.rpc("initialize",{"protocolVersion":"2025-03-26","capabilities":{},
            "clientInfo":{"name":"Synora","version":"1.0"}})
        v=info.get("protocolVersion")
        if v not in ("2025-03-26","2025-06-18","2025-11-25"):
            raise ValueError("unsupported MCP protocol")
        self.version=v
        self.rpc("notifications/initialized",notification=True)

    def call(self,name,args):
        if name not in ("web_search_exa","web_fetch_exa"):raise ValueError("unsupported tool")
        result=self.rpc("tools/call",{"name":name,"arguments":args})
        if result.get("isError") is True:raise RuntimeError("public search unavailable")
        content=result.get("content")
        if not isinstance(content,list):raise ValueError("missing text results")
        return [x["text"] for x in content[:8] if isinstance(x,dict) and
                x.get("type")=="text" and isinstance(x.get("text"),str)]

def parse_search(blocks,item,limit=4):
    results=[]
    # The server currently returns Title/URL/Published/Author/Highlights blocks.
    # Only an anchored metadata header starts a new result, not an ordinary link.
    for text in blocks:
        for block in re.split(r"\n---\n+(?=Title: )",text):
            m=re.match(r"Title: ([^\n]+)\nURL: ([^\n]+)\nPublished: ([^\n]*)\nAuthor: [^\n]*\nHighlights:\s*\n?(.*)\Z",block.strip(),re.S)
            if not m:continue
            title,url,published,highlights=m.groups()
            date=published[:40] if re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T[0-9:.]+Z)?",published.strip()) else None
            r=item(title,url.strip(),highlights,date)
            if r and r["title"] and r["excerpt"]:results.append(r)
            if len(results)>=limit:return results
    return results

def fetch_target(result,url_parser):
    p=url_parser(result["url"])
    if p is None or p.query or not p.path or p.path=="/":return False
    if re.search(r"/(?:login|logout|signout|signin|delete|remove|edit|admin|account|subscribe|vote|like|comment)(?:/|$)",p.path,re.I):
        return False
    return True

def parse_fetch(blocks,expected,text_cleaner):
    for block in blocks:
        m=re.match(r"# [^\n]+\nURL: ([^\n]+)\nPublished: [^\n]*\n\n(.*)\Z",block.strip(),re.S)
        if m and m.group(1).strip()==expected:
            body=text_cleaner(m.group(2),1200)
            if body:return body
    return None

def search(q,deadline,item,url_parser,text_cleaner,*,read_article=False,session_factory=Session,candidate_limit=4,objective=None):
    def run(session):
        blocks=session.call("web_search_exa",{"query":q,"objective":objective or "Find public relevant primary sources and verifiable facts. Exclude private personal information and unsafe or restricted content.","numResults":min(12,max(1,candidate_limit))})
        results=parse_search(blocks,item,limit=min(12,max(1,candidate_limit)))
        if read_article and time.monotonic()<deadline-1:
            for result in results:
                if not fetch_target(result,url_parser):continue
                try:
                    blocks=session.call("web_fetch_exa",{"urls":[result["url"]],"maxCharacters":1200})
                    body=parse_fetch(blocks,result["url"],text_cleaner)
                    if body:result["article_excerpt"]=body
                except Exception:
                    # Preserve found evidence; discard a possibly stale session.
                    session.sid=None
                break
        return results

    if session_factory is Session:
        return _pool.run(deadline,run)
    session=session_factory(deadline)
    session.initialize()
    return run(session)
