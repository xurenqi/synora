"""Fixed, opt-in public data adapters. No arbitrary URLs, GraphQL, or credentials from the model."""
import base64
import json
import re
from urllib.parse import quote, urlencode

def wikipedia(q,deadline,api,item):
    host="zh.wikipedia.org" if re.search(r"[\u3400-\u9fff]",q) else "en.wikipedia.org"
    data=api("https://"+host+"/w/rest.php/v1/search/page?"+urlencode({"q":q,"limit":4}),deadline)
    return [item(x.get("title"),"https://"+host+"/wiki/"+quote(str(x.get("key","")),safe=""),x.get("excerpt") or x.get("description"))
            for x in data.get("pages",[])[:4] if isinstance(x,dict) and x.get("key")]

def weather(q,deadline,api,item):
    # Optional explicit ISO country code disambiguates public city searches.
    name,sep,country=q.rpartition(",")
    params={"name":q,"count":3,"language":"zh" if re.search(r"[\u3400-\u9fff]",q) else "en"}
    if sep and name.strip() and re.fullmatch(r"[A-Za-z]{2}",country.strip()):
        params.update(name=name.strip(),countryCode=country.strip().upper())
    data=api("https://geocoding-api.open-meteo.com/v1/search?"+urlencode(params),deadline)
    places=data.get("results",[])
    if not places: return []
    # Return candidate names instead of silently selecting an ambiguous city.
    first=places[0]
    def same_area(other):
        # Distinguish duplicate nearby geocoding records from genuinely separate places.
        if not first.get("country_code") or first.get("country_code")!=other.get("country_code"):
            return False
        try:
            import math
            a,b=math.radians(float(first["latitude"])),math.radians(float(other["latitude"]))
            delta=math.radians(float(first["longitude"])-float(other["longitude"]))
            h=math.sin((a-b)/2)**2+math.cos(a)*math.cos(b)*math.sin(delta/2)**2
            return 12742*math.asin(math.sqrt(min(1,max(0,h))))<=15
        except (KeyError,TypeError,ValueError):
            return False
    conflicts=[x for x in places[1:] if x.get("name")==first.get("name") and not same_area(x)]
    # For an unqualified major-city name, a clearly dominant administrative
    # centre is the ordinary city interpretation, not a same-named hamlet.
    # Other genuine city conflicts still require clarification.
    pop=first.get("population")
    dominant_city=(isinstance(pop,(int,float)) and pop>=1000000
        and first.get("feature_code") in ("PPLC","PPLA")
        and bool(first.get("country_code"))
        and all(x.get("country_code")==first.get("country_code")
            and x.get("feature_code")=="PPL"
            and (x.get("population") is None or
                 isinstance(x.get("population"),(int,float)) and x["population"]<pop/100)
            for x in conflicts))
    if conflicts and not dominant_city:
        names=[" / ".join(str(x.get(k,"")) for k in ("name","admin1","country") if x.get(k)) for x in places[:3]]
        return [item("城市名称存在歧义","https://open-meteo.com/","请确认所在地区："+ "；".join(names))]
    lat,lon=float(first["latitude"]),float(first["longitude"])
    if not (-90<=lat<=90 and -180<=lon<=180): return []
    params={"latitude":lat,"longitude":lon,"timezone":"auto","forecast_days":3,
            "current":"temperature_2m,relative_humidity_2m,weather_code,wind_speed_10m",
            "daily":"weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"}
    d=api("https://api.open-meteo.com/v1/forecast?"+urlencode(params),deadline)
    name=", ".join(str(first.get(k,"")) for k in ("name","admin1","country")).strip(", ")
    evidence={"timezone":d.get("timezone"),"current":d.get("current"),"current_units":d.get("current_units"),
              "daily":d.get("daily"),"daily_units":d.get("daily_units")}
    # Compact units explicitly; keep forecast timestamp and separate days.
    cur=evidence["current"] or {}; daily=evidence["daily"] or {}
    summary=f"Open-Meteo 模型预报，时区{d.get('timezone')}；{cur.get('time')} 温度{cur.get('temperature_2m')}°C，湿度{cur.get('relative_humidity_2m')}%，WMO天气码{cur.get('weather_code')}，风速{cur.get('wind_speed_10m')}km/h。"
    for i,day in enumerate(daily.get("time",[])[:3]):
        def v(k):
            seq=daily.get(k,[])
            return seq[i] if i<len(seq) else None
        summary+=f" {day} {v('temperature_2m_min')}–{v('temperature_2m_max')}°C，降水概率{v('precipitation_probability_max')}%，天气码{v('weather_code')}。"
    if not cur or not daily: return []
    return [item(name+" 天气（Open-Meteo）","https://open-meteo.com/",summary,cur.get("time"))]

def brave(q,deadline,api,item,providers,*,news=False):
    path="news" if news else "web"
    params={"q":q,"count":4,"safesearch":"strict"}
    if news: params["freshness"]="pw"
    data=api("https://api.search.brave.com/res/v1/"+path+"/search?"+urlencode(params),deadline,
             headers={"X-Subscription-Token":providers["brave_key"]})
    rows=data.get("results",[]) if news else data.get("web",{}).get("results",[])
    return [item(x.get("title"),x.get("url"),x.get("description"),x.get("page_age") or x.get("age"))
            for x in rows[:4] if isinstance(x,dict)]

def fflogs(q,deadline,api,item,providers):
    if not re.fullmatch(r"[A-Za-z0-9]{16}",q): return []
    auth=base64.b64encode((providers["fflogs_id"]+":"+providers["fflogs_secret"]).encode()).decode()
    token=api("https://www.fflogs.com/oauth/token",deadline,method="POST",
              headers={"Authorization":"Basic "+auth,"Content-Type":"application/x-www-form-urlencoded"},
              body=b"grant_type=client_credentials").get("access_token")
    if not isinstance(token,str) or not token: return []
    headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"}
    def report(fields):
        # Only fixed read-only GraphQL fields and one validated variable.
        doc="query PublicReport($code: String!) { reportData { report(code: $code) { "+fields+" } } }"
        data=api("https://www.fflogs.com/api/v2/client",deadline,method="POST",headers=headers,
                 body=json.dumps({"query":doc,"variables":{"code":q}}).encode())
        if data.get("errors"): return {}
        return ((data.get("data") or {}).get("reportData") or {}).get("report") or {}
    if report("visibility").get("visibility")!="public": return []
    data=report("visibility title startTime endTime fights { id name encounterID kill startTime endTime }")
    if data.get("visibility")!="public": return []
    fights=data.get("fights") or []
    summary=f"公开报告，战斗总数 {len(fights)}，以下最多8场首批记录；开始时间Unix毫秒 {data.get('startTime')}。"
    for f in fights[:8]:
        start,end=f.get("startTime"),f.get("endTime")
        secs=round((end-start)/1000,1) if isinstance(start,(int,float)) and isinstance(end,(int,float)) else None
        summary+=f" #{f.get('id')} {str(f.get('name',''))[:30]} {'击杀' if f.get('kill') is True else '未确认击杀'} {secs}秒；"
    return [item(data.get("title") or "FF Logs 公开报告","https://www.fflogs.com/reports/"+q,summary)]

def stocks(q,deadline,api,item,providers):
    if not re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9.:-]{0,19}",q): return []
    data=api("https://www.alphavantage.co/query?"+urlencode({"function":"GLOBAL_QUOTE","symbol":q,"apikey":providers["stocks_key"]}),deadline)
    row=data.get("Global Quote")
    if not isinstance(row,dict) or not row.get("05. price") or not row.get("07. latest trading day"): return []
    summary=f"Alpha Vantage 最近可用交易日报价（非保证实时），股票 {row.get('01. symbol')}，价格 {row.get('05. price')}，开盘 {row.get('02. open')}，最高 {row.get('03. high')}，最低 {row.get('04. low')}，涨跌幅 {row.get('10. change percent')}。"
    return [item("股票报价 "+q,"https://www.alphavantage.co/documentation/",summary,row.get("07. latest trading day"))]


# Public, on-demand entertainment lookups. No account collections or user data.
MEDIA_AGENT="Synora/1.0 (https://github.com/xurenqi/synora)"
def bangumi(q,deadline,api,item):
    data=api("https://api.bgm.tv/v0/search/subjects?limit=4",deadline,
             headers={"User-Agent":"xurenqi/Synora/1.0 (https://github.com/xurenqi/synora)","Content-Type":"application/json"},
             method="POST",body=json.dumps({"keyword":q,"sort":"match","filter":{"type":[1,2,3,4,6]}},ensure_ascii=False).encode())
    out=[]
    kinds={1:"书籍",2:"动画",3:"音乐",4:"游戏",6:"三次元"}
    for x in data.get("data",[])[:4]:
        if not isinstance(x,dict) or x.get("nsfw") is not False or type(x.get("id")) is not int or x["id"]<=0: continue
        rating=x.get("rating") or {}
        summary=f"Bangumi {kinds.get(x.get('type'),'作品')}；原名：{x.get('name') or '未知'}；播出/发行日期：{x.get('date') or '未知'}；评分：{rating.get('score','未知')}（{rating.get('total','未知')}人）；{str(x.get('summary') or '')[:240]}"
        out.append(item(x.get("name_cn") or x.get("name"),"https://bgm.tv/subject/"+str(x["id"]),summary,x.get("date")))
    return out

def xivapi(q,deadline,api,item):
    # Only a literal name, never user-supplied sheet/field/query expressions.
    if not re.fullmatch(r"[\w\s.'’\-·・]+",q) or len(q)>100: return []
    lang="ja" if re.search(r"[\u3040-\u30ff\u3400-\u9fff]",q) else "en"
    data=api("https://v2.xivapi.com/api/search?"+urlencode({
        "sheets":"Item,Action","query":'Name~"'+q+'"',"fields":"Name,Description","language":lang,"limit":4
    }),deadline)
    out=[]
    for x in data.get("results",[])[:4]:
        if not isinstance(x,dict) or x.get("sheet") not in ("Item","Action") or type(x.get("row_id")) is not int or x["row_id"]<0: continue
        fields=x.get("fields") or {}
        title=fields.get("Name")
        if not isinstance(title,str) or not title:continue
        sheet=x["sheet"];row=x["row_id"]
        summary=f"FF14 国际服数据；{'道具/装备' if sheet=='Item' else '技能'}；{lang} 名称：{title}；资料行 ID：{row}。"
        description=fields.get("Description")
        if isinstance(description,str):summary+=description[:260]
        out.append(item(title,"https://v2.xivapi.com/api/sheet/"+sheet+"/"+str(row)+"?language="+lang,summary))
    return out

def musicbrainz(q,deadline,api,item,providers):
    # Cross-worker, per-deployment limit. Refuse rather than queue or retry.
    import time
    from pathlib import Path
    from filelock import FileLock, Timeout
    root=providers.get("musicbrainz_rate_dir")
    if not root: raise RuntimeError("music lookup limiter not configured")
    stamp=Path(root)/".musicbrainz-last-request"
    try:
        with FileLock(str(stamp)+".lock",timeout=0,mode=0o600):
            now=time.monotonic()
            try:last=float(stamp.read_text())
            except FileNotFoundError:last=-1
            if last>=0 and 0<=now-last<1.1: raise RuntimeError("music lookup rate limited")
            # Store only timing metadata, not searches, before the request.
            stamp.write_text(str(now))
            literal=re.sub(r'([+\-!(){}\[\]^"~*?:\\/|&])',r'\\\1',q)
            data=api("https://musicbrainz.org/ws/2/recording?"+urlencode({"query":'recording:"'+literal+'"',"fmt":"json","limit":4}),
                     deadline,headers={"User-Agent":MEDIA_AGENT})
    except Timeout:raise RuntimeError("music lookup busy") from None
    out=[]
    for x in data.get("recordings",[])[:4]:
        if not isinstance(x,dict) or not isinstance(x.get("id"),str) or not re.fullmatch(r"[0-9a-f]{8}(?:-[0-9a-f]{4}){3}-[0-9a-f]{12}",x["id"]):continue
        title=x.get("title")
        if not isinstance(title,str) or not title:continue
        names=[]
        for credit in (x.get("artist-credit") or [])[:6]:
            if isinstance(credit,dict):names.append(str(credit.get("name") or (credit.get("artist") or {}).get("name") or "")+str(credit.get("joinphrase") or ""))
        release_names=[str(y.get("title")) for y in (x.get("releases") or [])[:3] if isinstance(y,dict) and y.get("title")]
        date=x.get("first-release-date")
        length=x.get("length")
        summary=f"MusicBrainz 录音条目；艺人：{''.join(names) or '未知'}；首次发行：{date or '未知'}；时长：{round(length/1000)}秒；" if isinstance(length,(int,float)) else f"MusicBrainz 录音条目；艺人：{''.join(names) or '未知'}；首次发行：{date or '未知'}；"
        if release_names:summary+="相关发行："+ " / ".join(release_names)
        out.append(item(title,"https://musicbrainz.org/recording/"+x["id"],summary,date))
    return out
