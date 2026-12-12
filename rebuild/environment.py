"""Optional real outdoor weather context, never a physical sensor.

Only per-account preferences and explicitly supplied manual cities persist.
Automatic city, coordinates and weather cache are not linked to accounts.
No GPS, raw visitor IP, account or dialogue is sent to Open-Meteo.
"""
from __future__ import annotations
from collections import OrderedDict
from datetime import date,datetime,timedelta,timezone
from zoneinfo import ZoneInfo
import asyncio
from threading import Lock
import copy,json,math,os,re,time
from urllib.parse import urlencode,unquote
from urllib.request import build_opener,HTTPRedirectHandler,Request

VERSION="real-weather-v1"
SOURCE="weather_model"
NAME="现实环境（室外气象估算）"
TTL=1800
FAIL_TTL=300
MAX_CACHE=128
GUIDE=("环境数据仅为临时的城市级室外气象模型估算，不是用户室内温度、本人感官或当前位置事实。"
       "缺少数据时不猜测，不根据天气推断身份、所在地或行为；天气仅在自然相关时用于当前交流，"
       "不要将气象值、地点、自动定位结果或由此推测的用户偏好写入认知摘要、长期记忆、联想或训练反馈。"
       "历史模拟环境不是当前现实。")

def init(db):
    db.execute("""CREATE TABLE IF NOT EXISTS rebuild_environment_preferences(
        owner TEXT PRIMARY KEY, mode TEXT NOT NULL CHECK(mode IN ('off','auto','manual')),
        city TEXT NOT NULL,country TEXT NOT NULL)""")

def preferences(db,owner):
    row=db.execute("SELECT mode,city,country FROM rebuild_environment_preferences WHERE owner=?",(owner,)).fetchone()
    return dict(row) if row else {"mode":"auto","city":"","country":""}

def city_name(value):
    if not isinstance(value,str) or not 1<=len(value.strip())<=60:return None
    value=" ".join(value.strip().split())
    if not any(c.isalpha() for c in value) or not all(c.isalpha() or c in " -.'’" for c in value):
        return None
    return value

def save(db,owner,body):
    if not isinstance(body,dict) or set(body)!={"mode","city","country"} or body["mode"] not in ("off","auto","manual"):
        raise ValueError("invalid environment preference")
    mode=body["mode"];city="";country=""
    if mode=="manual":
        city=city_name(body["city"])
        country=body["country"]
        if not city or not isinstance(country,str) or not re.fullmatch("[A-Za-z]{2}",country):
            raise ValueError("city and ISO country required")
        country=country.upper()
    db.execute("""INSERT INTO rebuild_environment_preferences VALUES(?,?,?,?)
       ON CONFLICT(owner) DO UPDATE SET mode=excluded.mode,city=excluded.city,country=excluded.country""",
       (owner,mode,city,country))
    return preferences(db,owner)

def trusted_auto():
    # Only enable after verifying that the actual origin is isolated behind
    # Cloudflare and headers are populated/overwritten by its trusted edge.
    return os.environ.get("SYNORA_TRUST_CF_CITY")=="1"

def location(pref,headers=None,*,trust=None):
    if pref["mode"]=="manual":return (pref["city"],pref["country"])
    if pref["mode"]!="auto" or not (trusted_auto() if trust is None else trust):return None
    headers=headers or {}
    # The scoped edge rule strips client-provided location headers and sets
    # these only for mainland requests carrying the opt-in marker. Never
    # fall back to client-supplied CF-IPCity, IP addresses or coordinates.
    if headers.get("HTTP_X_SYNORA_ENV_AUTO")!="1":return None
    if headers.get("HTTP_X_SYNORA_COUNTRY")!="CN":return None
    value=headers.get("HTTP_X_SYNORA_CITY","")
    if not isinstance(value,str) or len(value)>240:return None
    city=city_name(unquote(value))
    return (city,"CN") if city else None

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*a,**kw):return None

def fetch(kind,params):
    endpoint={"geo":"https://geocoding-api.open-meteo.com/v1/search",
              "weather":"https://api.open-meteo.com/v1/forecast"}[kind]
    req=Request(endpoint+"?"+urlencode(params),headers={"Accept":"application/json","User-Agent":"Synora-Environment/1"})
    with build_opener(NoRedirect()).open(req,timeout=1.5) as result:
        data=result.read(65537)
    if len(data)>65536:raise ValueError("oversized weather response")
    value=json.loads(data)
    if not isinstance(value,dict):raise ValueError("invalid weather response")
    return value

_cache=OrderedDict()
_lock=Lock()
_network=Lock()

def cached(key,fn,now):
    # City-only cache. Bound concurrent misses; busy callers get unknown.
    with _lock:
        entry=_cache.get(key)
        if entry and entry[0]>now:
            _cache.move_to_end(key)
            return copy.deepcopy(entry[1])
    if not _network.acquire(blocking=False):return None
    try:
        with _lock:
            entry=_cache.get(key)
            if entry and entry[0]>now:return copy.deepcopy(entry[1])
        try:value=fn()
        except Exception:value=None  # Never log the URL, city or response.
        with _lock:
            _cache[key]=(now+(TTL if value is not None else FAIL_TTL),value)
            _cache.move_to_end(key)
            while len(_cache)>MAX_CACHE:_cache.popitem(last=False)
        return copy.deepcopy(value)
    finally:_network.release()

def number(value,lo,hi):
    if type(value) not in (float,int) or not math.isfinite(value) or not lo<=value<=hi:
        raise ValueError("invalid weather value")
    return value

def norm(value):
    return value.strip().casefold().removesuffix("市")

def geocode(city,country):
    data=fetch("geo",{"name":city,"countryCode":country,"count":5,
        "language":"zh" if re.search(r"[\u3400-\u9fff]",city) else "en"})
    rows=[]
    for p in data.get("results",[]):
        if not isinstance(p,dict) or p.get("country_code")!=country or not isinstance(p.get("name"),str):
            continue
        if norm(p["name"])!=norm(city) or not str(p.get("feature_code","")).startswith("PPL"):continue
        try:
            lat=round(number(p["latitude"],-90,90),1)
            lon=round(number(p["longitude"],-180,180),1)
        except (KeyError,ValueError):continue
        rows.append((lat,lon,p))
    if not rows:return None
    a,b,first=rows[0]
    conflicts=[p for x,y,p in rows[1:] if abs(x-a)>.2 or abs(y-b)>.2]
    # Match the existing public weather adapter: a clearly dominant major
    # administrative city may outrank same-named small settlements, but
    # genuinely ambiguous cities still require clarification.
    pop=first.get("population")
    dominant=(type(pop) in (int,float) and pop>=1000000
        and first.get("feature_code") in ("PPLC","PPLA")
        and all(p.get("feature_code")=="PPL"
            and (p.get("population") is None or
                 type(p.get("population")) in (int,float) and 0<=p["population"]<pop/100)
            for p in conflicts))
    if conflicts and not dominant:return None
    return a,b

def weather_code(code):
    if code==0:return "晴朗"
    if code in (1,2,3):return "多云"
    if code in (45,48):return "雾"
    if code in (51,53,55,56,57,61,63,65,66,67,80,81,82):return "下雨"
    if code in (71,73,75,77,85,86):return "下雪"
    if code in (95,96,99):return "雷雨"
    raise ValueError("unknown weather code")

def read_weather(coords,now):
    data=fetch("weather",{"latitude":coords[0],"longitude":coords[1],
        "current":"temperature_2m,relative_humidity_2m,weather_code,is_day,wind_speed_10m",
        "timeformat":"unixtime","timezone":"UTC","forecast_days":1})
    c=data["current"]
    ts=number(c["time"],now-7200,now+900)
    day=number(c["is_day"],0,1)
    if day not in (0,1):raise ValueError("invalid daylight")
    return {"天气":weather_code(number(c["weather_code"],0,99)),
        "室外温度(℃)":round(number(c["temperature_2m"],-90,65),1),
        "相对湿度(%)":round(number(c["relative_humidity_2m"],0,100)),
        "风速(km/h)":round(number(c["wind_speed_10m"],0,400),1),
        "时段":"白天" if day else "夜晚",
        "气象数据时间(UTC)":datetime.fromtimestamp(ts,timezone.utc).isoformat()}

def local_forecast(loc,now):
    """On-demand weather for a transient city allowed by account preferences."""
    unavailable={"source":"weather","status":"no_results","results":[]}
    if not loc:return unavailable
    city,country=loc
    coords=cached(("geo",norm(city),country),lambda:geocode(city,country),now)
    if not coords:return unavailable
    def read():
        data=fetch("weather",{"latitude":coords[0],"longitude":coords[1],
            "timezone":"auto","forecast_days":3,
            "daily":"weather_code,temperature_2m_max,temperature_2m_min,precipitation_probability_max"})
        tz=data["timezone"]
        if not isinstance(tz,str) or len(tz)>80:raise ValueError("invalid timezone")
        today=datetime.fromtimestamp(now,ZoneInfo(tz)).date()
        daily=data["daily"]
        rows=[]
        for i,day in enumerate(daily["time"][:3]):
            if date.fromisoformat(day)!=today+timedelta(days=i):
                raise ValueError("stale or nonconsecutive forecast")
            lo=number(daily["temperature_2m_min"][i],-90,65)
            hi=number(daily["temperature_2m_max"][i],-90,65)
            if hi<lo:raise ValueError("invalid range")
            pop=number(daily["precipitation_probability_max"][i],0,100)
            desc=weather_code(number(daily["weather_code"][i],0,99))
            rows.append(f"{day}：{desc}，{lo}～{hi}℃，最高降水概率{pop}%。")
        if len(rows)<2:raise ValueError("forecast incomplete")
        return {"timezone":tz,"days":rows}
    forecast=cached(("forecast",*coords,int(now//TTL)),read,now)
    if not forecast:return unavailable
    try:
        today=datetime.fromtimestamp(now,ZoneInfo(forecast["timezone"])).date().isoformat()
        if not forecast["days"][0].startswith(today):return unavailable
    except Exception:return unavailable
    return {"source":"weather","status":"selected",
        "retrieved_at":datetime.fromtimestamp(now,timezone.utc).isoformat(),
        "evidence_kind":"approximate_network_city_forecast",
        "results":[{"title":"粗略地区天气预报（Open-Meteo）","url":"https://open-meteo.com/",
            "excerpt":"按账号环境偏好查询粗略城市，可能与真实所在地不同。"+" ".join(forecast["days"])}]}


def scoped_weather_tool(tool,location_provider):
    """Resolve the local sentinel in this request, not global state."""
    description,invoke=tool
    description+=" 天气query可为本地（仅用户询问当地天气且未指定城市）；指定城市优先。本地无法取得可靠结果时请询问城市，不猜测。"
    async def scoped(args):
        if args.get("source")=="weather" and args.get("query")=="本地":
            return await asyncio.to_thread(local_forecast,location_provider(),time.time())
        return await invoke(args)
    return description,scoped


def sample(owner,now,*,pref=None,headers=None,trust=None):
    pref=pref or {"mode":"off","city":"","country":""}
    loc=location(pref,headers,trust=trust)
    p=None
    if loc:
        city,country=loc
        coords=cached(("geo",norm(city),country),lambda:geocode(city,country),now)
        if coords:
            p=cached(("weather",*coords),lambda:read_weather(coords,now),now)
            if p:
                stamp=datetime.fromisoformat(p["气象数据时间(UTC)"]).timestamp()
                if now-stamp>7200:p=None
    if p is None:
        p={"状态":"未开启" if pref["mode"]=="off" else "未知（未取得可靠城市级天气）"}
    return {"revision":0,"updated":now,"engine":VERSION,"blocks":[{
        "name":NAME,"source":SOURCE,"properties":p,"frequency":{},
        "body":"Open-Meteo · 城市级室外气象模型估算；不是室内温度或实际感官。"
    }]}

def available(state):
    return bool(state and any(b.get("source")==SOURCE and "室外温度(℃)" in b.get("properties",{})
                              for b in state.get("blocks",[])))

class Transient:
    """Short-lived per-instance observations; no location or durable history."""
    def __init__(self):
        self.lock=Lock();self.pending=OrderedDict();self.delivered=OrderedDict()
    def _get(self,table,key):
        now=time.monotonic()
        with self.lock:
            value=table.get(key)
            if value is not None and value[0]>now:return copy.deepcopy(value[1])
            table.pop(key,None)
        return None
    def _put(self,table,key,state):
        if not available(state):return
        now=time.monotonic()
        with self.lock:
            for k in list(table):
                if table[k][0]<=now:table.pop(k,None)
            table[key]=(now+TTL,copy.deepcopy(state));table.move_to_end(key)
            while len(table)>MAX_CACHE:table.popitem(last=False)
    def observe(self,owner,event,state):self._put(self.pending,(owner,event),state)
    def at(self,owner,event):return self._get(self.pending,(owner,event))
    def previous(self,owner):return self._get(self.delivered,owner)
    def mark(self,owner,state):self._put(self.delivered,owner,state)
    def clear(self,owner):
        with self.lock:
            for k in list(self.pending):
                if k[0]==owner:self.pending.pop(k,None)
            self.delivered.pop(owner,None)
