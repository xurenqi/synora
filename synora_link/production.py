"""Production entrypoint and owner-only provisioning for Synora Link.

Public communication endpoints use scoped bearer credentials. Owner setup is
a separate signed Cloudflare Access application, not a chat or server admin API.
"""
import hashlib
import hmac
import json
import os
import re
import secrets
import sqlite3
import tempfile
import time
from contextlib import contextmanager
from pathlib import Path

from .server import App, Mailbox, Problem
from .recipient import ChatClient, APIError

ROOT=Path(__file__).resolve().parent
PEERS={"owner":["yuexi"],"mio":["yuexi"],"yuexi":["owner","mio"]}
CHAT_ORIGIN="https://login.clemio.top"
CHAT_USER="synora-link-recipient"
LINK_ORIGIN="https://link.clemio.top"

class AccessGate:
    def __init__(self,issuer,audience,*,key_client=None):
        import jwt
        if not re.fullmatch(r"https://[a-z0-9-]+\.cloudflareaccess\.com",issuer):
            raise ValueError("invalid access issuer")
        if not re.fullmatch(r"[a-f0-9]{64}",audience):
            raise ValueError("invalid access audience")
        self.issuer,self.audience=issuer,audience
        self.keys=key_client or jwt.PyJWKClient(issuer+"/cdn-cgi/access/certs",
                        cache_jwk_set=True,lifespan=300,timeout=5)
    def __call__(self,env):
        return bool(self.verified_subject(env))
    def verified_subject(self,env):
        import jwt
        token=env.get("HTTP_CF_ACCESS_JWT_ASSERTION","")
        if not isinstance(token,str) or not 32<=len(token)<=16384 or "," in token:
            return False
        try:
            header=jwt.get_unverified_header(token)
            if header.get("alg")!="RS256" or not isinstance(header.get("kid"),str) or not header["kid"]:
                return False
            key=self.keys.get_signing_key_from_jwt(token).key
            claims=jwt.decode(token,key,algorithms=["RS256"],issuer=self.issuer,
                    audience=self.audience,options={"require":["exp","iat","iss","aud","sub","email"]})
            return (claims.get("type")=="app" and isinstance(claims["email"],str)
                    and "@" in claims["email"] and isinstance(claims["sub"],str) and claims["sub"])
        except Exception:
            return False

class ManagedCredentials:
    def __init__(self,path):
        self.path=Path(path)
        with self.tx() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS credentials(
                participant TEXT PRIMARY KEY,digest TEXT UNIQUE NOT NULL,updated REAL NOT NULL)""")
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
    def peers(self,actor):return PEERS[actor]
    def authenticate(self,env):
        raw=env.get("HTTP_AUTHORIZATION","")
        if not raw.startswith("Bearer ") or not 32<=len(raw[7:])<=256:
            raise Problem(401,"authentication required")
        digest=hashlib.sha256(raw[7:].encode()).hexdigest()
        with self.tx() as db:
            actor=None
            for row in db.execute("SELECT participant,digest FROM credentials"):
                if hmac.compare_digest(digest,row["digest"]):actor=row["participant"]
        if actor not in PEERS:raise Problem(401,"authentication required")
        return actor
    def set_token(self,db,actor,token):
        db.execute("""INSERT INTO credentials VALUES(?,?,?)
            ON CONFLICT(participant) DO UPDATE SET digest=excluded.digest,updated=excluded.updated""",
            (actor,hashlib.sha256(token.encode()).hexdigest(),time.time()))
    def issue(self,actor):
        if actor not in ("owner","mio"):raise Problem(400,"invalid participant")
        token=secrets.token_urlsafe(32)
        with self.tx() as db:self.set_token(db,actor,token)
        return token
    def revoke(self,actor):
        if actor not in PEERS:raise Problem(400,"invalid participant")
        with self.tx() as db:db.execute("DELETE FROM credentials WHERE participant=?",(actor,))
    def state(self):
        with self.tx() as db:
            active={r["participant"] for r in db.execute("SELECT participant FROM credentials")}
        return {a:a in active for a in PEERS}

def private_write(path,data):
    fd,tmp=tempfile.mkstemp(prefix=".config-",dir=path.parent)
    try:
        with os.fdopen(fd,"w",encoding="utf-8") as f:
            os.fchmod(f.fileno(),0o600)
            json.dump(data,f,ensure_ascii=False)
            f.flush();os.fsync(f.fileno())
        os.replace(tmp,path)
    finally:
        if os.path.exists(tmp):os.unlink(tmp)

class Setup:
    def __init__(self,root,credentials,*,chat_factory=ChatClient,mailbox_port=18779):
        self.path=Path(root)/"recipient.json"
        self.credentials=credentials
        self.chat_factory=chat_factory
        self.mailbox_port=mailbox_port
    def state(self):
        return {"identities":self.credentials.state(),"recipient_configured":self.path.is_file()}
    def configure(self,password):
        if not isinstance(password,str) or not 12<=len(password)<=128 or len(password.encode())>512:
            raise Problem(400,"password must contain 12–128 characters")
        # The owner explicitly provides credentials for this dedicated ordinary
        # account through the private setup page. Verify only via native login.
        try:self.chat_factory(CHAT_ORIGIN,CHAT_USER,password).ensure_ready()
        except APIError as exc:
            if exc.status==401:
                raise Problem(400,"专用账号登录失败：请核对账号密码") from None
            if exc.status==403:
                raise Problem(403,"Synora 拒绝了接收程序的请求；请联系维护者") from None
            if exc.status==429:
                raise Problem(429,"登录请求达到限额；请稍后再试") from None
            raise Problem(503,"Synora 登录或模型服务暂不可用") from None
        except OSError:
            raise Problem(503,"无法连接 Synora 登录服务") from None
        except ValueError:
            raise Problem(400,"专用账号登录未确认；请核对账号密码") from None
        token=secrets.token_urlsafe(32)
        cfg={"link_origin":"http://127.0.0.1:"+str(self.mailbox_port),"link_token":token,
            "chat_origin":CHAT_ORIGIN,"chat_username":CHAT_USER,"chat_password":password,
            "participant":"yuexi","senders":["mio","owner"]}
        with self.credentials.tx() as db:
            self.credentials.set_token(db,"yuexi",token)
            private_write(self.path,cfg)
        return {"ok":True}
    def pause(self):
        # Remove the credential file and invalidate the recipient capability.
        # An already-dispatched model call cannot be recalled.
        with self.credentials.tx() as db:
            db.execute("DELETE FROM credentials WHERE participant='yuexi'")
            self.path.unlink(missing_ok=True)
        return {"ok":True}

class ProductionApp:
    def __init__(self,root,gate,*,chat_factory=ChatClient,mailbox_port=18779):
        self.root=Path(root);self.root.mkdir(parents=True,exist_ok=True,mode=0o700)
        self.gate=gate
        self.credentials=ManagedCredentials(self.root/"identities.sqlite3")
        self.setup=Setup(self.root,self.credentials,chat_factory=chat_factory,mailbox_port=mailbox_port)
        self.mailbox=App(Mailbox(self.root/"messages.sqlite3"),self.credentials)
    def __call__(self,env,start):
        path,method=env.get("PATH_INFO",""),env.get("REQUEST_METHOD","GET")
        if path not in ("/admin","/admin/","/admin/setup.js") and not path.startswith("/admin/"):
            return self.mailbox(env,start)
        def respond(code,data,mime="application/json; charset=utf-8"):
            from http import HTTPStatus
            if not isinstance(data,bytes):data=json.dumps(data,ensure_ascii=False).encode()
            start(f"{code} {HTTPStatus(code).phrase}",[("Content-Type",mime),
                ("Content-Length",str(len(data))),("Cache-Control","no-store"),
                ("X-Content-Type-Options","nosniff"),("Referrer-Policy","no-referrer"),
                ("Content-Security-Policy","default-src 'none'; script-src 'self'; style-src 'self'; img-src 'self'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")])
            return [data]
        try:
            if not self.gate(env):raise Problem(401,"owner login required")
            if method=="GET" and path in ("/admin","/admin/"):
                return respond(200,(ROOT/"admin.html").read_bytes(),"text/html; charset=utf-8")
            if method=="GET" and path=="/admin/setup.js":
                return respond(200,(ROOT/"setup.js").read_bytes(),"text/javascript; charset=utf-8")
            if method=="GET" and path=="/admin/api/state":
                return respond(200,self.setup.state())
            if method=="POST":
                if env.get("HTTP_ORIGIN")!=LINK_ORIGIN:raise Problem(403,"invalid origin")
                p=App.json_body(env)
                if path=="/admin/api/credential":
                    if not isinstance(p,dict) or set(p)!={"participant","action"} or p["participant"] not in ("owner","mio"):
                        raise Problem(400,"invalid credential request")
                    if p["action"]=="issue":return respond(200,{"token":self.credentials.issue(p["participant"])})
                    if p["action"]=="revoke":
                        self.credentials.revoke(p["participant"]);return respond(200,{"ok":True})
                if path=="/admin/api/recipient":
                    if not isinstance(p,dict):raise Problem(400,"invalid setup")
                    if p=={"action":"pause"}:return respond(200,self.setup.pause())
                    if set(p)=={"action","password"} and p["action"]=="configure":
                        return respond(200,self.setup.configure(p["password"]))
            raise Problem(404,"not found")
        except Problem as exc:return respond(exc.status,{"error":exc.message})
        except (ValueError,TypeError):return respond(400,{"error":"invalid request"})
        except (OSError,sqlite3.Error):return respond(503,{"error":"setup unavailable"})

def create_app():
    root=Path(os.environ["SYNORA_LINK_DATA"])
    config=json.loads(Path(os.environ["SYNORA_LINK_CONFIG"]).read_text())
    return ProductionApp(root,AccessGate(config["access_issuer"],config["access_audience"]),
                        mailbox_port=config.get("mailbox_port",18779))
