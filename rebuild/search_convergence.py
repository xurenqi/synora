"""Local public-search convergence. No crawling, impersonation or persistent result cache."""
from __future__ import annotations
import concurrent.futures as futures
from html.parser import HTMLParser
from email.utils import parsedate_to_datetime
from datetime import date, datetime, timedelta, timezone
import hashlib
import re
import sqlite3
import threading
import time
import unicodedata
from . import exa_public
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

def calendar_date():
    # Explicit search calendar (UTC+8), not a guessed user's location.
    return datetime.now(timezone(timedelta(hours=8))).date()

def infer_days(text):
    if not isinstance(text,str):return None
    s=norm(text)
    if re.search(r"历史|当年|回顾|往年|historical|retrospective",s) and not re.search(r"最新|latest|current",s):return None
    if re.search(r"\b(?:19|20)\d{2}\b|(?:19|20)\d{2}年",s) and not re.search(r"最近|最新|近期|今天|目前|当前|现在|latest|recent|currently",s):return None
    if re.search(r"今天|今日|today|过去\s*24\s*小时",s):return 1
    if re.search(r"本周|这周|近[一1]周|最近[七7]天|this week|past week|last 7 days",s):return 7
    if re.search(r"今年|this year",s):return 365
    if re.search(r"最近|近期|最新|目前|当前|现在|热播|本月|这个月|\blatest\b|\brecent\b|\bcurrently\b|this month",s):return 30
    return None

def date_status(item,today,days):
    raw=item.get("published_or_updated")
    if not isinstance(raw,str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}(?:T[0-9:.]+Z)?",raw):return "unknown"
    try:d=date.fromisoformat(raw[:10])
    except ValueError:return "unknown"
    age=(today-d).days
    return "future" if age<0 else "recent" if age<days else "old"

# Conservative, local filtering: a commercial subject is not an ad.
_AD_LABEL=re.compile(r"^\s*(?:[\[【(（]\s*(?:广告|赞助内容|商业推广|推广广告|advertisement|sponsored(?: content)?|paid promotion)\s*[\]】)）]|(?:广告|赞助内容|商业推广|推广广告|advertisement|sponsored(?: content)?|paid promotion)\s*[:：|｜])",re.I)
_AD_CTA=re.compile(r"^\s*(?:立即(?:购买|下单|抢购|订阅|注册|领取优惠券|领取折扣)|点击(?:购买|下单|领取优惠券|领取折扣)|扫码(?:购买|下单|领取优惠券)|限时抢购|(?:buy|shop|order|subscribe|sign up)\s+now\b|(?:use|enter)\s+(?:our\s+)?(?:promo|coupon|discount)\s+code\b|claim\s+(?:your\s+)?(?:coupon|discount)\b|click\s+here\s+to\s+(?:buy|shop|subscribe)\b)",re.I)
_DISCLOSURE=re.compile(r"^\s*(?:本文(?:含有|包含)联盟营销链接|本文(?:可能)?含有推广链接|we may earn (?:a )?commission\b|this (?:article|page) contains affiliate links\b)",re.I)

def strip_promotion(text):
    """Remove explicit, standalone solicitation/disclosure fragments only.
    Preserve factual sentences, prices, reported speech and source attribution.
    """
    if not isinstance(text,str):return text
    parts=re.split(r"(?<=[。！？!?])\s*|(?<=\.)\s+|\n+",text)
    kept=[]
    for part in parts:
        part=part.strip()
        if not part:continue
        if _AD_CTA.match(part) or _DISCLOSURE.match(part):continue
        if _AD_LABEL.match(part):
            # A labelled promotion is not independent evidence.
            continue
        kept.append(part)
    return " ".join(kept)

def filter_result(item):
    if not isinstance(item,dict):return None
    title=item.get("title","")
    if isinstance(title,str) and _AD_LABEL.match(title):return None
    # Provider flags, when present, are more reliable than keyword guesses.
    if any(item.get(k) is True for k in ("is_ad","is_sponsored","sponsored")):return None
    result=dict(item)
    for field in ("excerpt","article_excerpt"):
        if isinstance(result.get(field),str):
            old=result[field]
            new=strip_promotion(old)
            if new:result[field]=new
            elif field=="article_excerpt":result.pop(field,None)
            elif old.strip():return None
    return result


def rank(query,raw,url_parser,*,today=None,days=None):
    q=terms(query); seen=set(); matches=[]; titles=set()
    for i,item in enumerate(raw[:CANDIDATES*(2 if days else 1)]):
        item=filter_result(item)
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
        entry=dict(item)
        if days:
            label=date_status(entry,today,days)
            entry["source_date_status"]=label
            if label!="unknown":entry["source_date_kind"]="reported_publication"
            if label=="recent":
                age=(today-date.fromisoformat(entry["published_or_updated"][:10])).days
                score+=1.5+.35*(1-age/days)
            elif label=="old":score-=.8
            elif label=="future":score-=1.2
        matches.append((score,i,entry))
    count=len(matches)
    if days:
        recent=[x for x in matches if x[2]["source_date_status"]=="recent"]
        if recent:matches=recent
        else:matches=[x for x in matches if x[2]["source_date_status"]!="future"]
    remaining=sorted(matches,key=lambda x:(-x[0],x[1])); out=[];hosts=set()
    while remaining and len(out)<MAX_FINAL:
        # Prefer source diversity, but do not discard results from one domain.
        index=max(range(len(remaining)),key=lambda j:remaining[j][0]-(.23 if key(remaining[j][2]["url"])[0] in hosts else 0))
        _,_,item=remaining.pop(index)
        hosts.add(key(item["url"])[0]);out.append(item)
    return out,count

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
    body=" ".join(strip_promotion(block) for block in p.blocks).strip()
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

def execute(query,read_article,deadline,gate,discover,https,url_parser,*,days=None,today=None,discover_recent=None,allow_retry=True):
    # An identical concurrent request shares its result. No completed-result
    # cache or background fetch is retained.
    today=today or calendar_date()
    k=(str(gate.path),query,read_article,days,today if days else None)
    with _guard:
        task=_active.get(k)
        leader=task is None
        if leader:
            if not _search_slots.acquire(blocking=False):raise RuntimeError("search busy")
            task=futures.Future();_active[k]=task
    if not leader:return task.result(timeout=max(.1,deadline-time.monotonic()))
    try:
        attempts=0
        def pause(e):
            code=getattr(e,"status",getattr(e,"code",0))
            gate.pause("mcp.exa.ai",max(retry_seconds(e),3600 if code in (401,403,429) else 60))
        def once(fn):
            nonlocal attempts
            if not gate.reserve("mcp.exa.ai",2):raise RuntimeError("search cooldown")
            attempts+=1
            return fn()
        started=time.monotonic()
        transport_retry=False
        try:
            raw=once(discover)
        except Exception as e:
            if attempts==0:raise
            wait=max(0,2.05-(time.monotonic()-started))
            if not allow_retry or not exa_public.retryable(e) or deadline-time.monotonic()<=wait+3:
                pause(e)
                raise
            if wait:time.sleep(wait)
            transport_retry=True
            try:raw=once(discover)
            except Exception as second:
                if attempts==2:pause(second)
                raise
        items,count=rank(query,raw,url_parser,today=today,days=days)
        retry_status="not_needed"
        if allow_retry and not transport_retry and days and not any(x.get("source_date_status")=="recent" for x in items) and discover_recent:
            retry_status="budget_or_cooldown"
            wait=max(0,2.05-(time.monotonic()-started))
            if deadline-time.monotonic()>wait+3:
                if wait:time.sleep(wait)
                try:
                    extra=once(discover_recent)
                    raw=[*raw[:CANDIDATES],*extra[:CANDIDATES]]
                    items,count=rank(query,raw,url_parser,today=today,days=days)
                    retry_status="completed"
                except Exception as e:
                    if attempts==2:pause(e)
                    retry_status="unavailable"
        meta={"search_attempts":attempts,"transport_retry":transport_retry}
        if days:
            meta.update({"as_of":today.isoformat(),"recency_days":days,
                  "refinement_status":retry_status,"event_date_status":"not_verified",
                  "freshness_status":"recent_source_dates" if any(x.get("source_date_status")=="recent" for x in items) else "unverified",
                  "freshness_note":"来源日期不等于事件发生日期；核对正文实际事件时间，不将旧闻或无日期资料称为最新；无法确认时明确说明。"})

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
                    if body:
                        body=strip_promotion(body)
                        if body:pending[f]["article_excerpt"]=body
                except Exception:pass
        result=(items,count,meta)
        task.set_result(result)
        return result
    except Exception as e:
        task.set_exception(e);raise
    finally:
        with _guard:
            _active.pop(k,None)
            _search_slots.release()
