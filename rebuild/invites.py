"""Owner-managed invite list; optional tightly scoped Cloudflare policy sync."""
from __future__ import annotations
import json
import os
import re
import tempfile
import time
from pathlib import Path
from urllib.request import Request, build_opener
from filelock import FileLock
from synora.runtime import NoRedirect

def email(value):
    if not isinstance(value,str): raise ValueError("invalid email")
    value=value.strip().casefold()
    if len(value)>254 or not re.fullmatch(r"[a-z0-9.!#$%&'*+/=?^_`{|}~-]+@[a-z0-9-]+(?:\.[a-z0-9-]+)+",value):
        raise ValueError("invalid email")
    return value

def atomic(path,data):
    fd,tmp=tempfile.mkstemp(prefix=".invite-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            json.dump(data,f,ensure_ascii=False);f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        Path(tmp).unlink(missing_ok=True)

def read(path,default):
    if not path.exists(): return default
    if path.is_symlink() or not path.is_file() or path.stat().st_mode & 0o077:
        raise ValueError("private invite configuration required")
    return json.loads(path.read_text(encoding="utf-8"))

class InviteList:
    def __init__(self,root,owner,initial=()):
        self.root=Path(root);self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.owner=email(owner);self.path=self.root/"guest-access.json"
        self.secret=self.root/"guest-access-cloudflare.json"
        self.target=self.root/"guest-access-target.json"
        self.lock=FileLock(str(self.root/"guest-access.lock"),timeout=20,mode=0o600)
        seed=sorted({email(x) for x in initial if x.strip()}-{self.owner})
        with self.lock:
            if not self.path.exists():
                atomic(self.path,{"guests":seed,"known":seed,"sync":"manual","synced_at":None})
    def _state(self):
        return read(self.path,{"guests":[],"known":[],"sync":"manual","synced_at":None})
    def allows(self,value):
        return email(value) in self._state()["guests"]
    def view(self):
        s=self._state()
        return {"guests":s["guests"],"sync":s["sync"],"synced_at":s["synced_at"],
                "cloudflare_configured":bool(read(self.secret,{}).get("token")),
                "target_configured":self.target.exists()}
    def _request(self,method,token,body=None):
        t=read(self.target,{})
        account,app,policy=(t.get(k,"") for k in ("account","app","policy"))
        if not re.fullmatch(r"[a-f0-9]{32}",account) or not all(re.fullmatch(r"[a-f0-9]{8}(?:-[a-f0-9]{4}){3}-[a-f0-9]{12}",x) for x in (app,policy)):
            raise ValueError("Cloudflare policy not configured")
        url=f"https://api.cloudflare.com/client/v4/accounts/{account}/access/apps/{app}/policies/{policy}"
        request=Request(url,method=method,data=None if body is None else json.dumps(body).encode(),
                        headers={"Authorization":"Bearer "+token,"Content-Type":"application/json","Accept":"application/json"})
        with build_opener(NoRedirect()).open(request,timeout=8) as response:
            raw=response.read(262145)
        if len(raw)>262144: raise ValueError("Cloudflare response too large")
        obj=json.loads(raw)
        if obj.get("success") is not True or not isinstance(obj.get("result"),dict):
            raise ValueError("Cloudflare policy request failed")
        if obj["result"].get("id")!=policy: raise ValueError("unexpected policy")
        return obj["result"]
    def _emails(self,p):
        # Only the existing simple, application-specific email Allow policy.
        # Never rewrite another rule, reusable policy, approval or MFA setting.
        keys={"created_at","updated_at","id","uid","name","decision","include","exclude","require","reusable","precedence","session_duration"}
        if set(p)-keys or p.get("decision")!="allow" or p.get("reusable") is not False or p.get("exclude")!=[] or p.get("require")!=[]:
            raise ValueError("Cloudflare policy changed externally")
        out=set()
        for rule in p.get("include",[]):
            if set(rule)!={"email"} or set(rule["email"])!={"email"}: raise ValueError("policy is not email-only")
            out.add(email(rule["email"]["email"]))
        if self.owner not in out: raise ValueError("owner rule missing")
        return out
    def _sync(self,s,token):
        if not token:
            s["sync"]="manual";return
        try:
            p=self._request("GET",token)
            current=self._emails(p)
            desired={self.owner,*s["guests"]}
            if current-({self.owner,*s["known"]}):
                raise ValueError("external email entries present")
            if current!=desired:
                body={k:p[k] for k in ("name","decision","exclude","require","precedence","session_duration") if k in p}
                body["include"]=[{"email":{"email":x}} for x in sorted(desired)]
                self._request("PUT",token,body)
                if self._emails(self._request("GET",token))!=desired:
                    raise ValueError("Cloudflare readback mismatch")
            s["sync"]="synced";s["synced_at"]=time.time()
        except Exception:
            # Local access always reflects the owner's latest choice, including
            # immediate revocation of existing signed sessions on the next request.
            s["sync"]="pending"
    def update(self,body):
        action=body.get("action")
        with self.lock:
            s=self._state()
            token=read(self.secret,{}).get("token","")
            if action in ("add","revoke"):
                value=email(body.get("email"))
                if value==self.owner: raise ValueError("owner cannot be changed")
                guests=set(s["guests"]);known=set(s["known"])
                if action=="add":
                    if len(guests)>=100 and value not in guests: raise ValueError("guest list full")
                    guests.add(value);known.add(value)
                else: guests.discard(value)
                s["guests"]=sorted(guests);s["known"]=sorted(known)
                s["sync"]="pending" if token else "manual"
                atomic(self.path,s)
            elif action=="configure":
                candidate=body.get("token")
                if not isinstance(candidate,str) or not re.fullmatch(r"[A-Za-z0-9_-]{20,512}",candidate):
                    raise ValueError("invalid Cloudflare API token")
                try:
                    p=self._request("GET",candidate)
                    current=self._emails(p)
                    if current-({self.owner,*s["known"]}): raise ValueError("external policy entries")
                except Exception:
                    raise ValueError("Cloudflare policy verification failed") from None
                atomic(self.secret,{"token":candidate});token=candidate
            elif action!="sync": raise ValueError("invalid invitation action")
            self._sync(s,token)
            atomic(self.path,s)
            return self.view()

class BlockList:
    """Default allow for verified Access email identities; owner-only blocks.
    
    Keep legacy invitations untouched; do not treat a missing old invitation
    as a block or let the old Cloudflare sync rewrite the open edge policy.
    """
    def __init__(self,root,owner):
        self.root=Path(root);self.root.mkdir(mode=0o700,parents=True,exist_ok=True)
        self.owner=email(owner);self.path=self.root/"guest-blocklist.json"
        self.lock=FileLock(str(self.root/"guest-blocklist.lock"),timeout=20,mode=0o600)
        with self.lock:
            if not self.path.exists():atomic(self.path,{"blocked":[]})
    def _blocked(self):
        state=read(self.path,None)
        if not isinstance(state,dict) or not isinstance(state.get("blocked"),list):
            raise ValueError("invalid blocklist")
        return {email(x) for x in state["blocked"]}-{self.owner}
    def allows(self,value):
        value=email(value)
        return value==self.owner or value not in self._blocked()
    def view(self):
        return {"mode":"blocklist","blocked":sorted(self._blocked())}
    def update(self,body):
        action=body.get("action")
        if action not in ("block","unblock"):raise ValueError("invalid blocklist action")
        value=email(body.get("email"))
        if value==self.owner:raise ValueError("owner cannot be changed")
        with self.lock:
            blocked=self._blocked()
            if action=="block":blocked.add(value)
            else:blocked.discard(value)
            atomic(self.path,{"blocked":sorted(blocked)})
            return self.view()
