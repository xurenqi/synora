"""Optional operator-configured, read-only MCP adapter (Python SDK 1.x).

No model chooses endpoints, credentials or arbitrary tool names. A broken
optional configuration leaves the built-in memory capability available.
"""
from __future__ import annotations
import json
import logging
import re
from urllib.parse import urlsplit

NAME=re.compile(r"^[A-Za-z0-9_.-]{1,80}$")
TOKEN_ENV=re.compile(r"^SYNORA_MCP_TOKEN_[A-Z0-9_]+$")

async def _call(url, tool, headers, args):
    import httpx
    from mcp import ClientSession
    from mcp.client.streamable_http import streamable_http_client
    async with httpx.AsyncClient(headers=headers,timeout=8,follow_redirects=False,trust_env=False) as client:
        async with streamable_http_client(url,http_client=client) as (read,write,_):
            async with ClientSession(read,write) as session:
                await session.initialize()
                result=await session.call_tool(tool,arguments=args)
                if result.isError:
                    raise RuntimeError("MCP lookup failed")
                if result.structuredContent is not None:
                    return result.structuredContent
                return {"text":[item.text for item in result.content if item.type=="text"]}

def _tool(spec,env):
    alias=spec["alias"]
    url=spec["url"]
    tool=spec["tool"]
    description=spec["description"]
    params=spec["parameters"]
    parsed=urlsplit(url)
    if (not NAME.fullmatch(alias) or alias in ("memory_search","public_web_search") or not NAME.fullmatch(tool)
        or parsed.scheme!="https" or not parsed.hostname or parsed.username or parsed.password
        or parsed.query or parsed.fragment or not isinstance(description,str)
        or not 0<len(description)<=1000 or spec.get("read_only") is not True
        or not isinstance(params,dict) or len(params)>12):
        raise ValueError("invalid read-only MCP capability")
    for name,kind in params.items():
        if not NAME.fullmatch(name) or kind not in ("string","integer","number","boolean"):
            raise ValueError("invalid argument specification")
    headers={}
    token_env=spec.get("token_env")
    if token_env:
        if not TOKEN_ENV.fullmatch(token_env) or not env.get(token_env):
            raise ValueError("missing MCP credential")
        headers["Authorization"]="Bearer "+env[token_env]
    async def invoke(args):
        if set(args)-set(params):
            raise ValueError("unconfigured arguments")
        for name,value in args.items():
            expected=params[name]
            valid=(expected=="string" and isinstance(value,str) and len(value)<=300
                   or expected=="integer" and type(value) is int
                   or expected=="number" and type(value) in (int,float)
                   or expected=="boolean" and type(value) is bool)
            if not valid:
                raise ValueError("invalid argument type")
        return await _call(url,tool,headers,args)
    return alias,(description+"；参数："+json.dumps(params,ensure_ascii=False),invoke)

def configured_tools(env):
    try:
        data=json.loads(env.get("SYNORA_MCP_READONLY","[]"))
        if not isinstance(data,list) or len(data)>20:
            raise ValueError("invalid MCP configuration")
    except (ValueError,TypeError):
        logging.getLogger(__name__).warning("Optional MCP configuration ignored")
        return {}
    result={}
    for spec in data:
        try:
            alias,capability=_tool(spec,env)
            if alias not in result:
                result[alias]=capability
        except (ValueError,KeyError,TypeError,AttributeError):
            logging.getLogger(__name__).warning("Invalid optional MCP capability ignored")
    return result
