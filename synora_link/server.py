"""Synora Link: standalone, bounded, authenticated message mailbox."""
import argparse
import hashlib
import hmac
import json
import re
import sqlite3
import time
import uuid
from contextlib import contextmanager
from pathlib import Path
from urllib.parse import parse_qs
from wsgiref.simple_server import make_server

ROOT = Path(__file__).resolve().parent
NAME = re.compile(r"[a-z][a-z0-9_-]{1,39}\Z")
KEY = re.compile(r"[a-zA-Z0-9_-]{8,80}\Z")
STATES = ("queued", "processing", "done", "failed", "uncertain")
LEASE = 120
MAX_BODY = 4000
MAX_REQUEST = 24000

class Problem(Exception):
    def __init__(self, status, message):
        self.status, self.message = status, message


def valid_key(value):
    if not isinstance(value,str) or not KEY.fullmatch(value):
        raise Problem(400,"invalid identifier")
    return value


def body_text(value):
    if not isinstance(value,str) or not 1 <= len(value.strip()) <= MAX_BODY:
        raise Problem(400,"message must contain 1–4000 characters")
    return value.strip()


def shape(value, fields):
    if not isinstance(value,dict) or set(value)!=set(fields):
        raise Problem(400,"invalid request fields")


class Mailbox:
    def __init__(self, db_path, now=time.time):
        self.path, self.now = Path(db_path), now
        self.path.parent.mkdir(parents=True,exist_ok=True,mode=0o700)
        with self.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS messages (
                id TEXT PRIMARY KEY, sender TEXT NOT NULL, recipient TEXT NOT NULL,
                conversation TEXT NOT NULL, request_key TEXT NOT NULL, body TEXT NOT NULL,
                created REAL NOT NULL, updated REAL NOT NULL,
                state TEXT NOT NULL CHECK(state IN ('queued','processing','done','failed','uncertain')),
                claim_key TEXT, lease_until REAL, reply TEXT, error TEXT,
                UNIQUE(sender,request_key))""")
            db.execute("CREATE INDEX IF NOT EXISTS recipient_queue ON messages(recipient,state,created)")
            db.execute("CREATE INDEX IF NOT EXISTS sender_list ON messages(sender,created)")

    @contextmanager
    def transaction(self):
        db=sqlite3.connect(self.path,timeout=5,isolation_level=None)
        db.row_factory=sqlite3.Row
        try:
            db.execute("BEGIN IMMEDIATE")
            yield db
            db.commit()
        except BaseException:
            db.rollback()
            raise
        finally:
            db.close()

    def expire(self, db, actor):
        now=self.now()
        db.execute("""UPDATE messages SET state='uncertain',updated=?
            WHERE (recipient=? OR sender=?) AND state='processing' AND lease_until<=?""",(now,actor,actor,now))

    @staticmethod
    def view(row):
        # Claim identifiers are deliberately never included in public responses.
        return {k:row[k] for k in ("id","sender","recipient","conversation","body",
                  "created","updated","state","reply","error")}

    @staticmethod
    def row(db, actor, mid):
        row=db.execute("SELECT * FROM messages WHERE id=? AND (sender=? OR recipient=?)",
                       (mid,actor,actor)).fetchone()
        if row is None:
            raise Problem(404,"message not found")
        return row

    def send(self, actor, target, conversation, request_key, body):
        valid_key(conversation);valid_key(request_key);body=body_text(body)
        with self.transaction() as db:
            row=db.execute("SELECT * FROM messages WHERE sender=? AND request_key=?",
                           (actor,request_key)).fetchone()
            if row:
                if (row["recipient"],row["conversation"],row["body"])!=(target,conversation,body):
                    raise Problem(409,"request key already used with different content")
                return self.view(row)
            now=self.now();mid=uuid.uuid4().hex
            db.execute("""INSERT INTO messages(id,sender,recipient,conversation,request_key,body,created,updated,state)
                          VALUES(?,?,?,?,?,?,?,?,'queued')""",
                       (mid,actor,target,conversation,request_key,body,now,now))
            return self.view(self.row(db,actor,mid))

    def list(self, actor, box, limit=30, before=None):
        if box not in ("inbox","sent") or not 1<=limit<=100:
            raise Problem(400,"invalid list options")
        field="recipient" if box=="inbox" else "sender"
        with self.transaction() as db:
            self.expire(db,actor)
            params=[actor]
            sql=f"SELECT * FROM messages WHERE {field}=?"
            if before is not None:
                # Stable cursor derived only from an accessible message.
                cursor=self.row(db,actor,valid_key(before))
                if cursor[field]!=actor:
                    raise Problem(404,"cursor not found")
                sql+=" AND (created<? OR (created=? AND id<?))"
                params.extend([cursor["created"],cursor["created"],cursor["id"]])
            rows=db.execute(sql+" ORDER BY created DESC,id DESC LIMIT ?",(*params,limit+1)).fetchall()
            return {"messages":[self.view(r) for r in rows[:limit]],
                    "next":rows[limit-1]["id"] if len(rows)>limit else None}

    def get(self, actor, mid):
        with self.transaction() as db:
            row=self.row(db,actor,valid_key(mid))
            self.expire(db,actor)
            return self.view(self.row(db,actor,mid))

    def claim(self, actor, mid, claim_key):
        valid_key(mid);valid_key(claim_key)
        with self.transaction() as db:
            self.expire(db,actor)
            row=self.row(db,actor,mid)
            if row["recipient"]!=actor:
                raise Problem(404,"message not found")
            if row["state"]=="processing" and row["claim_key"]==claim_key:
                return {"message":self.view(row),"fresh":False}
            if row["state"]!="queued":
                raise Problem(409,"message is not queued")
            now=self.now()
            db.execute("""UPDATE messages SET state='processing',claim_key=?,lease_until=?,updated=?
                          WHERE id=?""",(claim_key,now+LEASE,now,mid))
            return {"message":self.view(self.row(db,actor,mid)),"fresh":True}

    def finish(self, actor, mid, claim_key, state, reply=None, error=None):
        valid_key(mid);valid_key(claim_key)
        if state=="done":
            reply=body_text(reply)
            if error is not None:raise Problem(400,"unexpected error")
        elif state=="failed":
            if reply is not None or error not in ("rejected","unavailable","processing_failed"):
                raise Problem(400,"invalid failure receipt")
        else:raise Problem(400,"invalid completion state")
        with self.transaction() as db:
            self.expire(db,actor)
            row=self.row(db,actor,mid)
            if row["recipient"]!=actor:
                raise Problem(404,"message not found")
            if row["claim_key"]!=claim_key:
                raise Problem(409,"claim mismatch")
            if row["state"] in ("done","failed"):
                if (row["state"],row["reply"],row["error"])==(state,reply,error):
                    return self.view(row)
                raise Problem(409,"completion already recorded")
            if row["state"] not in ("processing","uncertain"):
                raise Problem(409,"message is not claimed")
            # A late, exact original claim can settle uncertainty; no automatic replay.
            db.execute("UPDATE messages SET state=?,reply=?,error=?,updated=? WHERE id=?",
                       (state,reply,error,self.now(),mid))
            return self.view(self.row(db,actor,mid))


class Credentials:
    """Independent scoped bearer tokens; the config contains only SHA-256 digests."""
    def __init__(self, principals):
        if not isinstance(principals,dict) or not principals:
            raise ValueError("principals required")
        self.principals=principals
        digests=set()
        for name,p in principals.items():
            if not NAME.fullmatch(name) or set(p)!={"digest","peers"}:
                raise ValueError("invalid principal")
            if not re.fullmatch(r"[0-9a-f]{64}",p["digest"]) or p["digest"] in digests:
                raise ValueError("unique token digest required")
            digests.add(p["digest"])
            if not isinstance(p["peers"],list) or any(x not in principals or x==name for x in p["peers"]):
                raise ValueError("invalid peers")
    def authenticate(self, env):
        header=env.get("HTTP_AUTHORIZATION","")
        if not header.startswith("Bearer ") or not 32<=len(header[7:])<=256:
            raise Problem(401,"authentication required")
        digest=hashlib.sha256(header[7:].encode()).hexdigest()
        match=None
        for name,p in self.principals.items():
            if hmac.compare_digest(digest,p["digest"]):match=name
        if match is None:raise Problem(401,"authentication required")
        return match
    def peers(self, actor):
        return self.principals[actor]["peers"]


class App:
    def __init__(self, mailbox, credentials):
        self.mailbox,self.credentials=mailbox,credentials

    @staticmethod
    def json_body(env):
        if env.get("CONTENT_TYPE","").split(";")[0].strip()!="application/json":
            raise Problem(415,"JSON required")
        try:n=int(env.get("CONTENT_LENGTH",""))
        except (ValueError,TypeError):raise Problem(400,"invalid content length")
        if not 0<n<=MAX_REQUEST:raise Problem(413,"request too large")
        try:return json.loads(env["wsgi.input"].read(n))
        except (UnicodeError,ValueError):raise Problem(400,"invalid JSON")

    def __call__(self, env, start):
        path,method=env.get("PATH_INFO",""),env.get("REQUEST_METHOD","GET")
        def respond(code,data,mime="application/json; charset=utf-8"):
            if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
            from http import HTTPStatus
            start(f"{code} {HTTPStatus(code).phrase}",[("Content-Type",mime),
                ("Content-Length",str(len(data))),("Cache-Control","no-store"),
                ("X-Content-Type-Options","nosniff"),("Referrer-Policy","no-referrer"),
                ("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")])
            return [data]
        try:
            if method=="GET" and path=="/health":
                return respond(200,{"service":"synora-link","status":"ok"})
            assets={"/":("index.html","text/html; charset=utf-8"),
                    "/app.js":("app.js","text/javascript; charset=utf-8"),
                    "/style.css":("style.css","text/css; charset=utf-8"),
                    "/favicon.svg":("favicon.svg","image/svg+xml")}
            if method=="GET" and path in assets:
                file,mime=assets[path];return respond(200,(ROOT/file).read_bytes(),mime)
            actor=self.credentials.authenticate(env)
            if method=="GET" and path=="/api/me":
                return respond(200,{"participant":actor,"peers":self.credentials.peers(actor)})
            if path=="/api/messages" and method=="POST":
                p=self.json_body(env);shape(p,("to","conversation","request_key","body"))
                if not isinstance(p["to"],str) or p["to"] not in self.credentials.peers(actor):
                    raise Problem(403,"recipient not allowed")
                return respond(200,self.mailbox.send(actor,p["to"],p["conversation"],p["request_key"],p["body"]))
            if path=="/api/messages" and method=="GET":
                q=parse_qs(env.get("QUERY_STRING",""),max_num_fields=5)
                if set(q)-{"box","limit","before"} or any(len(v)!=1 for v in q.values()):
                    raise Problem(400,"invalid query")
                try:limit=int(q.get("limit",["30"])[0])
                except ValueError:raise Problem(400,"invalid limit")
                return respond(200,self.mailbox.list(actor,q.get("box",["inbox"])[0],limit,q.get("before",[None])[0]))
            m=re.fullmatch(r"/api/messages/([a-zA-Z0-9_-]{8,80})(?:/(claim|finish))?",path)
            if m:
                mid,op=m.groups()
                if method=="GET" and op is None:return respond(200,self.mailbox.get(actor,mid))
                if method=="POST" and op=="claim":
                    p=self.json_body(env);shape(p,("claim_key",))
                    return respond(200,self.mailbox.claim(actor,mid,p["claim_key"]))
                if method=="POST" and op=="finish":
                    p=self.json_body(env)
                    if not isinstance(p,dict) or not {"claim_key","state"}<=set(p) or set(p)-{"claim_key","state","reply","error"}:
                        raise Problem(400,"invalid completion")
                    return respond(200,self.mailbox.finish(actor,mid,**p))
            raise Problem(404,"not found")
        except Problem as exc:return respond(exc.status,{"error":exc.message})
        except (ValueError,TypeError):return respond(400,{"error":"invalid request"})
        except (OSError,sqlite3.Error):return respond(503,{"error":"mailbox unavailable"})


def main():
    parser=argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--db",required=True)
    parser.add_argument("--principals",required=True)
    parser.add_argument("--port",type=int,default=18769)
    args=parser.parse_args()
    # Keep the standalone service loopback-only. Public HTTPS ingress is a
    # separate deployment choice; never expose the stdlib development server.
    credentials=Credentials(json.loads(Path(args.principals).read_text()))
    with make_server("127.0.0.1",args.port,App(Mailbox(args.db),credentials)) as server:
        server.serve_forever()

if __name__=="__main__":main()
