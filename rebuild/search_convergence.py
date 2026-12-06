"""Local public-search convergence. No crawling, impersonation or persistent result cache."""
from __future__ import annotations
import concurrent.futures as futures
from html.parser import HTMLParser
from email.utils import parsedate_to_datetime
import hashlib
import re
import sqlite3
import threading
import time
import unicodedata
from pathlib import Path
from urllib.parse import parse_qsl,urlencode,urlsplit
from urllib.robotparser import RobotFileParser

CANDIDATES=12
MAX_FINAL=4
MAX_READS=2
AGENT="SynoraPublicReader/1.0"
_pool=futures.ThreadPoolExecutor(max_workers=2,thread_name_prefix="public-page")
_slots=threading.BoundedSemaphore(2)
_guard=threading.Lock()
_active={}
_search_slots=threading.BoundedSemaphore(1)

def norm(s):
    return unicodedata.normalize("NFKC",s).casefold()

def terms(s):
    out=set(re.findall(r"[a-z0-9]{2,}",norm(s)))
    for x in re.findall(r"[\u3400-\u9fff\u3040-\u30ff]+",norm(s)):
        out.update(x[i:i+2] for i in range(max(1,len(x)-1)))
    return out

def key(url):
    p=urlsplit(url)
    query=urlencode([(k,v) for k,v in parse_qsl(p.query,keep_blank_values=True)
                     if not k.lower().startswith("utm_") and k.lower() not in ("fbclid","gclid")])
    return (p.hostname,(p.path or "/").rstrip("/"),query)

def rank(query,raw,url_parser):
    q=terms(query); seen=set(); matches=[]; titles=set()
    for i,item in enumerate(raw[:CANDIDATES]):
        if not item or not url_parser(item.get("url")):continue
        k=key(item["url"])
        t=norm(item.get("title",""))
        e=norm(item.get("excerpt",""))
        signature=(t,e[:120])
        if k in seen or signature in titles:continue
        seen.add(k);titles.add(signature)
        # Provider order is a useful prior for multilingual semantic search.
        # Text overlap refines it; no invented authority or factual accuracy score.
        score=1/(1+i/4)+.55*len(q&terms(t))/max(1,len(q))+.25*len(q&terms(e))/max(1,len(q))
        matches.append((score,i,dict(item)))
    remaining=sorted(matches,key=lambda x:(-x[0],x[1])); out=[];hosts=set()
    while remaining and len(out)<MAX_FINAL:
        # Prefer source diversity, but do not discard results from one domain.
        index=max(range(len(remaining)),key=lambda j:remaining[j][0]-(.23 if key(remaining[j][2]["url"])[0] in hosts else 0))
        _,_,item=remaining.pop(index)
        hosts.add(key(item["url"])[0]);out.append(item)
    return out,len(matches)

class Gate:
    """Cross-process cooldown metadata only; no URLs, queries or result content."""
    def __init__(self,root):
        self.path=Path(root)/"public-web-rate.sqlite3"
    def reserve(self,host,interval):
        now=time.time()
        token=hashlib.sha256(host.encode()).hexdigest()
        with sqlite3.connect(self.path,timeout=.3) as db:
            db.execute("CREATE TABLE IF NOT EXISTS rate(host TEXT PRIMARY KEY, next REAL NOT NULL)")
            db.execute("BEGIN IMMEDIATE")
            db.execute("DELETE FROM rate WHERE next<?",(now-86400,))
            row=db.execute("SELECT next FROM rate WHERE host=?",(token,)).fetchone()
            if row and row[0]>now:return False
            if not row and db.execute("SELECT count(*) FROM rate").fetchone()[0]>=1024:return False
            db.execute("INSERT INTO rate VALUES(?,?) ON CONFLICT(host) DO UPDATE SET next=excluded.next",(token,now+interval))
            return True
    def pause(self,host,seconds):
        token=hashlib.sha256(host.encode()).hexdigest()
        with sqlite3.connect(self.path,timeout=.3) as db:
            db.execute("INSERT INTO rate VALUES(?,?) ON CONFLICT(host) DO UPDATE SET next=max(next,excluded.next)",(token,time.time()+seconds))

def retry_seconds(error):
    raw=(getattr(error,"headers",None) or {}).get("Retry-After")
    if not raw:return 0
    try:
        if raw.isdecimal():return min(int(raw),31536000)
        return max(0,min(31536000,parsedate_to_datetime(raw).timestamp()-time.time()))
    except (AttributeError,TypeError,ValueError,OverflowError):return 0

def robots_allowed(raw,url):
    text=raw.decode("utf-8",errors="replace")
    # stdlib parser lacks full RFC9309 wildcard semantics; conservatively skip
    # ambiguous policies rather than reading a possibly disallowed path.
    for line in text.splitlines():
        if re.match(r"\s*(?:allow|disallow)\s*:",line,re.I) and re.search(r"[*$]",line.split("#",1)[0]):return False
    if not re.search(r"(?im)^\s*user-agent\s*:",text):return False
    parser=RobotFileParser()
    parser.parse(text.splitlines())
    if not parser.can_fetch(AGENT,url):return False
    # This request is deliberately not retried or delayed into another turn.
    if parser.crawl_delay(AGENT) or parser.request_rate(AGENT):return False
    return True

class Article(HTMLParser):
    """Small dependency-free extractor for semantically marked static pages."""
    def __init__(self):
        super().__init__(convert_charrefs=True)
        self.stack=[];self.blocks=[];self.current=[];self.title=[];self.capture=None
    def handle_starttag(self,tag,attrs):
        if tag in ("script","style","nav","footer","header","aside","form","noscript","article","main","title"):
            self.stack.append(tag)
        if tag in ("p","h1","h2","h3") and any(x in self.stack for x in ("main","article")) and not any(x in self.stack for x in ("script","style","nav","footer","header","aside","form","noscript")):
            self.capture=tag;self.current=[]
    def handle_endtag(self,tag):
        if self.capture==tag:
            text=" ".join(" ".join(self.current).split())
            if text:self.blocks.append(text)
            self.capture=None
        if tag in self.stack:
            i=len(self.stack)-1-self.stack[::-1].index(tag)
            self.stack=self.stack[:i]
    def handle_data(self,data):
        if "title" in self.stack:self.title.append(data)
        if self.capture and not any(x in self.stack for x in ("script","style","nav","footer","header","aside","form","noscript")):
            self.current.append(data)

def extract(raw):
    p=Article()
    p.feed(raw.decode("utf-8",errors="replace"))
    title=" ".join(p.title).casefold()
    if re.search(r"captcha|access denied|verify (?:you|human)|just a moment|访问受限|安全验证|人机验证",title):return None
    body=" ".join(p.blocks).strip()
    if re.search(r"verify (?:that )?you are human|complete the security check|请完成安全验证|请进行人机验证|访问被拒绝",body[:400],re.I):return None
    return body[:600] if len(body)>=80 else None

def read_page(item,deadline,gate,https,url_parser):
    p=url_parser(item["url"])
    if not p or p.query or not p.path or p.path=="/" or "%" in p.path or any(x in (".","..") for x in p.path.split("/")):return None
    if re.search(r"/(?:login|logout|signout|signin|delete|remove|edit|admin|account|subscribe|vote|like|comment)(?:/|$)",p.path,re.I):return None
    host=p.hostname
    if not gate.reserve(host,10):return None
    try:
        robots,kind=https("https://"+host+"/robots.txt",48_000,deadline,"text/plain")
        if kind!="text/plain" or not robots_allowed(robots,item["url"]):
            gate.pause(host,86400)
            return None
        if time.monotonic()>=deadline-1:return None
        raw,kind=https(item["url"],384_000,deadline,"text/html")
        if kind!="text/html":return None
        body=extract(raw)
        if not body:gate.pause(host,120)
        return body
    except Exception as e:
        code=getattr(e,"status",getattr(e,"code",0))
        gate.pause(host,max(retry_seconds(e),3600 if code in (401,403,429) else 120))
        return None

def execute(query,read_article,deadline,gate,discover,https,url_parser):
    # An identical concurrent request shares its result. No completed-result
    # cache or background fetch is retained.
    k=(str(gate.path),query,read_article)
    with _guard:
        task=_active.get(k)
        leader=task is None
        if leader:
            if not _search_slots.acquire(blocking=False):raise RuntimeError("search busy")
            task=futures.Future();_active[k]=task
    if not leader:return task.result(timeout=max(.1,deadline-time.monotonic()))
    try:
        if not gate.reserve("mcp.exa.ai",2):raise RuntimeError("search cooldown")
        try:
            raw=discover()
        except Exception as e:
            code=getattr(e,"status",getattr(e,"code",0))
            gate.pause("mcp.exa.ai",max(retry_seconds(e),3600 if code in (401,403,429) else 60))
            raise
        items,count=rank(query,raw,url_parser)
        if read_article and time.monotonic()<deadline-2:
            pending={};hosts=set()
            for item in items:
                p=url_parser(item["url"])
                if not p or p.hostname in hosts or p.query or p.path in ("","/") or "%" in p.path:continue
                if not _slots.acquire(blocking=False):break
                try:
                    f=_pool.submit(read_page,item,deadline,gate,https,url_parser)
                    f.add_done_callback(lambda _: _slots.release())
                except:
                    _slots.release();raise
                hosts.add(p.hostname);pending[f]=item
                if len(pending)>=MAX_READS:break
            done,_=futures.wait(pending,timeout=max(0,deadline-time.monotonic()))
            for f in done:
                try:
                    body=f.result()
                    if body:pending[f]["article_excerpt"]=body
                except Exception:pass
        result=(items,count)
        task.set_result(result)
        return result
    except Exception as e:
        task.set_exception(e);raise
    finally:
        with _guard:
            _active.pop(k,None)
            _search_slots.release()
