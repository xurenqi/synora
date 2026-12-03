"""Local, explicitly authorized shared API gateway. No credential discovery.

The credential-owning application supplies its existing provider callable.
Only the approved worker's systemd cgroup may call. The root-managed grant is
checked before every admission, and uncertain requests are never resent.
"""
from __future__ import annotations
from contextlib import closing
import hashlib
import json
import os
import re
import socket
import sqlite3
import stat
import struct
import threading
import time
from pathlib import Path
from .local_model_probe import clean_response, _private_dir

ENVELOPE_MODES=("synora_reply_v1:forced","synora_reply_v1:strict")
MAX_INPUT=65536
MAX_RESPONSE=65536
WORKER="synora-chat-worker.service"

def clean_gateway_response(result):
    safe=clean_response(result)
    details=(result.get("usage") or {}).get("prompt_tokens_details")
    if isinstance(details,dict) and type(details.get("cached_tokens")) is int and details["cached_tokens"]>=0:
        safe["usage"]["prompt_tokens_details"]={"cached_tokens":details["cached_tokens"]}
    return safe

def _encode(value):
    return json.dumps(value,ensure_ascii=False,sort_keys=True,allow_nan=False,separators=(",",":"))

def grant_active(path):
    try:
        path=Path(path)
        if not path.is_absolute():
            return False
        # A grant is revocable only if its entire parent chain cannot be
        # renamed or rewritten by the unprivileged worker.
        for parent in path.parents:
            info=parent.lstat()
            if not stat.S_ISDIR(info.st_mode) or info.st_uid!=0 or info.st_mode&0o022:
                return False
        s=path.lstat()
        return stat.S_ISREG(s.st_mode) and s.st_uid==0 and not s.st_mode&0o022 and s.st_nlink==1 and s.st_size==0
    except OSError:
        return False

def authorized_peer(conn,uid,unit=WORKER):
    if unit!=WORKER:
        return False
    try:
        pid,actual,_=struct.unpack("3i",conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
        if actual!=uid or pid<=1:return False
        lines=Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8").splitlines()
        return any(line.split(":",2)[-1]=="/system.slice/"+unit for line in lines)
    except (OSError,ValueError):
        return False

def validate(data,model):
    base={"id","model","messages","max_tokens","structured"}
    if not isinstance(data,dict) or set(data) not in (base,base|{"decision_envelope"}):
        raise ValueError("invalid gateway request")
    if not isinstance(data["id"],str) or not re.fullmatch("[a-f0-9]{32}",data["id"]):
        raise ValueError("invalid request ID")
    if data["model"]!=model or type(data["max_tokens"]) is not int or not 1<=data["max_tokens"]<=1024 or type(data["structured"]) is not bool:
        raise ValueError("invalid model or output budget")
    if "decision_envelope" in data and (data["decision_envelope"] not in ENVELOPE_MODES or data["structured"] is not False):
        raise ValueError("invalid decision envelope")
    msgs=data["messages"]
    if not isinstance(msgs,list) or not 1<=len(msgs)<=24 or any(
        not isinstance(m,dict) or set(m)!={"role","content"} or
        m["role"] not in ("system","user","assistant") or not isinstance(m["content"],str)
        for m in msgs):
        raise ValueError("invalid messages")
    if len(_encode(data).encode())>MAX_INPUT:raise ValueError("request too large")
    return data

class GatewayLedger:
    def __init__(self,root,model,complete,enabled,*,envelope_mode=None,envelope_complete=None):
        if (envelope_mode is None and envelope_complete is not None) or (envelope_mode is not None and (envelope_mode not in ENVELOPE_MODES or not callable(envelope_complete))):
            raise ValueError("explicit envelope capability required")
        self.envelope_mode,self.envelope_complete=envelope_mode,envelope_complete
        self.root=Path(root);_private_dir(self.root)
        self.model=model;self.complete=complete;self.enabled=enabled
        self.path=self.root/"receipts.db"
        try:
            fd=os.open(self.path,os.O_CREAT|os.O_EXCL|os.O_WRONLY|os.O_NOFOLLOW,0o600)
        except FileExistsError:pass
        else:os.close(fd)
        s=self.path.lstat()
        if not stat.S_ISREG(s.st_mode) or s.st_uid!=os.geteuid() or s.st_mode&0o077 or s.st_nlink!=1:
            raise PermissionError("private receipts required")
        with closing(self._connect()) as db, db:
            db.execute("""CREATE TABLE IF NOT EXISTS requests(
                id TEXT PRIMARY KEY, digest TEXT NOT NULL, state TEXT NOT NULL,
                result TEXT, created REAL NOT NULL)""")
    def _connect(self):
        # SQLite connection context commits; close explicitly via transaction helper.
        return sqlite3.connect(self.path,timeout=5)
    def handle(self,data):
        validate(data,self.model)
        mode=data.get("decision_envelope")
        if mode is not None and mode!=self.envelope_mode:
            raise PermissionError("envelope capability unavailable")
        if not self.enabled():raise PermissionError("gateway disabled")
        digest=hashlib.sha256(_encode(data).encode()).hexdigest()
        with closing(self._connect()) as db, db:
            db.execute("BEGIN IMMEDIATE")
            row=db.execute("SELECT digest,state,result FROM requests WHERE id=?",(data["id"],)).fetchone()
            if row:
                if row[0]!=digest:raise ValueError("request changed")
                if row[1]=="done":return json.loads(row[2])
                raise RuntimeError("request pending or uncertain")
            if not self.enabled():raise PermissionError("gateway disabled")
            db.execute("INSERT INTO requests VALUES(?,?,'pending',NULL,?)",(data["id"],digest,time.time()))
        payload={"messages":data["messages"],"max_tokens":data["max_tokens"],"thinking":False,"temperature":0.1}
        if data["structured"]:payload["response_format"]={"type":"json_object"}
        try:
            # Do not call after a revoked grant; admitted calls may finish in flight.
            if not self.enabled():raise PermissionError("gateway disabled")
            if mode is None:
                result=clean_gateway_response(self.complete(payload))
            else:
                from .decision_envelope import request_fields,decode_result
                payload.update(request_fields(strict=mode.endswith(":strict")))
                reply=decode_result(self.envelope_complete(payload))
                result={"text":reply.text,"usage":reply.usage,"remember":reply.remember,"decision_detail":reply.decision_detail}
                result=clean_envelope_response(result)
        except BaseException:
            with closing(self._connect()) as db,db:
                db.execute("UPDATE requests SET state='uncertain' WHERE id=? AND state='pending'",(data["id"],))
            raise
        with closing(self._connect()) as db,db:
            db.execute("UPDATE requests SET state='done',result=? WHERE id=? AND state='pending'",(_encode(result),data["id"]))
        return result

def start(root,model,complete,grant,*,peer=authorized_peer,envelope_mode=None,envelope_complete=None):
    import fcntl
    root=Path(root);_private_dir(root)
    ledger=GatewayLedger(root,model,complete,lambda:grant_active(grant),envelope_mode=envelope_mode,envelope_complete=envelope_complete)
    path=root/"provider.sock"
    # A held lock identifies the live gateway across crashes and restarts.
    lock=os.open(root/"listener.lock",os.O_CREAT|os.O_RDWR|os.O_NOFOLLOW,0o600)
    sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    try:
        info=os.fstat(lock)
        if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077 or info.st_nlink!=1:
            raise PermissionError("private listener lock required")
        fcntl.flock(lock,fcntl.LOCK_EX|fcntl.LOCK_NB)
        try: old=path.lstat()
        except FileNotFoundError: pass
        else:
            if not stat.S_ISSOCK(old.st_mode) or old.st_uid!=os.geteuid() or old.st_mode&0o077:
                raise PermissionError("unexpected socket path")
            path.unlink()
        sock.bind(str(path));os.chmod(path,0o600);sock.listen(4);sock.settimeout(1)
    except BaseException:
        sock.close();os.close(lock);raise
    stop=threading.Event()
    def loop():
        try:
            while not stop.is_set():
                try:conn,_=sock.accept()
                except socket.timeout:continue
                with conn:
                    conn.settimeout(3)
                    if not peer(conn,os.geteuid()) or not grant_active(grant):
                        continue
                    try:
                        with conn.makefile("rb") as f:raw=f.readline(MAX_INPUT+2)
                        if not raw.endswith(b"\n") or len(raw)>MAX_INPUT+1:raise ValueError("invalid frame")
                        data=json.loads(raw)
                        if data=={"status":True} and grant_active(grant):
                            result={"ok":True,"model":model}
                        elif (isinstance(data,dict) and set(data)=={"status","decision_envelope"} and data["status"] is True
                              and data["decision_envelope"] in ENVELOPE_MODES and data["decision_envelope"]==ledger.envelope_mode and grant_active(grant)):
                            result={"ok":True,"model":model,"decision_envelope":ledger.envelope_mode}
                        else:
                            result={"ok":True,"result":ledger.handle(data)}
                    except Exception:
                        result={"ok":False,"error":"gateway_request_not_completed"}
                    try:conn.sendall(_encode(result).encode()+b"\n")
                    except OSError:pass
        finally:
            try:
                sock.close();path.unlink(missing_ok=True)
            finally:
                os.close(lock)
    t=threading.Thread(target=loop,name="synora-shared-model",daemon=True);t.start()
    return stop,t

def probe(path,model,*,envelope=None):
    """Authorized, no-inference readiness check. Fail closed on a busy/dead listener."""
    if envelope is not None and envelope not in ENVELOPE_MODES:return False
    query={"status":True}
    expected={"ok":True,"model":model}
    if envelope is not None:query["decision_envelope"]=expected["decision_envelope"]=envelope
    try:
        with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
            conn.settimeout(1)
            conn.connect(str(path));conn.sendall(_encode(query).encode()+b"\n")
            with conn.makefile("rb") as f:raw=f.readline(1025)
        return len(raw)<=1024 and raw.endswith(b"\n") and json.loads(raw)==expected
    except (OSError,ValueError):
        return False

def request(path,data):
    validate(data,data["model"])
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
        conn.settimeout(45);conn.connect(str(path));conn.sendall(_encode(data).encode()+b"\n")
        with conn.makefile("rb") as f:raw=f.readline(MAX_RESPONSE+2)
    if not raw.endswith(b"\n") or len(raw)>MAX_RESPONSE+1:
        raise RuntimeError("gateway response unconfirmed")
    result=json.loads(raw)
    if not isinstance(result,dict) or set(result)!={"ok","result"} or result["ok"] is not True:
        raise RuntimeError("gateway response unconfirmed")
    if "decision_envelope" in data:return clean_envelope_response(result["result"])
    return clean_gateway_response(result["result"])

def clean_envelope_response(result):
    from .decision_envelope import _body,_usage
    if not isinstance(result,dict) or set(result)!={"text","usage","remember","decision_detail"}:
        raise ValueError("invalid envelope receipt")
    detail=result["decision_detail"]
    if detail not in ("yes","no","missing","invalid") or type(result["remember"]) is not bool or result["remember"]!=(detail=="yes"):
        raise ValueError("inconsistent envelope receipt")
    if not isinstance(result["text"],str) or _body(result["text"])!=result["text"] or not isinstance(result["usage"],dict):
        raise ValueError("invalid envelope body or usage")
    return {**result,"usage":_usage(result)}

class SharedGatewayProvider:
    """Trusted worker adapter; the runtime's durable ticket identifies the request."""
    def __init__(self,name,model,path,*,max_tokens=512,structured=False,decision_envelope=None):
        if not isinstance(name,str) or not name or len(name)>128 or not isinstance(model,str) or not re.fullmatch(r"[A-Za-z0-9._-]{1,128}",model):
            raise ValueError("explicit binding required")
        if type(max_tokens) is not int or not 1<=max_tokens<=1024 or type(structured) is not bool:
            raise ValueError("explicit output budget required")
        path=Path(path)
        if not path.is_absolute() or path.name!="provider.sock":
            raise ValueError("fixed local socket required")
        self.name,self.model,self.path=name,model,path
        self.endpoint="unix:"+str(path)
        self.max_tokens,self.structured=max_tokens,structured
        if decision_envelope is not None and decision_envelope not in ENVELOPE_MODES:raise ValueError("unsupported envelope capability")
        self.decision_envelope=decision_envelope

    def for_envelope(self,mode):
        if mode not in ENVELOPE_MODES or mode!=self.decision_envelope or self.structured:
            raise PermissionError("envelope capability not configured")
        provider=SharedGatewayProvider(self.name,self.model,self.path,max_tokens=self.max_tokens,decision_envelope=mode)
        provider.envelope_contract=mode
        return provider

    async def complete_once(self,messages,*,request_id):
        import asyncio
        from .runtime import Reply
        data={"id":request_id,"model":self.model,
              "messages":messages,"max_tokens":self.max_tokens,"structured":self.structured}
        if hasattr(self,"envelope_contract"):data["decision_envelope"]=self.envelope_contract
        result=await asyncio.to_thread(request,self.path,data)
        if "decision_envelope" in data:
            return Reply(result["text"],result["usage"],result["remember"],result["decision_detail"])
        return Reply(result["choices"][0]["message"]["content"],result["usage"])
