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
HELP="用法：#fflogs 服务器 角色名 [零式|绝本|zone=编号]；/fflogs 角色名 服务器 [零式|绝本|zone=编号]。国际服可加 region=JP/NA/EU/OC/KR。带空格的角色名用双引号包住。"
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
        region="CN";mode="零式";zones=SAVAGE;seen=set()
        for arg in args[2:]:
            if arg.lower().startswith("region=") and "region" not in seen:
                region=arg[7:].upper()
                if region not in REGIONS:raise ValueError()
                seen.add("region")
            elif "zone" not in seen:
                if arg=="零式":mode="零式";zones=SAVAGE
                elif arg=="绝本":mode="绝本";zones=ULTIMATE
                elif re.fullmatch(r"zone=[1-9]\d{0,5}",arg):
                    zones=(int(arg[5:]),);mode="指定区域"
                else:raise ValueError()
                seen.add("zone")
            else:raise ValueError()
        if region!="CN" and "zone" not in seen:
            # The international default is selected by FF Logs, not a CN tier.
            zones=(None,);mode="API 默认区域"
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
            deadline=time.monotonic()+12
            try:
                auth=base64.b64encode((creds[0]+":"+creds[1]).encode()).decode("ascii")
                token=api(TOKEN_URL,deadline,method="POST",
                          headers={"Authorization":"Basic "+auth,"Content-Type":"application/x-www-form-urlencoded"},
                          body=b"grant_type=client_credentials").get("access_token")
                if not isinstance(token,str) or not re.fullmatch(r"[A-Za-z0-9._~+/-]{8,4096}={0,2}",token):
                    return {"status":"auth_failed"}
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
