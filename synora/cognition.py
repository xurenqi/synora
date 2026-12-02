"""Isolated cognitive block spaces. Trusted code binds model principals; no model loop.

Each AI identity has its own SQLite database, shared only by its explicitly
bound model principals. The room database never contains private blocks.
The capability facade is an application boundary, not a Python sandbox.
"""
from __future__ import annotations
import json
import os
import re
import stat
from pathlib import Path
from .store import Store

_ID=re.compile(r"[0-9a-f]{32}")
_RESERVED="evidence."
_EVIDENCE={"observation","action_receipt"}

def _name(value):
    if not isinstance(value,str) or not value.strip() or len(value)>128:
        raise ValueError("invalid principal")
    return value

class CognitiveSpaces:
    def __init__(self,chat,root):
        self._chat=chat
        self._root=Path(root).expanduser()
        self._root.mkdir(mode=0o700,parents=False,exist_ok=True)
        self._private(self._root,directory=True)

    @staticmethod
    def _private(path,*,directory=False):
        info=path.lstat()
        valid=stat.S_ISDIR(info.st_mode) if directory else stat.S_ISREG(info.st_mode)
        if not valid or info.st_uid!=os.geteuid() or info.st_mode&0o077:
            raise PermissionError("cognitive storage must be private and operator-owned")
        if not directory and info.st_nlink!=1:
            raise PermissionError("cognitive database must not be linked")

    def _path(self,identity):
        if not isinstance(identity,str) or not _ID.fullmatch(identity):
            raise ValueError("invalid AI identity")
        with self._chat.store.transaction(write=False) as db:
            row=db.execute("SELECT kind FROM chat_members WHERE id=?",(identity,)).fetchone()
            if row is None or row["kind"]!="ai":
                raise PermissionError("registered AI identity required")
        self._private(self._root,directory=True)
        return self._root/(identity+".sqlite3")

    def provision(self,identity):
        """Explicit trusted provisioning. Never implicitly create a space on read."""
        path=self._path(identity)
        try:
            fd=os.open(path,os.O_WRONLY|os.O_CREAT|os.O_EXCL|os.O_NOFOLLOW,0o600)
        except FileExistsError:
            pass
        else:
            os.close(fd)
        self._private(path)
        Store(path)

    def _open(self,identity):
        path=self._path(identity)
        self._private(path)
        return Store(path)

    def bind(self,identity,principal,*,writable=False):
        """Trusted application binds one principal to exactly one AI space.
        Do not expose this method or Store to model-generated tool arguments.
        """
        principal=_name(principal)
        if type(writable) is not bool:
            raise ValueError("explicit boolean write permission required")
        return Cognition(self._open(identity),"model:"+principal,writable)

    def record_evidence(self,identity,kind,body,*,source,attrs=None):
        """Only trusted observation/execution adapters may call this.
        The adapter, not a model label, establishes evidence provenance.
        """
        if kind not in _EVIDENCE:
            raise ValueError("unknown evidence category")
        source=_name(source)
        if attrs is not None and not isinstance(attrs,dict):
            raise ValueError("invalid evidence attributes")
        data=dict(attrs or {})
        data["source"]=source
        return self._open(identity).create(_RESERVED+kind,body,attrs=data,actor="external:"+source)

class Cognition:
    """Narrow, identity-bound operations; no raw database or caller-supplied actor."""
    def __init__(self,store,actor,writable):
        self._store=store
        self._actor=actor
        self._writable=writable

    def _write(self):
        if not self._writable:
            raise PermissionError("read-only cognitive capability")

    def _mutable(self,key):
        self._write()
        # Block kind is immutable in Store. Evidence cannot be edited by a model.
        if self._store.get(key)["kind"].startswith(_RESERVED):
            raise PermissionError("external evidence is immutable to model principals")

    def get(self,key):
        return self._store.get(key)

    def snapshot(self,keys):
        return self._store.snapshot(keys)

    def list(self,kind=None,parent=None,limit=100,offset=0):
        return self._store.list(kind=kind,parent=parent,limit=limit,offset=offset)

    def search(self,query,limit=50):
        return self._store.search(query,limit=limit)

    def history(self,key):
        return self._store.history(key)

    def links(self,key):
        self._store.get(key)
        return self._store.links(key)

    def events(self,after=0,limit=100):
        return self._store.events(after=after,limit=limit)

    def create(self,kind,body="",attrs=None,parent=None):
        self._write()
        if not isinstance(kind,str) or kind.startswith(_RESERVED):
            raise PermissionError("reserved evidence namespace")
        if parent is not None:
            self._store.get(parent)
        return self._store.create(kind,body,attrs,parent,actor=self._actor)

    def update(self,key,expected_revision,*,body=None,attrs=None):
        self._mutable(key)
        return self._store.update(key,expected_revision,body=body,attrs=attrs,actor=self._actor)

    def move(self,key,parent,expected_revision):
        self._mutable(key)
        if parent is not None:
            self._store.get(parent)
        return self._store.move(key,parent,expected_revision,actor=self._actor)

    def link(self,src,dst,relation="references"):
        self._mutable(src)
        self._store.get(dst)
        return self._store.link(src,dst,relation,actor=self._actor)

class CognitivePort:
    """Explicit JSON tool adapter for one already-authorized cognitive capability.

    Trusted code may register this callable with Runtime. Neither identity nor
    principal nor filesystem paths are accepted from the model.
    """
    def __init__(self,capability):
        if not isinstance(capability,Cognition):
            raise TypeError("bound cognitive capability required")
        self._capability=capability

    async def __call__(self,request):
        if not isinstance(request,dict) or set(request)!={"operation","arguments"}:
            raise ValueError("invalid cognitive request")
        operation,args=request["operation"],request["arguments"]
        if not isinstance(operation,str) or not isinstance(args,dict):
            raise ValueError("invalid cognitive operation")
        if len(json.dumps(args,ensure_ascii=False,allow_nan=False).encode("utf-8"))>65536:
            raise ValueError("cognitive request exceeds size bound")
        cap=self._capability
        operations={
            "get":cap.get,"snapshot":cap.snapshot,"list":cap.list,"search":cap.search,
            "history":cap.history,"links":cap.links,"events":cap.events,
            "create":cap.create,"update":cap.update,"move":cap.move,"link":cap.link,
        }
        if operation not in operations:
            raise PermissionError("cognitive operation not exposed")
        return operations[operation](**args)
