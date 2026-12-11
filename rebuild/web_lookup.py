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
from datetime import datetime, timezone, timedelta
from html import unescape
from . import public_data_adapters as adapters
from . import exa_public, search_convergence
from urllib.parse import quote, urlencode, urlsplit
from urllib.error import URLError
from urllib.robotparser import RobotFileParser

TOOL = "public_web_search"
DESCRIPTION = (
    "查询公开网页或官方公共数据，只读；选择本轮必要的最少关键词。"
    "参数 query（1至160字符），source 选择当前允许的来源，read_article=true/false；仅 auto 可选 recency_days=1/7/30/90/365，按用户明确的时间范围填写，历史或普通知识不填。"
    "auto 通用网页搜索（普通公开问题、新闻、动漫、游戏、视频等优先使用；read_article=true 时按需读取相关公开搜索结果的正文）；github 公开仓库；wikipedia 百科；news 新闻；weather 城市天气（query为城市名，可加英文逗号及两位国家代码，如 Singapore,SG）；fflogs 公开战斗报告（query仅16位报告代码）；stocks 股票最近可用报价（query仅股票代码）；bangumi 动漫及作品（仅作品名）；xivapi FF14国际服道具、装备、技能（仅已知英文或日文名称，勿编造翻译）；musicbrainz 歌曲录音、艺人及发行（仅曲名）；bilibili B站公开视频索引（只传准确BV号或必要搜索词；链接先提取BV号，不传跟踪参数；仅索引标题和摘要，不代表字幕或视频内容；不访问受限视频源）。"
    "禁止查询私人联系方式、账号凭据、违法危险操作、规避封禁或访问控制、未公开数据。"
    "不要发送账号身份、完整聊天或长期记忆，不要从历史猜测或复制隐私。"
)
AGENT = "SynoraPublicReader/1.0"
MAX_JSON = 384_000
MAX_HTML = 384_000
MAX_EVIDENCE = 3000
MAX_RESULTS = 4

def search_budget(source):
    return 28 if source=='weather' else 20 if source in ('auto','news') else 8

def failure_reason(error):
    # Fixed diagnostic labels only: never persist raw exception messages or headers.
    if isinstance(error,exa_public.SessionExpired):return 'session_expired'
    code=getattr(error,'status',getattr(error,'code',None))
    if type(code) is int and 400<=code<=599:return f'http_{code}'
    cause=error.reason if isinstance(error,URLError) else error
    if isinstance(cause,TimeoutError):return 'timeout'
    if isinstance(cause,socket.gaierror):return 'dns_error'
    if isinstance(cause,ssl.SSLError):return 'tls_error'
    if isinstance(error,RuntimeError) and str(error) in ('search busy','search cooldown'):
        return 'busy' if str(error)=='search busy' else 'cooldown'
    if isinstance(cause,(ConnectionError,OSError)):return 'connection_error'
    if isinstance(error,ValueError):return 'invalid_response'
    return 'tool_error'

def clean_query(args):
    if not isinstance(args, dict) or set(args)-{"query","source","read_article","recency_days"}:
        return None
    q=args.get("query")
    source=args.get("source","auto")
    read=args.get("read_article",False)
    if not isinstance(q,str) or source not in ("auto","github","wikipedia","news","weather","fflogs","stocks","bangumi","xivapi","musicbrainz","bilibili") or type(read) is not bool:
        return None
    q=" ".join(q.split())
    if not 1<=len(q)<=160 or re.search(r"https?://|[^\s@]+@[^\s@]+\.[^\s@]+|(?:\d[\s-]?){10,}|(?:^|\s)!|(?:api[_ -]?key|password|bearer|密码|密钥|验证码)\s*[:=：]|(?:sk|ghp|gho|github_pat)-?[A-Za-z0-9_]{18,}",q,re.I):
        return None
    if source=="bilibili":
        if re.fullmatch(r"BV[A-Za-z0-9]{10}",q): pass
        elif re.search(r"(?i)\bBV[A-Za-z0-9]+\b|\bsite:|\b(?:inurl|intitle):",q): return None
        read=False
    if source=="weather":
        # Tolerate common weather/date suffixes in a city query. The original
        # text has already passed the privacy filter; never infer a location.
        q=re.sub(r"\s*(?:天气预报|天气情况|天气|降水概率|降雨概率)(?:\s*(?:今天|明天|后天|今日|明日|后日))?$","",q).strip()
        if not q: return None
    if source=="weather" and (len(q)>60 or not re.fullmatch(r"[\w\s.,'-]+",q) or any(x.isdigit() for x in q)):
        return None
    if source=="fflogs" and not re.fullmatch(r"[A-Za-z0-9]{16}",q): return None
    if source=="stocks" and not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:-]{0,19}",q): return None
    result={"query":q,"source":source,"read_article":read}
    if "recency_days" in args:
        days=args["recency_days"]
        if source!="auto" or type(days) is not int or days not in (1,7,30,90,365):return None
        result["recency_days"]=days
    return result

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

class PublicSourceError(RuntimeError):
    def __init__(self,status,retry_after=None):
        super().__init__("public source unavailable")
        self.status=status
        self.headers={"Retry-After":retry_after}

def _read_response(conn, path, limit, *, deadline, accept, headers=None, method="GET", body=None):
    try:
        conn.request(method,path,body=body,headers={"User-Agent":AGENT,"Accept":accept,"Accept-Encoding":"identity",**(headers or {})})
        r=conn.getresponse()
        if r.status!=200:
            raise PublicSourceError(r.status,r.getheader("Retry-After"))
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

def _https(value,limit,deadline,accept,*,headers=None,method="GET",body=None):
    p=_url(value)
    if p is None: raise ValueError("invalid public URL")
    # Pin to the validated DNS answer; TLS still validates the original host.
    ips=_public_ips(p.hostname)
    timeout=min(3,max(.1,deadline-time.monotonic()))
    conn=http.client.HTTPSConnection(p.hostname,443,timeout=timeout,context=ssl.create_default_context())
    def connect_validated(addr,timeout,source_address=None):
        # Ordinary TCP address fallback, before TLS/HTTP. Only the original
        # DNS answers (all validated public) are eligible. No retry of TLS
        # failures, HTTP responses, site denials, or completed requests.
        candidates=ips[:2]
        last=None
        for i,ip in enumerate(candidates):
            left=deadline-time.monotonic()
            if left<=0:raise TimeoutError("connect deadline")
            budget=min(timeout,left,1.5 if i==0 and len(candidates)>1 else 3)
            try:return socket.create_connection((ip,443),budget,source_address)
            except OSError as exc:last=exc
        raise last
    conn._create_connection=connect_validated
    path=(p.path or "/")+("?" + p.query if p.query else "")
    return _read_response(conn,path,limit,deadline=deadline,accept=accept,headers=headers,method=method,body=body)

def _loopback_search(port,query,deadline):
    conn=http.client.HTTPConnection("127.0.0.1",port,timeout=min(4,max(.1,deadline-time.monotonic())))
    path="/search?"+urlencode({"q":query,"format":"json","safesearch":2})
    raw,kind=_read_response(conn,path,MAX_JSON,deadline=deadline,accept="application/json")
    if kind!="application/json": raise ValueError("expected JSON")
    return json.loads(raw)

def _api(value,deadline,**kwargs):
    raw,kind=_https(value,MAX_JSON,deadline,"application/json",**kwargs)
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

def _bilibili_index(q,deadline,port,providers):
    # Query the existing independent search index only. Bilibili's direct
    # origin returned 412; do not proxy, fetch, retry or route around denial.
    query="site:bilibili.com/video/ "+q
    exact=q if re.fullmatch(r"BV[A-Za-z0-9]{10}",q) else None
    if port is not None: raw=_searxng(port,query,deadline)
    elif providers.get("brave_key"): raw=adapters.brave(query,deadline,_api,_item,providers)
    elif providers.get("exa_mcp"):
        root=providers.get("local_search_rate_dir")
        gate=search_convergence.Gate(root) if root else None
        if gate and not gate.reserve("mcp.exa.ai",2):return []
        try:
            raw=exa_public.search(query,deadline,_item,_url,_text,read_article=False,candidate_limit=12,
                objective="Search existing public Bilibili video index entries only. Return titles and indexed descriptions, not live page reads or transcripts.")
        except Exception as e:
            if gate:gate.pause("mcp.exa.ai",max(search_convergence.retry_seconds(e),3600 if getattr(e,"code",0) in (401,403,429) else 60))
            raise
    else: return []
    out=[]
    for entry in raw:
        if not entry or not isinstance(entry,dict):continue
        p=_url(entry.get("url"))
        if not p or p.hostname not in ("www.bilibili.com","bilibili.com") or p.netloc!=p.hostname:continue
        m=re.fullmatch(r"/video/(BV[A-Za-z0-9]{10})/?",p.path)
        if not m or (exact and m.group(1)!=exact):continue
        row=_item(entry.get("title"),"https://www.bilibili.com/video/"+m.group(1)+"/",
                  entry.get("excerpt"),entry.get("published_or_updated"))
        if row and row["title"]:out.append(row)
        if exact and out:break
    return out[:MAX_RESULTS]

def _exa_search(q,request,deadline,providers,days,*,allow_retry=True):
    candidate_count=None
    freshness={}
    if providers.get("local_search_rate_dir"):
        gate=search_convergence.Gate(providers["local_search_rate_dir"])
        today=search_convergence.calendar_date()
        if days:
            earliest=today-timedelta(days=days-1)
            objective=("Find public relevant primary sources and verifiable facts. "
                       f"Prefer sources published from {earliest.isoformat()} through {today.isoformat()}, "
                       "and verify that the actual event or current status fits the requested time. "
                       "Exclude private personal information and unsafe or restricted content.")
            date_hint=f" {today.year}-{today.month:02d}"
            initial=q+date_hint if len(q)+len(date_hint)<=160 else q
            refinement_hint=f" after:{earliest.isoformat()} before:{(today+timedelta(days=1)).isoformat()}"
            refined=q+refinement_hint if len(q)+len(refinement_hint)<=160 else q
            discover=lambda:exa_public.search(initial,deadline,_item,_url,_text,candidate_limit=12,objective=objective)
            discover_recent=lambda:exa_public.search(refined,deadline,_item,_url,_text,candidate_limit=12,
                objective=objective+" Do not return old or undated sources as current. Prefer dated official announcements.")
        else:
            discover=lambda:exa_public.search(q,deadline,_item,_url,_text,candidate_limit=12)
            discover_recent=None
        raw,candidate_count,freshness=search_convergence.execute(q,request["read_article"],deadline,gate,
            discover,_https,_url,days=days,today=today,discover_recent=discover_recent if allow_retry else None,allow_retry=allow_retry)
        raw=[dict(item) for item in raw]
    else:
        raw=exa_public.search(q,deadline,_item,_url,_text,read_article=request["read_article"])
    return raw,candidate_count,freshness

def _weather_search(q,providers):
    # The primary API retains its 8-second deadline. One configured public
    # search fallback is permitted only for transport/service failures.
    attempts=[]
    started=time.monotonic()
    def record(source,status,reason=None):
        entry={"source":source,"status":status,"elapsed_ms":round((time.monotonic()-started)*1000)}
        if reason:entry["reason"]=reason
        attempts.append(entry)
    def failure():
        return {"source":attempts[-1]["source"],"status":"no_results" if attempts[-1].get("reason")=="no_results" else "unavailable",
                "reason":attempts[-1].get("reason"),"source_attempts":attempts,"results":[]}
    try:
        raw=adapters.weather(q,started+8,_api,_item)
        if any(raw):
            record("weather","selected")
            return raw,{},attempts,"weather"
        # Missing/ambiguous city data must not silently resolve to another city.
        record("weather","unavailable","no_results")
        return [],failure(),attempts,"weather"
    except Exception as exc:
        reason=failure_reason(exc)
        record("weather","unavailable",reason)
        transient=(reason in ("timeout","dns_error","connection_error","invalid_response","http_408","http_500","http_502","http_503","http_504"))
        if not transient or not providers.get("weather_fallback_exa") or (getattr(exc,"headers",None) or {}).get("Retry-After"):
            return [],failure(),attempts,"weather"
    started=time.monotonic()
    query=q+" 天气预报 今天 明天 后天"
    request={"query":query,"source":"auto","read_article":False,"recency_days":7}
    try:
        raw,count,meta=_exa_search(query,request,started+20,providers,7,allow_retry=False)
        raw=[v for v in (search_convergence.filter_result(x) for x in raw) if v]
        if not raw:
            record("exa","unavailable","no_results")
            return [],failure(),attempts,"exa"
        record("exa","selected")
        return raw,{"fallback_from":"weather","evidence_kind":"weather_web_search",
                    "evidence_note":"天气API不可用；以下为公开网页搜索资料，不是实时天气API结果。须核对城市、预报日期及来源，不将旧预报作为当前天气。",
                    **meta},attempts,"exa"
    except Exception as exc:
        record("exa","unavailable",failure_reason(exc))
        return [],failure(),attempts,"exa"


def search(args,*,port=None,hosts=frozenset(),providers=None):
    request=clean_query(args)
    if request is None: raise ValueError("invalid public query")
    q=request["query"]; source=request["source"]; providers=providers or {}
    deadline=time.monotonic()+search_budget(source)
    candidate_count=None
    freshness={}
    weather_attempts=None
    weather_source=None
    days=request.get("recency_days") or (search_convergence.infer_days(q) if source=="auto" else None)
    if source=="bilibili": raw=_bilibili_index(q,deadline,port,providers)
    elif source=="github": raw=_github(q,deadline)
    elif source=="wikipedia":
        raw=adapters.wikipedia(q,deadline,_api,_item)
    elif source=="weather":
        raw,freshness,weather_attempts,weather_source=_weather_search(q,providers)
        if not raw:return freshness
    elif source=="bangumi": raw=adapters.bangumi(q,deadline,_api,_item)
    elif source=="xivapi": raw=adapters.xivapi(q,deadline,_api,_item)
    elif source=="musicbrainz" and providers.get("musicbrainz_rate_dir"): raw=adapters.musicbrainz(q,deadline,_api,_item,providers)
    elif source=="fflogs" and providers.get("fflogs_id") and providers.get("fflogs_secret"):
        raw=adapters.fflogs(q,deadline,_api,_item,providers)
    elif source=="stocks" and providers.get("stocks_key"):
        raw=adapters.stocks(q,deadline,_api,_item,providers)
    elif source=="news" and providers.get("brave_key"):
        raw=adapters.brave(q,deadline,_api,_item,providers,news=True)
    elif source=="auto":
        # One configured alternative on empty or transient failure only.
        # Never switch sources to evade access denial, rate limits or cooldown.
        choices=[]
        if port is not None:choices.append("searxng")
        if providers.get("brave_key"):choices.append("brave")
        if providers.get("exa_mcp"):choices.append("exa")
        if not choices:return {"source":"public_web","status":"not_configured","results":[]}
        def run_provider(name,allow_retry):
            if name=="searxng":return _searxng(port,q,deadline),None,{}
            if name=="brave":return adapters.brave(q,deadline,_api,_item,providers),None,{}
            return _exa_search(q,request,deadline,providers,days,allow_retry=allow_retry)
        actual_source=choices[0]
        primary_error=None
        try:raw,candidate_count,freshness=run_provider(actual_source,True)
        except Exception as exc:
            if not exa_public.retryable(exc):raise
            primary_error=exc
            raw=[]
        if not any(raw) and len(choices)>1 and deadline-time.monotonic()>3:
            actual_source=choices[1]
            raw,candidate_count,freshness=run_provider(actual_source,False)
            freshness={**freshness,"fallback_from":choices[0]}
        elif primary_error is not None:raise primary_error
        if days and actual_source!="exa":
            today=search_convergence.calendar_date()
            raw,candidate_count=search_convergence.rank(q,raw,_url,today=today,days=days)
            freshness.update(as_of=today.isoformat(),recency_days=days,event_date_status="not_verified",
                freshness_status="recent_source_dates" if any(x.get("source_date_status")=="recent" for x in raw) else "unverified",
                freshness_note="来源日期不等于事件日期；无法核实时明确说明。")
    else: return {"source":"public_web","status":"not_configured","results":[]}
    seen=set();items=[]
    for item in raw:
        if source in ("auto","news"):
            item=search_convergence.filter_result(item)
        if not item or item["url"] in seen: continue
        seen.add(item["url"]); items.append(item)
        if len(items)>=MAX_RESULTS: break
    exa_used=source=="auto" and actual_source=="exa"
    if request["read_article"] and not exa_used and source in ("auto","news") and hosts and time.monotonic()<deadline-1:
        for item in items:
            if _url(item["url"]).hostname in hosts:
                body=_read_article(item,hosts,deadline)
                if body:
                    body=search_convergence.strip_promotion(body)
                    if body:item["article_excerpt"]=body
                break
    # Strict character budget, not a claim about tokenizer-specific token counts.
    result={"source":weather_source if source=="weather" else source if source!="auto" else actual_source,"retrieved_at":datetime.now(timezone.utc).isoformat(timespec="seconds"),"status":"selected" if items else "no_results","results":[]}
    if candidate_count is not None: result["unique_candidates"]=candidate_count
    result.update(freshness)
    if weather_attempts is not None:result["source_attempts"]=weather_attempts
    if source=="bilibili":
        result.update(evidence_kind="search_index_only",video_content_read=False,subtitle_read=False,
            evidence_note="仅公开搜索索引资料，非B站实时API、非字幕或视频内容；不得声称看过视频，不保证统计数字实时。")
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
    providers={k:env.get(v,"") for k,v in {
        "brave_key":"SYNORA_BRAVE_API_KEY","fflogs_id":"SYNORA_FFLOGS_CLIENT_ID",
        "fflogs_secret":"SYNORA_FFLOGS_CLIENT_SECRET","stocks_key":"SYNORA_ALPHA_VANTAGE_KEY"
    }.items()}
    if env.get("SYNORA_DATA_DIR"): providers["musicbrainz_rate_dir"]=env["SYNORA_DATA_DIR"]
    if env.get("SYNORA_EXA_MCP_ENABLED")=="1": providers["exa_mcp"]=True
    if env.get("SYNORA_LOCAL_SEARCH_ENABLED")=="1" and env.get("SYNORA_DATA_DIR"):
        providers["local_search_rate_dir"]=env["SYNORA_DATA_DIR"]
    requested=frozenset(x.strip() for x in env.get("SYNORA_WEB_SOURCES","github").split(","))
    if requested-{"github","wikipedia","auto","news","weather","fflogs","stocks","bangumi","xivapi","musicbrainz","bilibili"}: return {}
    available={"github","wikipedia","weather","bangumi","xivapi"}
    if providers.get("musicbrainz_rate_dir"): available.add("musicbrainz")
    if port is not None or providers["brave_key"] or providers.get("exa_mcp"): available.add("auto")
    if providers["brave_key"]: available.add("news")
    if providers["fflogs_id"] and providers["fflogs_secret"]: available.add("fflogs")
    if providers["stocks_key"]: available.add("stocks")
    # Bilibili index search inherits the existing explicitly enabled auto search.
    if "auto" in available and ("auto" in requested or "bilibili" in requested):
        available.add("bilibili")
        requested=requested|{"bilibili"}
    sources=requested & available
    if not sources: return {}
    providers["weather_fallback_exa"]="auto" in sources and bool(providers.get("exa_mcp"))
    modes="；当前仅允许 source="+"/".join(sorted(sources))+"；其他来源禁止选择。retrieved_at 是实际查询时刻，published_or_updated 是来源日期，不等于当前时刻。"
    async def invoke(args):
        request=clean_query(args)
        if request is None or request["source"] not in sources:
            return {"source":"public_web","status":"not_configured","results":[]}
        return await asyncio.to_thread(search,request,port=port,hosts=hosts,providers=providers)
    from . import direct_web
    return {TOOL:(DESCRIPTION+modes,invoke),**direct_web.configured(env)}
