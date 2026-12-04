"""Owner-only, write-only credential setup for Synora's independent DeepSeek client.

No discovery or extraction of another service's credentials. The owner submits
an existing API key directly to Synora over its authenticated HTTPS endpoint.
Only the normal provider client reads the saved secret internally.
"""
from __future__ import annotations
import json
import os
import re
import stat
import tempfile
from pathlib import Path
from urllib.request import Request, build_opener, ProxyHandler
from .runtime import NoRedirect
from .existing_client import ExistingClientProvider

ENDPOINT="https://api.deepseek.com/chat/completions"
MODEL="deepseek-flash"
_ID=re.compile(r"[0-9a-f]{32}")

class ModelSetup:
    def __init__(self,root,owner):
        if not isinstance(owner,str) or not _ID.fullmatch(owner):
            raise ValueError("explicit owner identity required")
        self._root=Path(root)
        self._owner=owner
        self._check(self._root,directory=True)
        self._path=self._root/"deepseek.key"

    @staticmethod
    def _check(path,*,directory=False):
        info=path.lstat()
        if info.st_uid!=os.geteuid() or info.st_mode&0o077 or not (
            stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode) and info.st_nlink==1):
            raise PermissionError("private owner-owned storage required")

    @classmethod
    def from_directory(cls,root):
        root=Path(root)
        cls._check(root,directory=True)
        cls._check(root/"owner.id")
        with (root/"owner.id").open("r",encoding="ascii") as f:
            owner=f.read(34).strip()
        return cls(root,owner)

    def authorized(self,identity):
        return identity.get("kind")=="human" and identity.get("id")==self._owner

    def status(self):
        self._check(self._root,directory=True)
        try:
            self._check(self._path)
        except FileNotFoundError:
            configured=False
        else:
            configured=True
        return {"configured":configured,"model":MODEL,"endpoint":ENDPOINT}

    @staticmethod
    def _validate(key):
        if not isinstance(key,str) or not re.fullmatch(r"[A-Za-z0-9_-]{16,256}",key):
            raise ValueError("invalid key format")

    def save(self,key,*,replace=False):
        self._validate(key)
        if type(replace) is not bool:
            raise ValueError("explicit replace flag required")
        old=self.status()["configured"]
        if old and not replace:
            raise FileExistsError("configuration exists")
        if not old and replace:
            raise FileNotFoundError("configuration missing")
        fd,name=tempfile.mkstemp(prefix=".deepseek-",dir=self._root)
        p=Path(name)
        try:
            with os.fdopen(fd,"wb") as f:
                f.write(key.encode("ascii"))
                f.flush()
                os.fsync(f.fileno())
            if replace:
                os.replace(p,self._path)
            else:
                os.link(p,self._path)
                p.unlink()
            dfd=os.open(self._root,os.O_RDONLY|os.O_DIRECTORY)
            try: os.fsync(dfd)
            finally: os.close(dfd)
        finally:
            p.unlink(missing_ok=True)
        return self.status()

    def _credential(self):
        # Private to the trusted provider; never use in status responses or logs.
        self._check(self._root,directory=True)
        fd=os.open(self._path,os.O_RDONLY|os.O_NOFOLLOW|os.O_NONBLOCK)
        with os.fdopen(fd,"rb") as f:
            info=os.fstat(f.fileno())
            if not stat.S_ISREG(info.st_mode) or info.st_uid!=os.geteuid() or info.st_mode&0o077 or info.st_nlink!=1:
                raise PermissionError("invalid credential storage")
            key=f.read(257).decode("ascii")
        self._validate(key)
        return key

    def deepseek(self,*,max_tokens=256,structured=True,allow_network=False):
        if allow_network is not True:
            raise PermissionError("explicit network authorization required")
        if not self.status()["configured"]:
            raise PermissionError("DeepSeek is not configured")
        return ExistingClientProvider("deepseek-existing",MODEL,ENDPOINT,
                                      self._complete,max_tokens=max_tokens,structured=structured)

    def native_completion(self,case,*,identity,authorize,allow_network=False,
                          prompt_variant="v1"):
        """Candidate for the separately authorized independent model release.

        Trusted host only: identity must come from verified owner authentication,
        and authorize must check the current dedicated inference permission.
        Saving a key is not inference permission. No implicit activation.
        Use only Synora's independently owner-provisioned configuration.
        """
        from .independent_native_client import bind_completion
        from .independent_native_wire import ENDPOINT as native_endpoint, MAX_RESPONSE_BYTES

        if (allow_network is not True or not isinstance(identity,dict)
            or not self.authorized(identity) or not callable(authorize)
            or authorize() is not True):
            raise PermissionError("explicit independent owner inference authorization required")
        if not self.status()["configured"]:
            raise PermissionError("independent DeepSeek is not configured")

        def allowed():
            return self.authorized(identity) and authorize() is True

        def exchange(wire):
            # Only the fixed, source-bound codec can call this closure.
            if not allowed():
                raise PermissionError("independent inference authorization revoked")
            req=Request(native_endpoint,data=wire,
                        headers={"Authorization":"Bearer "+self._credential(),
                                 "Content-Type":"application/json"},method="POST")
            if not allowed():
                raise PermissionError("independent inference authorization revoked")
            try:
                with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=30) as response:
                    return response.read(MAX_RESPONSE_BYTES+1)
            except Exception:
                # A network exception has unknown provider effect. The existing
                # ledger records uncertainty; never retry or return raw errors.
                raise RuntimeError("independent native transport failed") from None

        return bind_completion(case,exchange,authorize=allowed,prompt_variant=prompt_variant)

    def _complete(self,request):
        payload=dict(request)
        payload["model"]=MODEL
        payload["thinking"]={"type":"disabled"}
        payload["stream"]=False
        req=Request(ENDPOINT,data=json.dumps(payload,ensure_ascii=False).encode("utf-8"),
                    headers={"Authorization":"Bearer "+self._credential(),
                             "Content-Type":"application/json"},method="POST")
        # Direct TLS to a fixed official endpoint. No redirect or arbitrary URL.
        with build_opener(ProxyHandler({}),NoRedirect()).open(req,timeout=30) as response:
            raw=response.read(128001)
        if len(raw)>128000:
            raise ValueError("provider response exceeds size bound")
        return json.loads(raw)
