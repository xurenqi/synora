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

PREFIX=re.compile(r"^\s*([#/＃／]?)(?:fflogs|(?<=[#/＃／])logs)(?=\s|$)",re.I)
HELP="用法：#fflogs 服务器 角色名 [零式|绝本|极神|zone=编号]；/fflogs 角色名 服务器 [零式|绝本|极神|zone=编号]。国际服可加 region=JP/NA/EU/OC/KR。带空格的角色名用双引号包住。"
# Explicit, version-labelled zone IDs from the public qqbotff14 README.
# They are historical choices, not a claim about the latest live tier.
SAVAGE=(73,68,62)
ULTIMATE=(76,65,59,53,45,43,32,30,23,19)
REGIONS={"CN","JP","NA","EU","OC","KR"}
CONFIG="fflogs-client.json"
TOKEN_URL="https://www.fflogs.com/oauth/token"
QUERY_URL="https://www.fflogs.com/api/v2/client"

def parse(text):
    m=PREFIX.match(text) if isinstance(text,str) else None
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
                if arg=="零式":mode="零式";zones=SAVAGE
                elif arg=="绝本":mode="绝本";zones=ULTIMATE
                elif arg=="极神":mode="极神";zones=()
                elif re.fullmatch(r"zone=[1-9]\d{0,5}",arg):
                    zones=(int(arg[5:]),);mode="指定区域"
                else:raise ValueError()
                seen.add("zone")
            else:raise ValueError()
        return {"name":name,"server":server,"region":region,"mode":mode,"zones":zones}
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
            deadline=time.monotonic()+(25 if command["mode"] in PROFILE_MODES else 12)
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
        parts.extend([t(22,y,r["encounter"][:32],15),t(22,y+20,("Zone "+str(r["zone"]) if r["zone"] is not None else "默认区域")+" · "+(r["job"] or "职业未知"),12,"#aabbd3"),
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
    if status!="selected":return prefix+messages.get(status,"FF Logs 服务返回 "+status if isinstance(status,str) and re.fullmatch(r"http_[45]\d\d",status) else "查询未完成。")
    if result.get("profile"):return _profile_answer(command,result)
    name=result.get("name") or command["name"]
    url="https://cn.fflogs.com/character/"+command["region"]+"/"+quote(command["server"],safe="")+"/"+quote(command["name"],safe="")
    rows=result["rows"]
    out=prefix+f"{name} · {command['server']} ({command['region']})\n{command['mode']} · rDPS · FF Logs 公开 API\n"
    if command["zones"]==SAVAGE:out+="范围：7.x 零式区域 73 / 68 / 62（非自动最新版本）。\n"
    if command["zones"]==ULTIMATE:out+="绝本按历史区域展示；不同版本记录不合并，避免重复计数。\n"
    if not rows:out+="所选区域没有返回可展示的公开战绩。\n"
    if result["missing_zones"]:out+="未取得部分区域资料，结果不完整。\n"
    for r in rows[:24]:
        out+=f"{r['encounter']} · Z{r['zone'] or '默认'} · {r['job'] or '—'} · 百分位 {_fmt(r['percent'])} · rDPS {_fmt(r['rdps'],0)} · 击杀 {_fmt(r['kills'],0)}\n"
    if result["total_rows"]>24:out+="仅展示前24条，请用 zone=编号 查看单一区域。\n"
    out+="原始角色页："+url
    for i in range(0,min(len(rows),24),8):
        out+="\n\n"+_svg(rows[i:i+8],name+" · "+command["mode"])
    return out

# Display names are local aliases, not inferred scores.
JOBS={"Paladin":"骑士","Warrior":"战士","DarkKnight":"暗黑骑士","Gunbreaker":"绝枪战士","WhiteMage":"白魔","Scholar":"学者","Astrologian":"占星","Sage":"贤者","Monk":"武僧","Dragoon":"龙骑","Ninja":"忍者","Samurai":"武士","Reaper":"钐镰客","Viper":"蝰蛇","Bard":"诗人","Machinist":"机工士","Dancer":"舞者","BlackMage":"黑魔","Summoner":"召唤","RedMage":"赤魔","Pictomancer":"绘灵"}
BOSSES={"The Unending Coil of Bahamut":"绝巴哈","The Weapon's Refrain":"绝神兵","The Epic of Alexander":"绝亚历山大","Dragonsong's Reprise":"绝龙诗","The Omega Protocol":"绝欧米茄","Futures Rewritten":"绝伊甸","Dancing Mad":"绝狂乱"}
PROFILE_MODES={"高难","零式","绝本","极神"}
def _two_years(now):
    from datetime import datetime,timezone
    dt=datetime.fromtimestamp(now,timezone.utc)
    try:return dt.replace(year=dt.year-2).timestamp()*1000
    except ValueError:return dt.replace(year=dt.year-2,day=28).timestamp()*1000

def _catalog(zones,mode):
    """Select from official catalog; no character-dependent tier selection.
    Catalog may lead the region's launch calendar; do not call that verified."""
    entries=[]
    for z in zones:
        if not isinstance(z,dict) or type(z.get("id")) is not int:continue
        name=_string(z.get("name"))
        encounters=z.get("encounters")
        if not isinstance(encounters,list):continue
        encs=[e for e in encounters if isinstance(e,dict) and type(e.get("id")) is int and _string(e.get("name"))]
        if not encs:continue
        diffs={_string(d.get("name")).lower():d.get("id") for d in z.get("difficulties",[]) if isinstance(d,dict) and type(d.get("id")) is int}
        # Main raid series, not criterion or other savage side content.
        if ("savage" in diffs and re.search(r"\b(?:aac|arcadion|pand[aæ]monium|eden|omega|alexander|raid)\b",name,re.I)
            and not re.search(r"criterion|dungeon|forked|tower|alliance",name,re.I)):
            entries.append(("零式",z["id"],name,diffs["savage"],encs))
        elif re.search(r"trials",name,re.I) and ("extreme" in name.lower() or any("extreme" in d for d in diffs)) and not re.search(r"unreal|legacy",name,re.I):
            entries.append(("极神",z["id"],name,next((v for k,v in diffs.items() if "extreme" in k),None),encs))
        elif "ultimate" in diffs or "ultimate" in name.lower() or name in BOSSES:
            entries.append(("绝本",z["id"],name,diffs.get("ultimate"),encs))
    result=[]
    for kind in ("零式","绝本","极神"):
        if mode not in ("高难",kind):continue
        group=[e for e in entries if e[0]==kind]
        if kind!="绝本":group=sorted(group,key=lambda e:e[1],reverse=True)[:1]
        else:group=sorted(group,key=lambda e:e[1],reverse=True)
        seen=set()
        for _,zone,name,diff,encs in group:
            if kind=="极神":encs=[max(encs,key=lambda e:e["id"])]
            for e in encs:
                if e["id"] in seen:continue
                seen.add(e["id"])
                result.append({"kind":kind,"zone":zone,"tier":name,"difficulty":diff,"id":e["id"],"encounter":_string(e["name"])})
    return result[:24]

def _fight_rows(block,entry,now):
    """One row per encounter. Only complete, dated, identifiable public ranks
    can contribute to two-year statistics. Never use the zone's all-time count."""
    base={**entry,"job":"","percent":None,"rdps":None,"kills":None,"state":"unknown"}
    if not isinstance(block,dict) or not isinstance(block.get("ranks"),list):return base
    ranks=block["ranks"]
    if not ranks:
        partial=type(block.get("totalKills")) is int and block["totalKills"]>0
        return {**base,"state":"unknown" if partial else "empty","kills":None if partial else 0}
    cutoff=_two_years(now)
    found={};unverified=False
    for r in ranks:
        if not isinstance(r,dict):unverified=True;continue
        report=r.get("report")
        report=report if isinstance(report,dict) else {}
        code=report.get("code")
        fight=report.get("fightID",r.get("fightID"))
        if r.get("banned") or r.get("exploit"):continue
        report_start=report.get("startTime")
        fight_start=r.get("startTime")
        ts=None
        if _number(fight_start,now*1000) is not None:
            if fight_start>=1e12:ts=fight_start
            elif fight_start<=7*86400000 and _number(report_start,now*1000) is not None and report_start>=1e12:
                ts=report_start+fight_start
        if entry["kind"]=="绝本":
            if _number(ts,now*1000) is None or ts<1e12:
                unverified=True;continue
            if ts<cutoff:continue
        if not isinstance(code,str) or not re.fullmatch(r"[A-Za-z0-9]{16}",code) or type(fight) is not int:
            unverified=True;continue
        p=_number(r.get("rankPercent"),100)
        d=_number(r.get("rDPS",r.get("amount")),1e9)
        job=_string(r.get("spec") or r.get("bestSpec"),24)
        if p is None or d is None:
            unverified=True;continue
        val={**base,"job":job,"percent":p,"rdps":d,"state":"ranked"}
        key=(code,fight)
        if key not in found or (p,d)>(found[key]["percent"],found[key]["rdps"]):found[key]=val
    if not found:
        return {**base,"state":"unknown" if unverified else "empty","kills":None if unverified else 0}
    best=max(found.values(),key=lambda r:(r["percent"],r["rdps"]))
    total=block.get("totalKills",block.get("kills"))
    # If the API indicates more fights than the returned records, label the
    # observed count a lower bound. Duplicate uploads may still be distinct.
    best["kills"]=len(found)
    best["partial"]=unverified or (type(total) is int and total>len(ranks))
    return best

def _profile_fetch(request,command,now):
    meta=request("query RaidCatalog { worldData { zones { id name encounters { id name } difficulties { id name } } } }")
    zones=((meta.get("data") or {}).get("worldData") or {}).get("zones")
    if not isinstance(zones,list):return {"status":"invalid_response"}
    entries=_catalog(zones,command["mode"])
    if not entries:return {"status":"invalid_response"}
    variables={"name":command["name"],"server":command["server"],"region":command["region"].lower()}
    grouped={};missing=[];name=""
    # Small batches bound the response size. Limit explicit request count.
    for start in range(0,len(entries),5):
        batch=entries[start:start+5]
        fields=" ".join("e"+str(i)+":encounterRankings(encounterID:"+str(e["id"])+",metric:rdps,partition:-1,includePrivateLogs:false,includeOtherPlayers:false,includeCombatantInfo:false"+(",difficulty:"+str(e["difficulty"]) if e["difficulty"] is not None else "")+")" for i,e in enumerate(batch))
        doc="query PublicCharacter($name:String!,$server:String!,$region:String!){characterData{character(name:$name,serverSlug:$server,serverRegion:$region){name hidden "+fields+"}}}"
        data=request(doc,variables)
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
                g["blocks"].append(block)
            else:g["incomplete"]=True
    rows=[]
    for g in grouped.values():
        ranks=[];incomplete=g["incomplete"];blocks=g["blocks"]
        for block in blocks:
            chunk=block["ranks"];ranks.extend(chunk)
            n=block.get("totalKills",block.get("kills"))
            incomplete=incomplete or (type(n) is int and n>len(chunk))
        row=_fight_rows({"ranks":ranks},g["entry"],now)
        if incomplete or not blocks:
            if row["state"]=="ranked":row["partial"]=True
            else:row.update(state="unknown",kills=None)
        rows.append(row)
    if not rows or not name:return {"status":"api_error"}
    expected=("零式","绝本","极神") if command["mode"]=="高难" else (command["mode"],)
    missing_sections=[k for k in expected if not any(r["kind"]==k for r in rows)]
    return {"status":"selected","profile":True,"name":name,"rows":rows,"total_rows":len(rows),"missing_zones":missing,"missing_sections":missing_sections,"cutoff":_two_years(now),"generated":now}

def _profile_svg(command,result):
    from datetime import datetime,timezone
    rows=result["rows"]
    def text(x,y,v,size=15,fill="#243249",weight="normal",anchor="start"):
        return f'<text x="{x}" y="{y}" font-size="{size}" fill="{fill}" font-weight="{weight}" text-anchor="{anchor}">{escape(str(v))}</text>'
    groups=[(kind,[r for r in rows if r["kind"]==kind]) for kind in ("零式","绝本","极神")]
    groups=[(k,v) for k,v in groups if v]
    height=144+sum(64+44*len(v) for k,v in groups)+52
    out=[f'<svg xmlns="http://www.w3.org/2000/svg" viewBox="0 0 680 {height}">',
         f'<rect width="680" height="{height}" rx="24" fill="#f3f5fa"/>',
         '<rect x="18" y="18" width="644" height="105" rx="16" fill="#ffffff"/>',
         '<rect x="36" y="36" width="54" height="54" rx="14" fill="#e6ebf6"/>',
         text(63,70,"FF",22,"#526789","bold","middle"),
         text(108,59,(result.get("name") or command["name"])[:28],27,"#1e293b","bold"),
         text(108,85,command["server"]+" · "+command["region"],16,"#65748b"),
         text(642,44,"RAID PROFILE",11,"#77869c","bold","end"),
         text(642,104,"FF LOGS  /  rDPS",12,"#65748b","normal","end")]
    y=140
    for kind,rs in groups:
        h=60+44*len(rs)
        out.append(f'<rect x="18" y="{y}" width="644" height="{h}" rx="16" fill="#ffffff"/>')
        label={"零式":"零式 · "+rs[0]["tier"],"绝本":"绝境战 · 最近两年","极神":"极神 · 最新目录副本"}[kind]
        out.append(text(36,y+25,label[:34],18,"#1e293b","bold"))
        for x,v in ((36,"副本"),(260,"职业"),(430,"rDPS"),(544,"Parse"),(640,"击杀记录")):out.append(text(x,y+48,v,12,"#8290a4","normal","end" if x>=430 else "start"))
        for i,r in enumerate(rs):
            yy=y+67+i*44
            if i%2==0:out.append(f'<rect x="28" y="{yy-13}" width="624" height="40" rx="7" fill="#f7f9fc"/>')
            label=BOSSES.get(r["encounter"],r["encounter"])
            if kind=="零式" and "heavyweight" in r["tier"].lower():
                label={"Vamp Fatale":"M9S","Red Hot and Deep Blue":"M10S","The Tyrant":"M11S","Lindwurm":"M12S P1","Lindwurm II":"M12S P2"}.get(label,label)
            out.extend([text(36,yy+11,label[:18],15,"#26364c","bold"),text(260,yy+11,JOBS.get(r["job"],r["job"]) or "—",14),
                text(430,yy+11,_fmt(r["rdps"],0),15,"#26364c","normal","end")])
            if r["state"]=="ranked":
                out.append(text(544,yy+11,_fmt(r["percent"]),21,_color(r["percent"]),"bold","end"))
                out.append(text(640,yy+11,("≥" if r.get("partial") else "")+str(r["kills"]),15,"#526178","normal","end"))
            else:out.append(text(640,yy+11,"暂无记录" if r["state"]=="empty" else "未核实",14,"#8190a3","normal","end"))
        y+=h+4
    out.append(text(36,y+19,"公开排名记录 · rDPS 与 Parse 来自同一场",13,"#64748b"))
    out.append(text(36,y+38,"绝本截止 "+datetime.fromtimestamp(result["cutoff"]/1000,timezone.utc).strftime("%Y-%m-%d")+" · 0 模型 Token",12,"#8793a6"))
    out.append("</svg>")
    return "\n".join(out)

def _profile_answer(command,result):
    rows=result["rows"]
    name=result.get("name") or command["name"]
    url="https://cn.fflogs.com/character/"+command["region"]+"/"+quote(command["server"],safe="")+"/"+quote(command["name"],safe="")
    out="FF Logs · "+name+" · "+command["server"]+"（0 次模型调用）\n"
    out+="绝本仅计可核实的近两年公开排名记录；零式/极神按 FF Logs 当前目录选择，国服实际开放时间仍需核对。\n"
    if result["missing_zones"] or result.get("missing_sections") or any(r["state"]=="unknown" or r.get("partial") for r in rows):out+="部分排名、目录或日期未核实；≥ 为已取得的记录下限，不等同于所有实际击杀。\n"
    if result.get("missing_sections"):out+="未取得目录："+"、".join(result["missing_sections"])+"。\n"
    out+="原始角色页："+url+"\n\n"+_profile_svg(command,result)
    return out
