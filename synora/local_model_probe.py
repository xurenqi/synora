"""A deliberately narrow, local, one-shot provider bridge for an operator's experiment.

The credential-owning host supplies its own normal provider callable. No secret
or configuration value is loaded, returned, or copied by this bridge.
Linux peer credentials and a specific root-managed systemd unit identify the
approved local experiment. Not a general-purpose or public model endpoint.
"""
from __future__ import annotations
import json
import os
import re
import socket
import stat
import struct
import threading
import time
from pathlib import Path

MAX_INPUT=32768
MAX_RESPONSE=65536

def validate_request(data):
    if not isinstance(data,dict) or set(data)!={"messages","max_tokens","thinking","temperature","response_format"}:
        raise ValueError("invalid request")
    if type(data["max_tokens"]) is not int or not 1<=data["max_tokens"]<=256:
        raise ValueError("invalid output budget")
    if data["thinking"] is not False or data["temperature"]!=0.1 or data["response_format"]!={"type":"json_object"}:
        raise ValueError("only bounded structured non-thinking calls")
    msgs=data["messages"]
    if not isinstance(msgs,list) or not 1<=len(msgs)<=8 or any(
        not isinstance(m,dict) or set(m)!={"role","content"} or
        m["role"] not in ("system","user","assistant") or not isinstance(m["content"],str)
        for m in msgs):
        raise ValueError("invalid messages")
    if len(json.dumps(data,ensure_ascii=False,allow_nan=False).encode())>MAX_INPUT:
        raise ValueError("request too large")
    return data

def clean_response(result):
    if not isinstance(result,dict) or not isinstance(result.get("choices"),list) or len(result["choices"])!=1:
        raise ValueError("invalid model response")
    choice=result["choices"][0]
    if not isinstance(choice,dict) or choice.get("finish_reason")!="stop":
        raise ValueError("incomplete response")
    msg=choice.get("message")
    if not isinstance(msg,dict) or msg.get("tool_calls") or not isinstance(msg.get("content"),str):
        raise ValueError("invalid response message")
    if len(msg["content"].encode())>16384:
        raise ValueError("response too large")
    # Only the provider's numeric usage fields, no arbitrary metadata or errors.
    usage=result.get("usage") or {}
    if not isinstance(usage,dict):
        raise ValueError("invalid usage")
    known=("prompt_tokens","completion_tokens","total_tokens",
           "prompt_cache_hit_tokens","prompt_cache_miss_tokens")
    safe={k:usage[k] for k in known if type(usage.get(k)) is int and usage[k]>=0}
    return {"choices":[{"finish_reason":"stop","message":{"content":msg["content"]}}],"usage":safe}

def peer_allowed(conn,uid,unit):
    pid,actual,_=struct.unpack("3i",conn.getsockopt(socket.SOL_SOCKET,socket.SO_PEERCRED,12))
    if actual!=uid or pid<=1 or not re.fullmatch(r"synora-model-probe-[a-f0-9]{8}\.service",unit):
        return False
    try:
        lines=Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8").splitlines()
    except OSError:
        return False
    return any(line.split(":",2)[-1]=="/system.slice/"+unit for line in lines)

def _private_dir(path):
    info=path.lstat()
    if not stat.S_ISDIR(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077:
        raise PermissionError("private socket directory required")

def start_once(root,unit,complete,*,lifetime=300):
    """Start only with an explicit empty enable marker, consumed before binding.
    The host's existing HTTP service is unaffected by experiment failure.
    A restarted host cannot start the same probe again without a new marker.
    """
    root=Path(root)
    _private_dir(root)
    marker=root/"enable"
    info=marker.lstat()
    if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077 or info.st_nlink!=1 or info.st_size!=0:
        raise PermissionError("invalid enable marker")
    marker.unlink()
    if not re.fullmatch(r"synora-model-probe-[a-f0-9]{8}\.service",unit):
        raise ValueError("explicit probe unit required")
    path=root/"provider.sock"
    sock=socket.socket(socket.AF_UNIX,socket.SOCK_STREAM)
    try:
        sock.bind(str(path))
        os.chmod(path,0o600)
        sock.listen(2)
        sock.settimeout(1)
    except BaseException:
        sock.close()
        raise
    def loop():
        used=False
        deadline=time.monotonic()+lifetime
        try:
            while not used and time.monotonic()<deadline:
                try: conn,_=sock.accept()
                except socket.timeout: continue
                with conn:
                    conn.settimeout(30)
                    if not peer_allowed(conn,os.geteuid(),unit):continue
                    try:
                        with conn.makefile("rb") as f:
                            raw=f.readline(MAX_INPUT+2)
                        if not raw.endswith(b"\n") or len(raw)>MAX_INPUT+1:
                            raise ValueError("invalid frame")
                        data=validate_request(json.loads(raw))
                    except (ValueError,TypeError,OSError):
                        continue
                    # Consume the sole call before contacting the provider.
                    used=True
                    try:
                        result={"ok":True,"result":clean_response(complete(data))}
                    except Exception:
                        result={"ok":False,"error":"provider_result_unconfirmed"}
                    try:
                        conn.sendall(json.dumps(result,ensure_ascii=False).encode()+b"\n")
                    except OSError:
                        pass
        finally:
            sock.close()
            path.unlink(missing_ok=True)
    thread=threading.Thread(target=loop,name="synora-local-model-probe",daemon=True)
    thread.start()
    return thread

def call_once(path,request):
    data=json.dumps(validate_request(request),ensure_ascii=False,allow_nan=False).encode()
    with socket.socket(socket.AF_UNIX,socket.SOCK_STREAM) as conn:
        conn.settimeout(40)
        conn.connect(str(path))
        conn.sendall(data+b"\n")
        with conn.makefile("rb") as f:
            raw=f.readline(MAX_RESPONSE+2)
    if not raw.endswith(b"\n") or len(raw)>MAX_RESPONSE+1:
        raise ValueError("invalid or incomplete bridge response")
    result=json.loads(raw)
    if not isinstance(result,dict) or result.get("ok") is not True or set(result)!={"ok","result"}:
        raise RuntimeError("provider result unconfirmed")
    return clean_response(result["result"])
