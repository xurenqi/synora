"""Run a local gateway over the already configured, normal Qwen role client."""
from __future__ import annotations
import argparse
import json
import signal
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit
from .shared_model_gateway import start, clean_gateway_response

MODEL="qwen3.7-flash"

def client(public,response_for):
    def checked():
        meta=public().get("review",{})
        if meta.get("configured") is not True or meta.get("model")!=MODEL or meta.get("protocol")!="openai_chat":
            raise RuntimeError("existing Qwen configuration changed")
        endpoint=urlsplit(meta.get("base_url",""))
        if endpoint.scheme!="https" or endpoint.hostname!="dashscope.aliyuncs.com" or endpoint.username or endpoint.password:
            raise RuntimeError("unexpected Qwen endpoint")
        return meta
    checked()
    def call(payload):
        checked()
        if payload.get("thinking") is not False:
            raise ValueError("explicit non-thinking request required")
        request=dict(payload)
        # The existing role client disables Qwen thinking for JSON requests,
        # but not for ordinary text. Reuse that supported mode without altering
        # the old application's client, profile, or credentials.
        wrapped="response_format" not in request
        if wrapped:
            request["response_format"]={"type":"json_object"}
            request["messages"]=[{"role":"system","content":
                'Return the intended reply as a JSON object with exactly one string field "reply". '
                'The string is the entire natural-language reply; do not add analysis or other fields.'}]+[
                    dict(m) for m in payload["messages"]]
        elif request["response_format"]!={"type":"json_object"}:
            raise ValueError("unsupported structured response mode")
        result=clean_gateway_response(response_for("review",request))
        if wrapped:
            def unique_object(pairs):
                value={}
                for key,item in pairs:
                    if key in value:raise ValueError("duplicate reply field")
                    value[key]=item
                return value
            message=result["choices"][0]["message"]
            value=json.loads(message["content"],object_pairs_hook=unique_object)
            if not isinstance(value,dict) or set(value)!={"reply"} or not isinstance(value["reply"],str) or not value["reply"].strip() or len(value["reply"].encode("utf-8"))>12000:
                raise ValueError("invalid text reply envelope")
            message["content"]=value["reply"]
        # Preserve observed usage, including any provider-side budget overrun.
        # Never retry malformed/incomplete output inside this adapter.
        return result
    return call

def main():
    p=argparse.ArgumentParser()
    p.add_argument("--root",required=True)
    p.add_argument("--grant",required=True)
    p.add_argument("--existing-client-dir",required=True)
    args=p.parse_args()
    path=Path(args.existing_client_dir)
    if not path.is_absolute() or not path.is_dir():
        p.error("explicit existing client directory required")
    sys.path.insert(0,str(path))
    from model_role_settings import public
    from model_roles import response_for
    call=client(public,response_for)
    stop,thread=start(args.root,MODEL,call,args.grant)
    ending=threading.Event()
    for sig in (signal.SIGINT,signal.SIGTERM):
        signal.signal(sig,lambda *_:ending.set())
    try:
        while thread.is_alive() and not ending.wait(1):pass
    finally:
        stop.set();thread.join(35)
    if thread.is_alive():raise SystemExit(2)

if __name__=="__main__":main()
