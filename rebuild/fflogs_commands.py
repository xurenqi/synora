"""Deterministic public FF Logs commands; no model or cognitive dispatch.

Command convention inspired by HAAAAe1/qqbotff14 and AstrBot FFLogs.
Implementation uses the documented FF Logs public v2 GraphQL API and existing
Synora transport; no upstream bot source or credentials are included.
"""
from __future__ import annotations
import base64
import json
import math
import os
import re
import shlex
import tempfile
import time
from pathlib import Path
from urllib.parse import quote
from xml.sax.saxutils import escape
from filelock import FileLock, Timeout
from . import web_lookup as web
from .search_convergence import Gate, retry_seconds
from .cognition_format import keyword_similarity, KEYWORD_THRESHOLD

PREFIX=re.compile(r"^\s*([#/＃／]?)(?:fflogs|(?<=[#/＃／])logs)(?=\s|$)",re.I)
HELP="用法：#ff 或 #fflogs 服务器 角色名 [零式|绝本|极神|zone=编号]。国服角色名和服务器可交换顺序，服务器名支持简称和错字；国际服沿用 #fflogs 服务器 角色名 或 /fflogs 角色名 服务器，加 region=JP/NA/EU/OC/KR。带空格的角色名用双引号包住。"
REGIONS={"CN","JP","NA","EU","OC","KR"}
CONFIG="fflogs-client.json"
TOKEN_URL="https://www.fflogs.com/oauth/token"
QUERY_URL="https://www.fflogs.com/api/v2/client"

# Mainland China world names, from the public world directory (2026-12).
# https://ffxiv.consolegameswiki.com/wiki/Servers#Mainland_China
# No model call or extra upstream request is needed to resolve the command.
CN_WORLDS=(
    "拉诺西亚","幻影群岛","神意之地","萌芽池","红玉海","宇宙和音","沃仙曦染","晨曦王座",
    "潮风亭","神拳痕","白银乡","白金幻象","旅人栈桥","拂晓之间","龙巢神殿","梦羽宝境",
    "紫水栈桥","延夏","静语庄园","摩杜纳","海猫茶屋","柔风海湾","琥珀原",
    "水晶塔","银泪湖","太阳海岸","伊修加德","红茶川",
)

class WorldAmbiguity(ValueError):
    pass

def _world_matches(value):
    # A substring is a valid abbreviation, including a single unique letter.
    # For misspellings use the same local edit-distance scorer, with the
    # command as shared context and actual world-name evidence required.
    if value in CN_WORLDS:return [value]
    matches=[]
    for world in CN_WORLDS:
        similarity=keyword_similarity(value,world)
        short=value in world
        common=len(set(value)&set(world))
        if not short and not (len(value)>=2 and (similarity>=0.5 or common>=2)):continue
        score=1.0 if short else similarity
        matches.append((score,world))
    if not matches:return []
    best=max(score for score,_ in matches)
    return [world for score,world in matches if score==best]

def _cn_pair(server,name):
    left,right=_world_matches(server),_world_matches(name)
    # Do not decide by positional preference when both look like worlds.
    if (left and right) or len(left)>1 or len(right)>1:
        raise WorldAmbiguity()
    if left:return left[0],name
    if right:return right[0],server
    raise WorldAmbiguity()

def parse(text):
    m=PREFIX.match(text) if isinstance(text,str) else None
    if not m and isinstance(text,str) and len(text)<=240:
        # Fuzzy recognition requires an explicit command prefix, not prose.
        candidate=re.match(r"^\s*([#/＃／])([A-Za-z]{2,10})(?=\s|$)",text)
        if candidate and (candidate[2].lower()=="ff" or keyword_similarity(candidate[2],"fflogs")>=KEYWORD_THRESHOLD):m=candidate
    if not m:return None
    try:
        if "\n" in text.strip() or "\r" in text.strip() or len(text)>240:raise ValueError()
        args=shlex.split(text[m.end():])
        if not 2<=len(args)<=4:raise ValueError()
        server,name=args[:2] if m[1] in ("#","＃") else (args[1],args[0])
        if not re.fullmatch(r"[\w.'’·・ -]{1,48}",name) or not re.fullmatch(r"[\w.'’·・ -]{1,48}",server):raise ValueError()
        if not any(c.isalpha() for c in name) or not any(c.isalpha() for c in server):raise ValueError()
        region="CN";mode="高难";zones=();seen=set()
        for arg in args[2:]:
            if arg.lower().startswith("region=") and "region" not in seen:
                region=arg[7:].upper()
                if region not in REGIONS:raise ValueError()
                seen.add("region")
            elif "zone" not in seen:
                if arg=="零式":mode="零式"
                elif arg=="绝本":mode="绝本"
                elif arg=="极神":mode="极神";zones=()
                elif re.fullmatch(r"zone=[1-9]\d{0,5}",arg):
                    zones=(int(arg[5:]),);mode="指定区域"
                else:raise ValueError()
                seen.add("zone")
            else:raise ValueError()
        if region=="CN":server,name=_cn_pair(server,name)
        return {"name":name,"server":server,"region":region,"mode":mode,"zones":zones}
    except WorldAmbiguity:
        return {"error":"usage","world_ambiguous":True}
    except (ValueError,TypeError):
        return {"error":"usage"}

def _config_path(root):
    return Path(root)/CONFIG

def credentials(root):
    # Application-local credentials only. Never returned by a route or logged.
    cid=os.environ.get("SYNORA_FFLOGS_CLIENT_ID","")
    secret=os.environ.get("SYNORA_FFLOGS_CLIENT_SECRET","")
    if cid and secret:return cid,secret
    try:
        p=_config_path(root)
        if p.is_symlink() or p.stat().st_mode&0o077 or p.stat().st_size>4096:return None
        v=json.loads(p.read_text(encoding="utf-8"))
        cid=v.get("client_id");secret=v.get("client_secret")
        if _valid_credential(cid,secret):return cid,secret
    except (OSError,ValueError,TypeError,AttributeError):pass
    return None

def _valid_credential(cid,secret):
    return isinstance(cid,str) and re.fullmatch(r"[A-Za-z0-9._~+-]{1,256}",cid) and isinstance(secret,str) and re.fullmatch(r"[A-Za-z0-9._~+-]{8,256}",secret)

def configured(root):
    return {"configured":credentials(root) is not None}

def configure(root,body):
    if not isinstance(body,dict) or set(body)!={"client_id","client_secret"} or not _valid_credential(body["client_id"],body["client_secret"]):
        raise ValueError("invalid FF Logs application credentials")
    # Owner-only route; replace atomically in the existing private data dir.
    path=_config_path(root)
    with FileLock(str(path)+".lock",timeout=1,mode=0o600):
        fd,temp=tempfile.mkstemp(prefix=".fflogs-client-",dir=path.parent)
        try:
            with os.fdopen(fd,"w",encoding="utf-8") as f:
                os.fchmod(f.fileno(),0o600)
                json.dump(body,f);f.flush();os.fsync(f.fileno())
            os.replace(temp,path)
        finally:
            if os.path.exists(temp):os.unlink(temp)
    return {"configured":True}

def _number(v,limit):
    return v if type(v) in (int,float) and math.isfinite(v) and 0<=v<=limit else None

def _string(v,limit=80):
    return " ".join(v.split())[:limit] if isinstance(v,str) else ""

def project(character,zones):
    if character is None:return {"status":"not_found"}
    if not isinstance(character,dict) or type(character.get("hidden")) is not bool:
        return {"status":"invalid_response"}
    if character["hidden"]:return {"status":"hidden"}
    rows=[];missing=[]
    for i,zone in enumerate(zones):
        block=character.get("z"+str(i))
        if not isinstance(block,dict) or not isinstance(block.get("rankings"),list):
            missing.append(zone);continue
        for item in block["rankings"][:50]:
            if not isinstance(item,dict) or not isinstance(item.get("encounter"),dict):continue
            enc=item["encounter"]
            label=_string(enc.get("name"))
            if not label:continue
            pct=_number(item.get("rankPercent"),100)
            dps=_number(item.get("bestAmount"),1e9)
            kills=_number(item.get("totalKills",item.get("kills")),1000000)
            # A row with no measured ranking is not a zero parse.
            if (pct is None and dps is None and (kills is None or kills==0)) or (kills==0 and dps in (None,0)):continue
            rows.append({"zone":zone,"encounter":label,"job":_string(item.get("bestSpec") or item.get("spec"),24),
                         "percent":pct,"rdps":dps,"kills":kills})
    return {"status":"selected" if rows or not missing else "invalid_response",
            "name":_string(character.get("name"),48),"rows":rows[:60],"total_rows":len(rows),"missing_zones":missing}

def fetch(root,command,*,api=None,creds=None,gate=None):
    """One OAuth exchange and one bounded GraphQL request. Fixed endpoint/fields."""
    api=api or web._api
    creds=creds if creds is not None else credentials(root)
    if creds is None:return {"status":"not_configured"}
    gate=gate or Gate(root)
    host="www.fflogs.com"
    try:
        with FileLock(str(Path(root)/".fflogs-query.lock"),timeout=0,mode=0o600):
            if not gate.reserve(host,3):return {"status":"cooldown"}
            deadline=time.monotonic()+(45 if command["mode"] in PROFILE_MODES else 12)
            try:
                auth=base64.b64encode((creds[0]+":"+creds[1]).encode()).decode("ascii")
                token=api(TOKEN_URL,deadline,method="POST",
                          headers={"Authorization":"Basic "+auth,"Content-Type":"application/x-www-form-urlencoded"},
                          body=b"grant_type=client_credentials").get("access_token")
                if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]{8,4096}={0,2}",token):
                    return {"status":"auth_failed"}
                if command["mode"] in PROFILE_MODES:
                    def request(doc,variables=None):
                        return api(QUERY_URL,deadline,method="POST",headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"},body=json.dumps({"query":doc,"variables":variables or {}},ensure_ascii=False).encode())
                    return _profile_fetch(request,command,time.time())
                zones=command["zones"]
                fields=" ".join("z"+str(i)+":zoneRankings(metric:rdps,includePrivateLogs:false"+(",zoneID:"+str(z) if z is not None else "")+")" for i,z in enumerate(zones))
                doc="query PublicCharacter($name:String!,$server:String!,$region:String!){characterData{character(name:$name,serverSlug:$server,serverRegion:$region){name hidden "+fields+"}}}"
                data=api(QUERY_URL,deadline,method="POST",
                         headers={"Authorization":"Bearer "+token,"Content-Type":"application/json"},
                         body=json.dumps({"query":doc,"variables":{"name":command["name"],"server":command["server"],"region":command["region"].lower()}},ensure_ascii=False).encode())
                if data.get("errors"):return {"status":"api_error"}
                return project(((data.get("data") or {}).get("characterData") or {}).get("character"),zones)
            except web.PublicSourceError as exc:
                code=exc.status
                if code in (401,403,429):gate.pause(host,max(3600,retry_seconds(exc)))
                return {"status":"http_"+str(code) if 400<=code<=599 else "unavailable"}
            except TimeoutError:return {"status":"timeout"}
            except Exception:return {"status":"unavailable"}
    except Timeout:return {"status":"cooldown"}
    except Exception:return {"status":"unavailable"}

def _fmt(v,decimals=1):
    return "—" if v is None else f"{v:,.{decimals}f}"

def _color(v):
    if v is None:return "#8490a3"
    if v>=100:return "#d5a20a"
    if v>=99:return "#db5d9b"
    if v>=95:return "#e58b23"
    if v>=75:return "#9155c9"
    if v>=50:return "#387fc4"
    if v>=25:return "#398e56"
    return "#8490a3"

def _svg(rows,caption):
    height=76+52*len(rows)
    def t(x,y,v,size=16,color="#dce5f5",extra=""):
        return f'<text x="{x}" y="{y}" font-size="{size}" fill="{color}" {extra}>{escape(str(v))}</text>'
    parts=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 660 {height}">',
           f'<rect width="660" height="{height}" rx="16" fill="#182337"/>',
           t(22,30,caption[:65],19,"#eef4ff",'font-weight="bold"'),t(22,54,"公开战绩 · 区域 / 职业 · 最佳百分位 · rDPS",13,"#aabbd3")]
    for i,r in enumerate(rows):
        y=78+52*i;p=r["percent"];c=_color(p)
        parts.extend([t(22,y,_display_encounter(r["encounter"])[:32],15),t(22,y+20,("Zone "+str(r["zone"]) if r["zone"] is not None else "默认区域")+" · "+(_display_job(r["job"]) or "职业未知"),12,"#aabbd3"),
                      f'<rect x="335" y="{y-12}" width="190" height="8" rx="4" fill="#39465b"/>'])
        if p is not None:parts.append(f'<rect x="335" y="{y-12}" width="{190*p/100:.2f}" height="8" rx="4" fill="{c}"/>')
        parts.extend([t(535,y,_fmt(p),17,c,'font-weight="bold"'),t(335,y+20,"rDPS "+_fmt(r["rdps"],0)+" · 击杀 "+_fmt(r["kills"],0),12,"#aabbd3")])
    parts.append("</svg>")
    return "\n".join(parts)

def answer(command,result):
    status=result.get("status")
    prefix="FF Logs · 直接查询（0 次模型调用）\n"
    messages={"usage":HELP,"web_disabled":"请先打开联网开关，再发送 FF Logs 查询命令。",
              "not_configured":"管理员尚未配置 FF Logs V2 应用凭据。请在后台的 FF Logs 设置中填写官方 Client ID 与 Client Secret。",
              "hidden":"该角色的排名已隐藏，未查询或展示隐藏数据。","not_found":"未找到公开角色，请核对角色名和服务器。",
              "cooldown":"查询繁忙或处于限流冷却，请稍后再试。","timeout":"FF Logs API 请求超时。",
              "auth_failed":"FF Logs 授权失败，请联系管理员核对配置。","api_error":"FF Logs API 返回查询错误。",
              "invalid_response":"未获得可验证的排名响应。","unavailable":"FF Logs 查询不可用。"}
    if status=="usage" and command.get("world_ambiguous"):
        return prefix+"无法确定哪个是服务器名，请填写完整的服务器名称和角色名。\n"+HELP
    if status!="selected":return prefix+messages.get(status,"FF Logs 服务返回 "+status if isinstance(status,str) and re.fullmatch(r"http_[45]\d\d",status) else "查询未完成。")
    if result.get("profile"):return _profile_answer(command,result)
    name=result.get("name") or command["name"]
    url="https://cn.fflogs.com/character/"+command["region"]+"/"+quote(command["server"],safe="")+"/"+quote(command["name"],safe="")
    rows=result["rows"]
    out=prefix+f"{name} · {command['server']} ({command['region']})\n{command['mode']} · rDPS · FF Logs 公开 API\n"
    if not rows:out+="所选区域没有返回可展示的公开战绩。\n"
    if result["missing_zones"]:out+="未取得部分区域资料，结果不完整。\n"
    for r in rows[:24]:
        out+=f"{_display_encounter(r['encounter'])} · Z{r['zone'] or '默认'} · {_display_job(r['job']) or '—'} · 百分位 {_fmt(r['percent'])} · rDPS {_fmt(r['rdps'],0)} · 击杀 {_fmt(r['kills'],0)}\n"
    if result["total_rows"]>24:out+="仅展示前24条，请用 zone=编号 查看单一区域。\n"
    out+="原始角色页："+url
    for i in range(0,min(len(rows),24),8):
        out+="\n\n"+_svg(rows[i:i+8],name+" · "+command["mode"])
    return out

# Display names are local aliases, not inferred scores.
JOBS={
    "Paladin": "骑士",
    "Warrior": "战士",
    "DarkKnight": "暗黑骑士",
    "Gunbreaker": "绝枪战士",
    "WhiteMage": "白魔法师",
    "Scholar": "学者",
    "Astrologian": "占星术士",
    "Sage": "贤者",
    "Monk": "武僧",
    "Dragoon": "龙骑士",
    "Ninja": "忍者",
    "Samurai": "武士",
    "Reaper": "钐镰客",
    "Viper": "蝰蛇剑士",
    "Bard": "吟游诗人",
    "Machinist": "机工士",
    "Dancer": "舞者",
    "BlackMage": "黑魔法师",
    "Summoner": "召唤师",
    "RedMage": "赤魔法师",
    "Pictomancer": "绘灵法师",
    "BlueMage": "青魔法师",
}
BOSSES={"The Unending Coil of Bahamut":"绝巴哈","The Weapon's Refrain":"绝神兵","The Epic of Alexander":"绝亚历山大","Dragonsong's Reprise":"绝龙诗","The Omega Protocol":"绝欧米茄","Futures Rewritten":"绝伊甸","Dancing Mad":"绝狂乱"}
# Local presentation labels only; never change encounter identities or ranking selection.
# CN duty titles: https://actff1.web.sdo.com/20180525HeroList/index260105.html
# Additional Chinese game-data references: https://ff14.huijiwiki.com/wiki/迷宫挑战
ENCOUNTER_ZH={
    "Vamp Fatale": "致命美人",
    "Red Hot and Deep Blue": "极限兄弟",
    "The Tyrant": "霸王",
    "Lindwurm": "林德布鲁姆",
    "Lindwurm II": "林德布鲁姆 II",
    "Dancing Green": "中量级1",
    "Sugar Riot": "中量级2",
    "Brute Abombinator": "中量级3",
    "Howling Blade": "中量级4",
    "Black Cat": "轻量级1",
    "Honey B. Lovely": "轻量级2",
    "Brute Bomber": "轻量级3",
    "Wicked Thunder": "轻量级4",
    "Trinity Seeker": "求道之三位一体",
    "The Queen's Guard": "女王护卫",
    "Trinity Avowed": "誓约之三位一体",
    "The Queen": "天佑女王",
    "Dancing Mad": "妖星乱舞绝境战",
    "Futures Rewritten": "光暗未来绝境战（绝伊甸）",
    "The Unending Coil of Bahamut": "巴哈姆特绝境战",
    "The Weapon's Refrain": "究极神兵绝境战",
    "The Epic of Alexander": "亚历山大绝境战",
    "Dragonsong's Reprise": "幻想龙诗绝境战",
    "The Omega Protocol": "欧米茄绝境验证战",
    "Doomtrain": "格莱杨拉波尔歼殛战",
    "Enuo": "恩欧歼殛战",
    "Zelenia": "泽莲尼娅歼殛战",
    "Necron": "永远之暗悲惶歼灭战",
    "Guardian Arkveld": "护锁刃龙上位狩猎战",
    "Valigarmanda": "艳翼蛇鸟歼殛战",
    "Zoraal Ja": "佐拉加歼殛战",
    "Queen Eternal": "永恒女王忆想歼灭战",
}

def _display_encounter(name):
    return ENCOUNTER_ZH.get(name,BOSSES.get(name,name))

def _display_job(name):
    return JOBS.get(name.replace(" ",""),name) if name else ""

PROFILE_MODES={"高难","零式","绝本","极神"}
def _catalog(zones,mode):
    """Approximate current high-end content from FF Logs, not game unlock flags.
    Latest raid tier and latest extreme encounter; ultimates have no date cutoff."""
    result=[];seen=set()
    for z in sorted((v for v in zones if isinstance(v,dict) and type(v.get("id")) is int),key=lambda v:-v["id"]):
        if not isinstance(z,dict) or type(z.get("id")) is not int:continue
        name=_string(z.get("name"))
        diffs={_string(d.get("name")).lower():d.get("id") for d in (z.get("difficulties") or []) if isinstance(d,dict) and type(d.get("id")) is int}
        encs=z.get("encounters")
        if not isinstance(encs,list):continue
        if "ultimate" in diffs or "ultimate" in name.lower() or name in BOSSES:
            kind="绝本";diff=diffs.get("ultimate")
        elif "savage" in diffs and not re.search(r"criterion|dungeon|forked|tower|alliance|delubrum|chaotic|field operation",name,re.I):
            kind="零式";diff=diffs["savage"]
        elif "extreme" in name.lower() or any("extreme" in k for k in diffs):
            if re.search(r"unreal",name,re.I):continue
            kind="极神";diff=next((v for k,v in diffs.items() if "extreme" in k),None)
        else:continue
        if kind!="绝本" and z.get("frozen") is not False:continue
        if mode not in ("高难",kind):continue
        for e in encs:
            if not isinstance(e,dict) or type(e.get("id")) is not int or not _string(e.get("name")):continue
            key=(kind,e["id"])
            if key in seen:continue
            seen.add(key)
            result.append({"kind":kind,"zone":z["id"],"tier":name,"difficulty":diff,"id":e["id"],"encounter":_string(e["name"])})
    # Choose current tiers before reading character results: do not fall back
    # to older tiers simply because a character has not cleared the new one.
    latest_savage=max((e["zone"] for e in result if e["kind"]=="零式"),default=None)
    latest_extreme=max(((e["zone"],e["id"]) for e in result if e["kind"]=="极神"),default=None)
    result=[e for e in result if e["kind"]=="绝本" or
            (e["kind"]=="零式" and e["zone"]==latest_savage) or
            (e["kind"]=="极神" and (e["zone"],e["id"])==latest_extreme)]
    return sorted(result,key=lambda e:(("零式","绝本","极神").index(e["kind"]),-e["zone"],e["id"]))

def _fight_rows(block,entry):
    """One row per encounter, no time cutoff. Keep rDPS and Parse from the same rank."""
    base={**entry,"job":"","percent":None,"rdps":None,"kills":None,"state":"unknown"}
    if not isinstance(block,dict) or not isinstance(block.get("ranks"),list):return base
    ranks=block["ranks"]
    if not ranks:
        partial=type(block.get("totalKills")) is int and block["totalKills"]>0
        return {**base,"state":"unknown" if partial else "empty","kills":None if partial else 0}
    found={};unverified=False
    for r in ranks:
        if not isinstance(r,dict):unverified=True;continue
        report=r.get("report")
        report=report if isinstance(report,dict) else {}
        code=report.get("code")
        fight=report.get("fightID",r.get("fightID"))
        if r.get("banned") or r.get("exploit"):continue
        if not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9]{16}",code) or type(fight) is not int:
            unverified=True;continue
        p=_number(r.get("rankPercent"),100)
        d=_number(r.get("rDPS",r.get("amount")),1e9)
        job=_string(r.get("spec") or r.get("bestSpec"),24)
        if p is None or d is None:
            unverified=True;continue
        val={**base,"job":job,"percent":p,"rdps":d,"state":"ranked","source_zone":r.get("_source_zone",entry["zone"]),"source_id":r.get("_source_id",entry["id"])}
        key=(code,fight)
        if key not in found or (p,d)>(found[key]["percent"],found[key]["rdps"]):found[key]=val
    if not found:
        return {**base,"state":"unknown" if unverified else "empty","kills":None if unverified else 0}
    best=max(found.values(),key=lambda r:(r["percent"],r["rdps"]))
    total=block.get("totalKills",block.get("kills"))
    # If the API indicates more fights than the returned records, label the
    # observed count a lower bound. Duplicate uploads may still be distinct.
    best["kills"]=len(found)
    durations=[_number(r.get("duration"),86400000) for r in ranks if isinstance(r,dict) and not r.get("banned") and not r.get("exploit") and isinstance(r.get("report"),dict) and re.fullmatch(r"[A-Za-z0-9]{16}",str(r["report"].get("code",""))) and type(r["report"].get("fightID",r.get("fightID"))) is int]
    best["fastest"]=min((v for v in durations if v),default=None)
    best["partial"]=unverified or (type(total) is int and total>len(ranks))
    return best

def _ultimate_cutoff(now):
    from datetime import datetime,timezone
    dt=datetime.fromtimestamp(now,timezone.utc)
    try: cutoff=dt.replace(year=dt.year-2)
    except ValueError: cutoff=dt.replace(year=dt.year-2,day=28)
    return cutoff.timestamp()*1000

def _recent_rank(rank,cutoff,now):
    if not isinstance(rank,dict):return False
    report=rank.get("report")
    for v in (rank.get("startTime"),report.get("startTime") if isinstance(report,dict) else None):
        if type(v) in (int,float) and math.isfinite(v):
            if 1e9<=v<1e11:v*=1000
            if 1e12<=v<=now*1000+86400000:return cutoff<=v
    return False

def _profile_fetch(request,command,now):
    meta=request("query RaidCatalog { worldData { zones { id name frozen encounters { id name } difficulties { id name } } } }")
    zones=((meta.get("data") or {}).get("worldData") or {}).get("zones")
    if not isinstance(zones,list):return {"status":"invalid_response"}
    entries=_catalog(zones,command["mode"])
    if not entries:return {"status":"invalid_response"}
    variables={"name":command["name"],"server":command["server"],"region":command["region"].lower()}
    grouped={};missing=[];name=""
    # Keep categories in independent bounded batches so a trial/raid request does
    # not obscure another category; never treat missing response fields as empty.
    batches=[]
    for kind in ("零式","极神","绝本"):
        group=[e for e in entries if e["kind"]==kind]
        batches.extend(group[i:i+5] for i in range(0,len(group),5))
    for batch_index,batch in enumerate(batches):
        fields=" ".join("e"+str(i)+":encounterRankings(encounterID:"+str(e["id"])+",metric:rdps,partition:-1,includePrivateLogs:false,includeOtherPlayers:false,includeCombatantInfo:false"+(",difficulty:"+str(e["difficulty"]) if e["difficulty"] is not None else "")+")" for i,e in enumerate(batch))
        doc="query PublicCharacter($name:String!,$server:String!,$region:String!){characterData{character(name:$name,serverSlug:$server,serverRegion:$region){name hidden "+fields+"}}}"
        try:
            data=request(doc,variables) if batch_index<24 else {"errors":[{}]}
        except TimeoutError:
            data={"errors":[{}]}
        if data.get("errors"):
            missing.extend(e["id"] for e in batch)
            for e in batch:
                k=(e["kind"],e["encounter"].casefold()) if e["kind"]=="绝本" else (e["kind"],e["id"])
                grouped.setdefault(k,{"entry":e,"blocks":[],"incomplete":False})["incomplete"]=True
            continue
        c=((data.get("data") or {}).get("characterData") or {}).get("character")
        if c is None:return {"status":"not_found"}
        if not isinstance(c,dict) or type(c.get("hidden")) is not bool:return {"status":"invalid_response"}
        if c["hidden"]:return {"status":"hidden"}
        name=_string(c.get("name"),48)
        for i,e in enumerate(batch):
            k=(e["kind"],e["encounter"].casefold()) if e["kind"]=="绝本" else (e["kind"],e["id"])
            g=grouped.setdefault(k,{"entry":e,"blocks":[],"incomplete":False})
            block=c.get("e"+str(i))
            if isinstance(block,dict) and isinstance(block.get("ranks"),list):
                g["blocks"].append((block,e))
            else:
                g["incomplete"]=True
                missing.append(e["id"])
    rows=[]
    for g in grouped.values():
        ranks=[];incomplete=g["incomplete"];blocks=g["blocks"]
        for block,e in blocks:
            chunk=block["ranks"];ranks.extend({**v,"_source_zone":e["zone"],"_source_id":e["id"]} if isinstance(v,dict) else v for v in chunk)
            n=block.get("totalKills",block.get("kills"))
            incomplete=incomplete or (type(n) is int and n>len(chunk))
        row=_fight_rows({"ranks":ranks},g["entry"])
        if g["entry"]["kind"]=="绝本":
            cutoff=_ultimate_cutoff(now)
            # Unknown timestamps or incomplete history must not trigger hiding.
            valid=[r for r in ranks if isinstance(r,dict) and not r.get("banned") and not r.get("exploit")]
            row["old_only"]=bool(valid) and not incomplete and all(_recent_rank(r,0,now) and not _recent_rank(r,cutoff,now) for r in valid)
        if incomplete or not blocks:
            if row["state"]=="ranked":row["partial"]=True
            else:row.update(state="unknown",kills=None)
        rows.append(row)
    if not rows or not name:return {"status":"api_error"}
    expected=("零式","绝本","极神") if command["mode"]=="高难" else (command["mode"],)
    missing_sections=[k for k in expected if not any(r["kind"]==k for r in rows)]
    incomplete=any(r["state"]=="unknown" or r.get("partial") for r in rows)
    rows=[r for r in rows if r["state"]=="ranked" and (r.get("kills") or 0)>0]
    ult=[r for r in rows if r["kind"]=="绝本"]
    if len(ult)>1:
        keep=[r for r in ult if not (r["percent"]<25 and r.get("old_only") and not r.get("partial"))]
        rows=[r for r in rows if r["kind"]!="绝本" or r in keep]
    # Optional zone summaries are deliberately independent of the core clear data.
    # Limit enrichment to displayed rows and preserve them on API errors/timeouts.
    zone_stats={}
    for z in sorted({r["source_zone"] for r in rows},reverse=True)[:8]:
        doc="query PublicCharacter($name:String!,$server:String!,$region:String!){characterData{character(name:$name,serverSlug:$server,serverRegion:$region){hidden s:zoneRankings(zoneID:"+str(z)+",metric:rdps,partition:-1,includePrivateLogs:false)}}}"
        try:
            data=request(doc,variables)
        except (TimeoutError,web.PublicSourceError):
            break
        if data.get("errors"):continue
        char=((data.get("data") or {}).get("characterData") or {}).get("character")
        if not isinstance(char,dict) or char.get("hidden") is not False:continue
        summary=char.get("s")
        if not isinstance(summary,dict) or not isinstance(summary.get("rankings"),list):continue
        for stat in summary["rankings"]:
            if not isinstance(stat,dict) or not isinstance(stat.get("encounter"),dict):continue
            eid=stat["encounter"].get("id")
            if type(eid) is int:zone_stats[z,eid]=stat
    for row in rows:
        stat=zone_stats.get((row["source_zone"],row["source_id"]),{})
        star=stat.get("allStars")
        job=_string(stat.get("bestSpec") or stat.get("spec"),24)
        if isinstance(star,dict) and job==row["job"]:
            row["star_points"]=_number(star.get("points"),10000)
            row["star_rank"]=_number(star.get("rank"),100000000)
            row["star_percent"]=_number(star.get("rankPercent"),100)
    return {"status":"selected","profile":True,"name":name,"rows":rows,"total_rows":len(rows),"missing_zones":missing,"missing_sections":missing_sections,"incomplete":incomplete,"generated":now}

# Read-only, pre-sized public FF Logs raster assets. No network on the chat path.
ICON_CACHE=Path("/opt/synora-browser-worker/fflogs-icons")
PNG_SIGNATURE=b"\x89PNG\r\n\x1a\n"

def _cached_icon(kind,key):
    if kind=="boss":
        if type(key) is not int or not 1<=key<=999999:return ""
        name=f"boss-{key}.png"
    elif kind=="job":
        key=key.replace(" ","") if isinstance(key,str) else ""
        if key not in JOBS:return ""
        name=f"job-{key}.png"
    else:return ""
    try:
        path=ICON_CACHE/name
        if path.is_symlink() or not path.is_file():return ""
        with path.open("rb") as f:data=f.read(1201)
        if len(data)>1200 or len(data)<33 or not data.startswith(PNG_SIGNATURE) or data[12:16]!=b"IHDR":return ""
        w=int.from_bytes(data[16:20],"big");h=int.from_bytes(data[20:24],"big")
        if not 1<=w<=48 or not 1<=h<=48:return ""
        return "data:image/png;base64,"+base64.b64encode(data).decode("ascii")
    except OSError:return ""

def _profile_svg(command,result):
    rows=result["rows"]
    def text(x,y,v,size=17,fill="#dbe2ef",weight="normal",anchor="start"):
        return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(v))}</text>'
    def time_label(v):
        if v is None:return "—"
        minutes,seconds=divmod(int(v)//1000,60)
        return f"{minutes}:{seconds:02d}"
    groups=[(kind,[r for r in rows if r["kind"]==kind]) for kind in ("绝本","零式","极神")]
    groups=[(k,v) for k,v in groups if v]
    height=132+sum(38+58*len(v) for k,v in groups)+62
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 1024 {height}">',
         f'<rect width="1024" height="{height}" rx="18" fill="#090b10"/>',
         text(512,42,(result.get("name") or command["name"])+" · "+command["server"],27,"#f1f5f9","bold","middle"),
         text(512,67,"FF LOGS  /  RAID PROFILE  ·  "+command["region"],13,"#8996b0","normal","middle")]
    for x,v in ((70,"副本 / Boss"),(345,"职业"),(475,"Best"),(590,"rDPS"),(670,"Kills"),(780,"全明星积分"),(888,"全明星排名"),(1000,"最快击杀")):
        out.append(text(x,112,v,15,"#aebadd","bold","end" if x>=475 else "start"))
    y=128
    for kind,rs in groups:
        out.append(text(22,y+23,{"绝本":"绝境战","零式":"零式","极神":"极神"}[kind],15,"#8694ae","bold"))
        y+=38
        for i,r in enumerate(rs):
            yy=y+i*58
            if i%2==0:out.append(f'<rect x="10" y="{yy}" width="1004" height="54" rx="5" fill="#141a25"/>')
            accent=_color(r["percent"])
            badge={"绝本":"绝","零式":"零","极神":"极"}[kind]
            out.append(f'<rect x="22" y="{yy+8}" width="37" height="37" rx="7" fill="#283244"/>')
            portrait=_cached_icon("boss",r.get("id")) or _cached_icon("boss",r.get("source_id"))
            if portrait:out.append(f'<image x="22" y="{yy+8}" width="37" height="37" href="{portrait}"/>')
            else:out.append(text(40.5,yy+33,badge,19,accent,"bold","middle"))
            job_icon=_cached_icon("job",r["job"])
            if job_icon:out.append(f'<image x="319" y="{yy+15}" width="22" height="22" href="{job_icon}"/>')
            out.extend([text(70,yy+33,_display_encounter(r["encounter"])[:19],17,"#dbe2ef","bold"),
                text(345,yy+33,_display_job(r["job"]) or "—",15,"#b4c2dd"),
                text(475,yy+33,_fmt(r["percent"]),23,accent,"bold","end"),
                text(590,yy+33,_fmt(r["rdps"],0),17,"#c5d0f5","bold","end"),
                text(670,yy+33,("≥" if r.get("partial") else "")+str(r["kills"]),17,"#dbe2ef","bold","end"),
                text(780,yy+33,_fmt(r.get("star_points"),2),17,"#dbe2ef","bold","end"),
                text(888,yy+33,_fmt(r.get("star_rank"),0),17,_color(r.get("star_percent")),"bold","end"),
                text(1000,yy+33,time_label(r.get("fastest")),17,"#c5d0f5","bold","end")])
        y+=58*len(rs)
    out.append(text(22,y+23,"公开排名 · Best 与 rDPS 同场 · 全明星为对应历史区域与职业",13,"#8491aa"))
    out.append(text(22,y+43,"最新零式 / 极神 · 仅隐藏两年前灰色绝本（单项除外） · 0 模型 Token",12,"#8491aa"))
    out.append("</svg>")
    return "\n".join(out)

def _profile_answer(command,result):
    rows=result["rows"]
    name=result.get("name") or command["name"]
    url="https://cn.fflogs.com/character/"+command["region"]+"/"+quote(command["server"],safe="")+"/"+quote(command["name"],safe="")
    out="FF Logs · "+name+" · "+command["server"]+"（0 次模型调用）\n"
    out+="最新零式、最新极神和历史绝本；仅隐藏最佳 Parse 低于25且最近一次通关超过2年的绝本，唯一绝本不隐藏。全明星数据缺失时显示 —。\n"
    if result["missing_zones"] or result.get("missing_sections") or result.get("incomplete") or any(r.get("partial") for r in rows):out+="部分排名或目录未核实；≥ 为已取得的记录下限，不等同于所有实际击杀。\n"
    if result.get("missing_sections"):out+="未取得目录："+"、".join(result["missing_sections"])+"。\n"
    if not rows:out+="未取得符合当前高难筛选的公开通关排名。\n"
    out+="原始角色页："+url
    # Group before pagination so an absolute encounter never jumps behind a raid tier.
    ordered=[r for kind in ("绝本","零式","极神") for r in rows if r["kind"]==kind]
    for start in range(0,len(ordered),16):
        chunk=ordered[start:start+16]
        if start<48:out+="\n\n"+_profile_svg(command,{**result,"rows":chunk})
        else:
            for r in chunk:out+="\n"+r["kind"]+" · "+_display_encounter(r["encounter"])+" · "+(_fmt(r["percent"]) if r["state"]=="ranked" else "未核实" if r["state"]=="unknown" else "暂无记录")
    return out
