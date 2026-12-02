"""Run a local gateway over the already configured, normal Qwen role client."""
from __future__ import annotations
import argparse
import signal
import sys
import threading
from pathlib import Path
from urllib.parse import urlsplit
from .shared_model_gateway import start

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
        return response_for("review",payload)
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
