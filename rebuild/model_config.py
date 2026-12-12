"""Private owner model settings for the new instance."""
from __future__ import annotations
import json
import copy
import os
import tempfile
import threading
from pathlib import Path
from filelock import FileLock
from urllib.request import Request, build_opener
from synora.runtime import CompatibleProvider, NoRedirect, Reply


def dialogue_sampling(name, thinking="disabled"):
    if name!="DeepSeek":return {}
    if thinking not in ("enabled","disabled"):raise ValueError("invalid thinking mode")
    return {"temperature": 0.5, "thinking": thinking}


class KeyProvider(CompatibleProvider):
    def __init__(self,name,endpoint,model,key,thinking="disabled"):
        super().__init__(name,endpoint,model,"",max_tokens=4096 if name=="DeepSeek" and thinking=="enabled" else 2048,**dialogue_sampling(name,thinking))
        self._key=key

    @property
    def supports_live_reasoning(self):
        return type(self) is KeyProvider

    def _stream_key(self):
        return self._key

    def _complete(self,messages):
        payload=self._payload(messages)
        req=Request(self.endpoint,data=json.dumps(payload).encode(),headers={
            "Authorization":"Bearer "+self._key,"Content-Type":"application/json"},method="POST")
        with build_opener(NoRedirect()).open(req,timeout=self.timeout) as response:
            raw=response.read(8_000_001)
        if len(raw)>8_000_000:
            raise ValueError("provider response too large")
        result=json.loads(raw)
        return self._decode_reply(result)


class ModelConfig:
    NAMES=("DeepSeek","Qwen")

    def __init__(self,root,defaults,qwen_endpoint):
        self.root=Path(root)
        self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.path=self.root/"model-settings.json"
        self.defaults={p.name:p for p in defaults}
        self.qwen_endpoint=qwen_endpoint
        self.lock=threading.RLock()
        self.file_lock=FileLock(str(self.root/"model-settings.lock"), timeout=10, mode=0o600)
        self.data={}
        self._reload()

    def _reload(self):
        self.data={}
        if self.path.exists():
            if self.path.is_symlink() or self.path.stat().st_mode & 0o077:
                raise ValueError("model settings require a private regular file")
            self.data=json.loads(self.path.read_text(encoding="utf-8"))
            if not isinstance(self.data,dict):
                raise ValueError("invalid model settings")

    def _provider(self,name,row):
        if row.get("enabled") is not True:
            return None
        model,key=row.get("model"),row.get("key")
        if not isinstance(model,str) or not model.strip() or len(model)>128:
            raise ValueError("invalid model")
        thinking=row.get("thinking","disabled")
        native_mode=row.get("native_mode","independent")
        if name=="DeepSeek":
            dialogue_sampling(name,thinking)
            if native_mode not in ("independent","native"):
                raise ValueError("invalid DeepSeek invocation mode")
            if row.get("use_default") is True:
                original=self.defaults.get(name)
                if original is None or original.model!=model or not isinstance(original,CompatibleProvider):
                    raise ValueError("default model unavailable")
                provider=copy.copy(original)
                provider.thinking=thinking
                provider.native_mode=native_mode
                if native_mode=="native" and (not provider.supports_live_reasoning or provider.endpoint!="https://api.deepseek.com/chat/completions"):
                    raise ValueError("native mode requires the official DeepSeek adapter")
                provider.max_tokens=4096 if thinking=="enabled" else original.max_tokens
                return provider
        if not isinstance(key,str) or not 1<=len(key)<=8192 or any(c.isspace() or ord(c)<33 or ord(c)>126 for c in key):
            raise ValueError("invalid key")
        endpoint="https://api.deepseek.com/chat/completions" if name=="DeepSeek" else self.qwen_endpoint(row.get("endpoint",""))
        provider=KeyProvider(name,endpoint,model.strip(),key,thinking)
        if name=="DeepSeek":provider.native_mode=native_mode
        return provider

    def providers(self):
        with self.lock:
            self._reload()
            result=[]
            for name in self.NAMES:
                p=self._provider(name,self.data[name]) if name in self.data else self.defaults.get(name)
                if p is not None:
                    result.append(p)
            return result

    def view(self):
        with self.lock:
            active={p.name:p for p in self.providers()}
            return {name:{"enabled":name in active,"configured":name in active,
                "model":active[name].model if name in active else "",
                "endpoint":active[name].endpoint if name=="Qwen" and name in active else "",
                **({"thinking":getattr(active.get(name),"thinking",None) or "disabled",
                    "native_mode":getattr(active.get(name),"native_mode","independent")} if name=="DeepSeek" else {})} for name in self.NAMES}

    def update(self,body,chat):
        if not isinstance(body,dict) or body.get("provider") not in self.NAMES or type(body.get("enabled")) is not bool:
            raise ValueError("invalid settings")
        name=body["provider"]
        with self.lock, self.file_lock:
            self._reload()
            old=self.data.get(name,{})
            new={"enabled":False}
            if body["enabled"]:
                key=body.get("key","")
                if not isinstance(key,str):
                    raise ValueError("invalid key")
                key=key.strip() or old.get("key","")
                new={"enabled":True,"model":body.get("model"),"key":key}
                if name=="Qwen":
                    new["endpoint"]=body.get("endpoint")
                else:
                    new["thinking"]=body.get("thinking",old.get("thinking","disabled"))
                    new["native_mode"]=body.get("native_mode",old.get("native_mode","independent"))
                    if not key and (not old or old.get("use_default") is True):
                        original=self.defaults.get(name)
                        if original is not None and original.model==new["model"]:
                            new.pop("key")
                            new["use_default"]=True
                self._provider(name,new)
            candidate={**self.data,name:new}
            # Save only new instance owner settings. No inherited credentials.
            fd,tmp=tempfile.mkstemp(prefix=".model-settings-",dir=self.root)
            try:
                with os.fdopen(fd,"w",encoding="utf-8") as f:
                    json.dump(candidate,f,ensure_ascii=False)
                    f.flush()
                    os.fsync(f.fileno())
                os.replace(tmp,self.path)
            finally:
                Path(tmp).unlink(missing_ok=True)
            self.data=candidate
            chat.configure(self.providers())
            return self.view()
