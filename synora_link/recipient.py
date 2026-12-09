"""Independent Link recipient worker using the supported native chat API.

Requires operator provisioned, dedicated normal account and mailbox identity.
No production DB, model credential, admin session or MCP access.
"""
import argparse
import hashlib
import http.cookiejar
import json
import os
import re
import sqlite3
import time
from contextlib import contextmanager
from pathlib import Path
from urllib.error import HTTPError
from urllib.parse import urlencode, urlsplit
from urllib.request import HTTPRedirectHandler, HTTPCookieProcessor, Request, build_opener

HEX = re.compile(r"[0-9a-f]{32}\Z")
MAX_RESPONSE = 8_000_000

class APIError(Exception):
    def __init__(self, status):
        self.status = status
        super().__init__(f"HTTP {status}")

class NoRedirect(HTTPRedirectHandler):
    def redirect_request(self,*args,**kwargs):
        return None

class JSONClient:
    def __init__(self, origin, *, loopback=False, bearer=None):
        u=urlsplit(origin)
        valid=(u.scheme=="https" or (loopback and u.scheme=="http" and u.hostname=="127.0.0.1"))
        if not valid or not u.hostname or u.username or u.password or u.path or u.query or u.fragment:
            raise ValueError("explicit HTTPS origin or loopback required")
        self.origin=origin
        self.bearer=bearer
        self.cookies=http.cookiejar.CookieJar()
        self.opener=build_opener(NoRedirect(),HTTPCookieProcessor(self.cookies))

    def call(self,path,data=None,*,timeout=15):
        if not path.startswith("/") or path.startswith("//"):
            raise ValueError("invalid relative path")
        headers={"Accept":"application/json","Origin":self.origin,
                 "User-Agent":"Synora-Link/1.0 (+https://link.clemio.top)"}
        if self.bearer:headers["Authorization"]="Bearer "+self.bearer
        raw=None
        if data is not None:
            raw=json.dumps(data,ensure_ascii=False).encode()
            headers["Content-Type"]="application/json"
        req=Request(self.origin+path,data=raw,headers=headers)
        try:
            with self.opener.open(req,timeout=timeout) as response:
                body=response.read(MAX_RESPONSE+1)
                if len(body)>MAX_RESPONSE or response.headers.get_content_type()!="application/json":
                    raise ValueError("invalid response")
                return json.loads(body)
        except HTTPError as exc:
            raise APIError(exc.code) from None

class ChatClient:
    def __init__(self, origin, username, password, *, client=None):
        self.client=client or JSONClient(origin)
        self.username,self.password=username,password
        self.next_login=0.0
        self.ready_until=0.0

    def login(self):
        now=time.monotonic()
        if now<self.next_login:raise APIError(429)
        self.next_login=now+60
        self.ready_until=0.0
        result=self.client.call("/api/account/login",{"username":self.username,"password":self.password})
        if result.get("ok") is not True:raise ValueError("login unconfirmed")
        self.next_login=0.0

    def call(self,path,data=None,*,timeout=15):
        # An explicit 401 means the authenticated endpoint did not run.
        # Do not retry timeouts or ambiguous upstream errors.
        try:return self.client.call(path,data,timeout=timeout)
        except APIError as exc:
            if exc.status!=401:raise
            self.login()
            return self.client.call(path,data,timeout=timeout)

    def ensure_ready(self):
        if time.monotonic()<self.ready_until:return
        data=self.call("/api/sessions")
        if "DeepSeek" not in data.get("providers",[]):raise APIError(503)
        self.ready_until=time.monotonic()+30

    def send(self,mid,session,new,body):
        return self.call("/api/send",{"session":session,"id":mid,"provider":"DeepSeek",
                        "text":body,"new_session":new,"web_allowed":False},timeout=100)

    def result(self,mid,session):
        try:return self.call(f"/api/progress/{session}/{mid}")
        except APIError as exc:
            if exc.status==404:return {"state":"not_started"}
            raise

class LinkClient:
    def __init__(self, origin, token, *, client=None):
        self.client=client or JSONClient(origin,loopback=True,bearer=token)
    def who(self):return self.client.call("/api/me")
    def page(self,before=None):
        q={"box":"inbox","limit":100}
        if before:q["before"]=before
        return self.client.call("/api/messages?"+urlencode(q))
    def get(self,mid):return self.client.call("/api/messages/"+mid)
    def claim(self,mid,key):return self.client.call("/api/messages/"+mid+"/claim",{"claim_key":key})
    def finish(self,mid,key,state,reply=None,error=None):
        p={"claim_key":key,"state":state}
        if state=="done":p["reply"]=reply
        else:p["error"]=error
        return self.client.call("/api/messages/"+mid+"/finish",p)

class Journal:
    """Local dispatch journal; only a pending reply is temporarily retained."""
    def __init__(self,path):
        self.path=Path(path)
        self.path.parent.mkdir(mode=0o700,parents=True,exist_ok=True)
        with self.tx() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS threads(
                sender TEXT, conversation TEXT, session TEXT NOT NULL UNIQUE,
                PRIMARY KEY(sender,conversation))""")
            db.execute("""CREATE TABLE IF NOT EXISTS dispatch(
                mid TEXT PRIMARY KEY, sender TEXT NOT NULL, conversation TEXT NOT NULL,
                session TEXT NOT NULL, first INTEGER NOT NULL, claim_key TEXT NOT NULL,
                digest TEXT NOT NULL, phase TEXT NOT NULL,
                reply TEXT, error TEXT, created REAL NOT NULL)""")
            db.execute("CREATE INDEX IF NOT EXISTS pending_dispatch ON dispatch(phase,created)")
    @contextmanager
    def tx(self):
        db=sqlite3.connect(self.path,timeout=5,isolation_level=None)
        db.row_factory=sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback();raise
        finally:db.close()
    @staticmethod
    def digest(message):
        data=[message[k] for k in ("id","sender","recipient","conversation","body")]
        return hashlib.sha256(json.dumps(data,ensure_ascii=False,separators=(",",":")).encode()).hexdigest()
    def prepare(self,message):
        mid=message["id"]
        if not isinstance(mid,str) or not HEX.fullmatch(mid):raise ValueError("invalid mailbox id")
        digest=self.digest(message)
        with self.tx() as db:
            row=db.execute("SELECT * FROM dispatch WHERE mid=?",(mid,)).fetchone()
            if row:
                if row["digest"]!=digest:raise ValueError("source changed")
                return dict(row)
            thread=db.execute("SELECT session FROM threads WHERE sender=? AND conversation=?",
                              (message["sender"],message["conversation"])).fetchone()
            session=thread["session"] if thread else mid
            # Do not assign a second session to an unsettled first message.
            if db.execute("""SELECT 1 FROM dispatch WHERE sender=? AND conversation=?
                AND phase NOT IN ('done','failed')""",(message["sender"],message["conversation"])).fetchone():
                return None
            import secrets
            db.execute("""INSERT INTO dispatch(mid,sender,conversation,session,first,claim_key,digest,phase,created)
                VALUES(?,?,?,?,?,?,?,'prepared',?)""",
                (mid,message["sender"],message["conversation"],session,int(not thread),
                 secrets.token_hex(16),digest,time.time()))
            return dict(db.execute("SELECT * FROM dispatch WHERE mid=?",(mid,)).fetchone())
    def pending(self):
        with self.tx() as db:
            return [dict(r) for r in db.execute("SELECT * FROM dispatch WHERE phase NOT IN ('done','failed') ORDER BY created LIMIT 100")]
    def get(self,mid):
        with self.tx() as db:return dict(db.execute("SELECT * FROM dispatch WHERE mid=?",(mid,)).fetchone())
    def change(self,mid,old,new,*,reply=None,error=None):
        with self.tx() as db:
            return db.execute("UPDATE dispatch SET phase=?,reply=?,error=? WHERE mid=? AND phase=?",
                              (new,reply,error,mid,old)).rowcount==1
    def settle(self,row,state):
        # Only a confirmed completed chat creates the durable thread binding.
        with self.tx() as db:
            if state=="done":
                db.execute("INSERT OR IGNORE INTO threads VALUES(?,?,?)",
                           (row["sender"],row["conversation"],row["session"]))
            db.execute("UPDATE dispatch SET phase=?,reply=NULL,error=NULL WHERE mid=?",(state,row["mid"]))

class Worker:
    def __init__(self,link,chat,journal,*,participant="yuexi",senders=("mio",)):
        self.link,self.chat,self.journal=link,chat,journal
        self.participant=participant
        self.senders=frozenset(senders)
    def check(self):
        if self.link.who().get("participant")!=self.participant:
            raise PermissionError("mailbox identity mismatch")
    def valid(self,m):
        return m.get("recipient")==self.participant and m.get("sender") in self.senders
    def deliver(self,row):
        state="done" if row["phase"]=="reply_ready" else "failed"
        result=self.link.finish(row["mid"],row["claim_key"],state,reply=row["reply"],error=row["error"])
        if result.get("state")==state:
            self.journal.settle(row,state)
    def accept_result(self,row,result):
        state=result.get("state")
        if state=="done" and isinstance(result.get("answer"),str) and result["answer"].strip():
            answer=result["answer"].strip()
            # Do not silently truncate an actual model reply.
            if len(answer)>4000:
                self.journal.change(row["mid"],"submitted","failure_ready",error="processing_failed")
            else:self.journal.change(row["mid"],"submitted","reply_ready",reply=answer)
        elif state=="uncertain":
            # Leave unresolved; only a confirmed receipt can settle it.
            return
        else:return
        current=self.journal.get(row["mid"])
        if current["phase"] in ("reply_ready","failure_ready"):self.deliver(current)
    def process(self,row,message):
        mid=row["mid"]
        if not self.valid(message) or self.journal.digest(message)!=row["digest"]:
            raise PermissionError("unexpected message scope or content")
        if row["phase"] in ("reply_ready","failure_ready"):
            self.deliver(row);return
        if row["phase"]=="submitted":
            # No resend after an unknown model outcome, including worker crash.
            self.accept_result(row,self.chat.result(mid,row["session"]));return
        if row["phase"]!="prepared":return
        if message["state"]=="uncertain":
            # The journal proves no chat request began. Settle only the original
            # claim; another claimant cannot be completed with this key.
            if self.journal.change(mid,"prepared","failure_ready",error="unavailable"):
                self.deliver(self.journal.get(mid))
            return
        if message["state"] not in ("queued","processing"):return
        self.chat.ensure_ready()
        claim=self.link.claim(mid,row["claim_key"])
        if claim.get("message",{}).get("state")!="processing":return
        # Same claim may be recovered after a lost receipt only while the local
        # durable journal still proves the chat has not been submitted.
        if not self.journal.change(mid,"prepared","submitted"):return
        result=self.chat.send(mid,row["session"],bool(row["first"]),message["body"])
        self.accept_result(self.journal.get(mid),result)
    def cycle(self):
        self.check()
        for row in self.journal.pending():
            try:self.process(row,self.link.get(row["mid"]))
            except (OSError,APIError,ValueError,PermissionError):pass
        # Scan newest pages, then process oldest first. Bounded to 1000 messages
        # per poll; ordinary inbox growth is handled by a future queued filter.
        queued=[];cursor=None
        for _ in range(10):
            page=self.link.page(cursor)
            queued.extend(m for m in page["messages"] if m["state"]=="queued" and self.valid(m))
            cursor=page.get("next")
            if not cursor:break
        for m in reversed(queued):
            try:
                row=self.journal.prepare(m)
                if row:self.process(row,m)
            except (OSError,APIError,ValueError,PermissionError):pass

def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--config",required=True)
    parser.add_argument("--journal",required=True)
    parser.add_argument("--once",action="store_true")
    args=parser.parse_args()
    # Provision these through the operator's private credential mechanism.
    # The worker never discovers or reads Synora's server/model configuration.
    path=Path(args.config)
    if path.stat().st_mode & 0o077:raise PermissionError("private worker configuration required")
    cfg=json.loads(path.read_text())
    worker=Worker(LinkClient(cfg["link_origin"],cfg["link_token"]),
        ChatClient(cfg["chat_origin"],cfg["chat_username"],cfg["chat_password"]),
        Journal(args.journal),participant=cfg["participant"],senders=cfg["senders"])
    if args.once:worker.cycle();return
    while True:
        try:worker.cycle()
        except (OSError,APIError,ValueError,PermissionError):
            # No message content or credential is logged.
            print("recipient temporarily unavailable",flush=True)
        time.sleep(3)

if __name__=="__main__":main()
