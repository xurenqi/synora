"""Application-owned password identities and revocable sessions.

Native identities are always ordinary users. The existing signed Access
principal remains the only administrator. Neither email nor username is
used to infer or merge an existing identity.
"""
from __future__ import annotations
import hashlib
import hmac
import html
import json
import re
import secrets
import time
import uuid
from http.cookies import SimpleCookie, CookieError
from urllib.parse import urlsplit

COOKIE = "__Host-synora_session"
TTL = 7 * 86400
ITERATIONS = 600_000
NAME = re.compile(r"[a-z0-9][a-z0-9_.@+-]{2,63}\Z", re.ASCII)
TOKEN = re.compile(r"[a-f0-9]{64}\Z")
PAGE_STYLE = """body{font:16px system-ui,sans-serif;background:#f5f7fb;color:#263345;margin:0;padding:24px}main{max-width:480px;margin:6vh auto;background:white;border:1px solid #dbe1eb;border-radius:16px;padding:24px}h1{font-size:24px}label{display:block;margin:14px 0 6px}input,button{box-sizing:border-box;font:inherit;padding:12px;border:1px solid #bac5d4;border-radius:8px;width:100%}button{background:#344e82;color:white;cursor:pointer;margin:12px 0}a{color:#344e82}p,small{line-height:1.6}li{margin:8px 0;overflow-wrap:anywhere}#status{white-space:pre-wrap}hr{border:0;border-top:1px solid #dbe1eb;margin:24px 0}"""
PAGE_SCRIPT = """async function post(path,body){let r=await fetch(path,{method:'POST',headers:{'Content-Type':'application/json'},body:JSON.stringify(body)});let d=await r.json();if(!r.ok)throw Error(d.error||'请求失败');return d;}const status=document.getElementById('status');function bind(id,fn){document.getElementById(id).addEventListener('submit',async e=>{e.preventDefault();let f=e.currentTarget,b=f.querySelector('button');b.disabled=true;status.textContent='';try{await fn(Object.fromEntries(new FormData(f)),f);}catch(e){status.textContent=e.message;}finally{for(let i of f.querySelectorAll('input[type=password]'))i.value='';b.disabled=false;}});}"""

def username(value):
    if not isinstance(value, str):
        raise ValueError("账号格式不正确")
    value=value.strip().lower()
    if not NAME.fullmatch(value):
        raise ValueError("账号需为3–64位字母、数字或常见符号")
    return value

def password(value, *, new=True):
    if not isinstance(value,str) or not (12 if new else 1)<=len(value)<=128 or len(value.encode("utf-8"))>512:
        raise ValueError("密码需为12–128个字符" if new else "账号或密码错误")
    return value

def derive(value,salt,iterations=ITERATIONS):
    return hashlib.pbkdf2_hmac("sha256",value.encode("utf-8"),salt,iterations)

def digest(token):
    return hashlib.sha256(token.encode("ascii")).digest()

class LocalAccounts:
    def __init__(self,store):
        self.store=store
        with store.transaction() as db:
            db.execute("""CREATE TABLE IF NOT EXISTS rebuild_local_accounts(
                id TEXT PRIMARY KEY, username TEXT UNIQUE NOT NULL, salt BLOB NOT NULL,
                verifier BLOB NOT NULL, iterations INTEGER NOT NULL, revision INTEGER NOT NULL,
                created REAL NOT NULL)""")
            db.execute("""CREATE TABLE IF NOT EXISTS rebuild_local_sessions(
                digest BLOB PRIMARY KEY, account TEXT NOT NULL REFERENCES rebuild_local_accounts(id),
                expires REAL NOT NULL, revision INTEGER NOT NULL)""")
            db.execute("""CREATE INDEX IF NOT EXISTS rebuild_local_sessions_account
                ON rebuild_local_sessions(account)""")
            db.execute("""CREATE TABLE IF NOT EXISTS rebuild_local_rate(
                scope TEXT PRIMARY KEY, count INTEGER NOT NULL, expires REAL NOT NULL)""")

    def list(self):
        with self.store.transaction(write=False) as db:
            return [{"username":r["username"]} for r in db.execute(
                "SELECT username FROM rebuild_local_accounts ORDER BY username")]

    def create(self,name,value):
        name=username(name);value=password(value);salt=secrets.token_bytes(16)
        verifier=derive(value,salt);mid="local:"+uuid.uuid4().hex
        with self.store.transaction() as db:
            if db.execute("SELECT 1 FROM rebuild_local_accounts WHERE username=?",(name,)).fetchone():
                raise ValueError("账号已存在")
            db.execute("INSERT INTO rebuild_local_accounts VALUES(?,?,?,?,?,?,?)",
                (mid,name,salt,verifier,ITERATIONS,1,time.time()))
        return {"username":name}

    def _replace(self,db,account,revision,salt,verifier):
        changed=db.execute("""UPDATE rebuild_local_accounts
            SET salt=?,verifier=?,iterations=?,revision=revision+1 WHERE id=? AND revision=?""",
            (salt,verifier,ITERATIONS,account,revision)).rowcount
        if changed!=1:raise ValueError("账号已变更，请重新操作")
        db.execute("DELETE FROM rebuild_local_sessions WHERE account=?",(account,))
        db.execute("DELETE FROM rebuild_local_rate WHERE scope=?",(account,))

    def reset(self,name,value):
        name=username(name);value=password(value);salt=secrets.token_bytes(16)
        verifier=derive(value,salt)
        with self.store.transaction() as db:
            row=db.execute("SELECT id,revision FROM rebuild_local_accounts WHERE username=?",(name,)).fetchone()
            if not row:raise ValueError("账号不存在")
            self._replace(db,row["id"],row["revision"],salt,verifier)
        return {"ok":True}

    @staticmethod
    def _charge(db,scope,limit,window,now):
        row=db.execute("SELECT count,expires FROM rebuild_local_rate WHERE scope=?",(scope,)).fetchone()
        if row and row["expires"]>now:
            if row["count"]>=limit:return False
            db.execute("UPDATE rebuild_local_rate SET count=count+1 WHERE scope=?",(scope,))
        else:
            db.execute("""INSERT INTO rebuild_local_rate VALUES(?,?,?)
                ON CONFLICT(scope) DO UPDATE SET count=excluded.count,expires=excluded.expires""",
                (scope,1,now+window))
        return True

    def login(self,name,value):
        try:name=username(name);value=password(value,new=False)
        except ValueError:raise PermissionError("账号或密码错误")
        now=time.time()
        with self.store.transaction() as db:
            db.execute("DELETE FROM rebuild_local_rate WHERE expires<=?",(now,))
            if not self._charge(db,"global",40,60,now):return None,True
            row=db.execute("SELECT * FROM rebuild_local_accounts WHERE username=?",(name,)).fetchone()
            if row and not self._charge(db,row["id"],8,900,now):return None,True
        computed=derive(value,row["salt"] if row else bytes(16),row["iterations"] if row else ITERATIONS)
        if not row or not hmac.compare_digest(computed,row["verifier"]):return None,False
        token=secrets.token_hex(32)
        with self.store.transaction() as db:
            check=db.execute("SELECT revision FROM rebuild_local_accounts WHERE id=?",(row["id"],)).fetchone()
            if not check or check["revision"]!=row["revision"]:return None,False
            db.execute("DELETE FROM rebuild_local_sessions WHERE expires<=?",(now,))
            db.execute("""DELETE FROM rebuild_local_sessions WHERE account=? AND digest NOT IN
                (SELECT digest FROM rebuild_local_sessions WHERE account=? ORDER BY expires DESC LIMIT 9)""",
                (row["id"],row["id"]))
            db.execute("INSERT INTO rebuild_local_sessions VALUES(?,?,?,?)",
                (digest(token),row["id"],now+TTL,row["revision"]))
            db.execute("DELETE FROM rebuild_local_rate WHERE scope=?",(row["id"],))
        return token,False

    @staticmethod
    def token(env):
        raw=env.get("HTTP_COOKIE","")
        if not isinstance(raw,str) or len(raw)>8192:return None
        try:
            c=SimpleCookie();c.load(raw);v=c.get(COOKIE)
            return v.value if v and TOKEN.fullmatch(v.value) else None
        except (CookieError,ValueError):return None

    def session(self,env):
        token=self.token(env)
        if not token:return None
        with self.store.transaction(write=False) as db:
            row=db.execute("""SELECT a.id,a.username,a.revision FROM rebuild_local_sessions s
                JOIN rebuild_local_accounts a ON a.id=s.account
                WHERE s.digest=? AND s.expires>? AND s.revision=a.revision""",
                (digest(token),time.time())).fetchone()
            return dict(row) if row else None

    def authenticate(self,env):
        row=self.session(env)
        return (row["id"],False) if row else None

    def change(self,env,old,new):
        old=password(old,new=False);new=password(new);row=self.session(env)
        if not row:raise PermissionError("请重新登录")
        with self.store.transaction() as db:
            now=time.time()
            if not self._charge(db,"global",40,60,now) or not self._charge(db,row["id"],8,900,now):
                raise PermissionError("尝试次数过多，请稍后再试")
            record=db.execute("SELECT * FROM rebuild_local_accounts WHERE id=?",(row["id"],)).fetchone()
        if not record or record["revision"]!=row["revision"] or not hmac.compare_digest(
            derive(old,record["salt"],record["iterations"]),record["verifier"]):
            raise PermissionError("当前密码错误")
        salt=secrets.token_bytes(16);verifier=derive(new,salt)
        with self.store.transaction() as db:
            self._replace(db,row["id"],row["revision"],salt,verifier)
        return {"ok":True}

    def logout(self,env):
        token=self.token(env)
        if token:
            with self.store.transaction() as db:
                db.execute("DELETE FROM rebuild_local_sessions WHERE digest=?",(digest(token),))

def cookie(token=None):
    return COOKIE+"="+(token or "")+"; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age="+str(TTL if token else 0)

LOGIN_CSRF_COOKIE = "__Host-synora_login_csrf"
LOGIN_CSRF_TTL = 600

def login_csrf_cookie(token=None):
    return LOGIN_CSRF_COOKIE+"="+(token or "")+"; Path=/; Secure; HttpOnly; SameSite=Strict; Max-Age="+str(LOGIN_CSRF_TTL if token else 0)

def login_csrf_valid(env, body):
    value=body.get("csrf")
    if not isinstance(value,str) or not TOKEN.fullmatch(value):return False
    try:
        cookies=SimpleCookie()
        cookies.load(env.get("HTTP_COOKIE",""))
        item=cookies.get(LOGIN_CSRF_COOKIE)
        return item is not None and TOKEN.fullmatch(item.value) is not None and hmac.compare_digest(item.value,value)
    except (CookieError,ValueError,TypeError):
        return False

def origin_host(value):
    u=urlsplit(value)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.path or u.query or u.fragment:
        raise ValueError("HTTPS origin required")
    return u.netloc.lower()

def respond(start,status,body,*,page=False,extra=(),referrer_policy="no-referrer"):
    data=body.encode("utf-8") if page else json.dumps(body,ensure_ascii=False).encode("utf-8")
    start(status,[("Content-Type","text/html; charset=utf-8" if page else "application/json; charset=utf-8"),
        ("Content-Length",str(len(data))),("Cache-Control","no-store"),("X-Content-Type-Options","nosniff"),
        ("Referrer-Policy",referrer_policy),("Content-Security-Policy",
        "default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; frame-ancestors 'none'; base-uri 'none'; form-action 'self'"),*extra])
    return [data]

def page(title,body,script):
    return '<!doctype html><html lang="zh-CN"><meta charset="utf-8"><meta name="viewport" content="width=device-width,initial-scale=1"><title>'+title+'</title><style>'+PAGE_STYLE+'</style><main><h1>'+title+'</h1>'+body+'<p id="status" role="status"></p></main><script>'+PAGE_SCRIPT+script+'</script></html>'

def field(name,label,kind="text",auto="off"):
    return '<label for="'+name+'">'+label+'</label><input id="'+name+'" name="'+name+'" type="'+kind+'" autocomplete="'+auto+'" required maxlength="'+("128" if kind=="password" else "64")+'">'

def environment_privacy_parts():
    body = ('<hr><h2>隐私说明</h2><h3>联网查询</h3><p>本会话允许联网的设置在关闭前持续有效。'
        '需要查询时，必要搜索词将发送至外部服务，请勿含私人信息。</p>'
        '<h3>天气与环境</h3><p>Synora 默认使用中国大陆网络出口推断的粗略城市，'
        '辅助当前天气与环境感知。默认自动，可在此关闭；可能与实际所在城市不同。不使用 GPS，应用不读取原始访客 IP，'
        '不建立定位历史。仅向 Open-Meteo 提供城市名和约 0.1° 的城市中心坐标，不发送账号或聊天。'
        '明确指定城市的天气查询不受此设置影响。</p>'
        '<form id="environment-privacy"><label><input name="auto" type="checkbox" '
        'style="width:auto" disabled>允许使用粗略城市信息</label>'
        '<button disabled>保存隐私偏好</button></form><p id="environment-privacy-note"></p>'
        '<small>气象来源：Open-Meteo（CC BY 4.0）</small>')
    script = """const envForm=document.getElementById('environment-privacy');
const envCheck=envForm.elements.auto,envSave=envForm.querySelector('button'),envNote=document.getElementById('environment-privacy-note');
async function refreshEnvironmentPrivacy(){
 const r=await fetch('/api/environment');const x=await r.json();
 if(!r.ok)throw Error(x.error||'无法读取隐私偏好');
 envCheck.checked=x.mode==='auto'||x.mode==='manual';
 envCheck.disabled=false;envSave.disabled=false;
 envNote.textContent=x.mode==='manual'?'此前手动指定的城市仍有效；保存会改为自动或关闭。':x.auto_available?'':'自动城市来源尚未启用。';
}
bind('environment-privacy',async()=>{await post('/api/environment',{mode:envCheck.checked?'auto':'off',city:'',country:''});await refreshEnvironmentPrivacy();status.textContent='隐私偏好已保存';});
refreshEnvironmentPrivacy().catch(e=>envNote.textContent=e.message);"""
    return body,script


def mount(existing,native,accounts,access_principal,access_origin,local_origin):
    """Two explicit HTTPS origins; never accept a local password as admin."""
    access_host=origin_host(access_origin);local_host=origin_host(local_origin)
    if access_host==local_host:raise ValueError("independent native login origin required")
    login=page("Synora · 账号登录",
        '<p>使用管理员分配的账号和密码。</p><form method="post" id="login">'+field("username","账号",auto="username")+field("password","密码","password","current-password")+'<input type="hidden" name="csrf" value="__LOGIN_CSRF_PLACEHOLDER__"><button>登录</button></form><a href="'+html.escape(access_origin,quote=True)+'/">邮箱登录</a>',
        "bind('login',async d=>{await post('/api/account/login',d);location.replace('/');});")
    privacy_body,privacy_script=environment_privacy_parts()
    account=page("我的账号",'<a href="/">返回聊天</a><form method="post" id="change">'+field("old","当前密码","password","current-password")+field("new","新密码（至少12字符）","password","new-password")+'<button>修改密码</button></form><form method="post" id="logout"><button>退出登录</button></form>'+privacy_body,
        "bind('change',async d=>{await post('/api/account/change',d);location.replace('/login');});bind('logout',async()=>{await post('/api/account/logout',{});location.replace('/login');});"+privacy_script)
    admin=page("账号密码管理",'<a href="/admin">返回后台</a><p>创建普通账号，不需要邮箱。初始密码请私下交给朋友；密码不可查看，只能重置。</p><form method="post" id="create">'+field("username","账号")+field("password","初始密码（至少12字符）","password","new-password")+'<button>创建账号</button></form><hr><h2>已有账号</h2><ul id="list"></ul><form method="post" id="reset">'+field("resetname","要重置的账号")+field("resetpassword","新密码（至少12字符）","password","new-password")+'<button>重置密码</button></form><p>密码重置后原会话失效。</p><a href="'+html.escape(local_origin,quote=True)+'/login">朋友密码登录入口</a>',
        "async function refresh(){let r=await fetch('/api/admin/accounts');let d=await r.json();if(!r.ok)throw Error(d.error||'请求失败');let list=document.getElementById('list');list.replaceChildren();for(let a of d.accounts){let li=document.createElement('li');li.textContent=a.username;list.append(li);}}refresh().catch(e=>status.textContent=e.message);bind('create',async(d,f)=>{await post('/api/admin/accounts',{action:'create',...d});status.textContent='账号已创建';f.reset();await refresh();});bind('reset',async(d,f)=>{await post('/api/admin/accounts',{action:'reset',username:d.resetname,password:d.resetpassword});status.textContent='密码已重置';f.reset();});")
    def request(env,expected,*,login=False):
        origin=env.get("HTTP_ORIGIN")
        valid=origin==expected
        fallback=False
        if login:
            if env.get("HTTP_SEC_FETCH_SITE") in ("cross-site","same-site"):
                raise PermissionError("请求来自其他网站，请直接打开登录网址")
            if origin in (None,"","null"):
                referer=env.get("HTTP_REFERER","")
                if referer:
                    try:
                        u=urlsplit(referer)
                        target=urlsplit(expected)
                        same=(not any(ord(c)<=32 or ord(c)==127 or c==chr(92) for c in referer)
                              and u.scheme==target.scheme and u.hostname==target.hostname
                              and (443 if u.port is None else u.port)==(443 if target.port is None else target.port)
                              and u.username is None and u.password is None and not u.fragment)
                    except (ValueError,TypeError):
                        same=False
                    if not same:raise PermissionError("请求来源网址不正确")
                    valid=origin is None
                # Opaque/missing origin is not evidence of a different site.
                # A browser-bound page token can prove same-origin access.
                fallback=not valid
            elif not valid:
                raise PermissionError("请求来源域名不正确，请直接打开登录网址")
        if not valid and not fallback:raise PermissionError("请求来源不正确，请使用系统浏览器直接打开登录网址")
        if env.get("CONTENT_TYPE","").split(";")[0]!="application/json":raise ValueError("需要 JSON")
        n=int(env.get("CONTENT_LENGTH") or 0)
        if not 0<n<=4096:raise ValueError("请求过大或为空")
        body=json.loads(env["wsgi.input"].read(n))
        if not isinstance(body,dict):raise ValueError("无效请求")
        if fallback and not login_csrf_valid(env,body):raise PermissionError("登录页面验证已失效，请刷新页面并允许Cookie后重试")
        return body
    def app(env,start):
        host=env.get("HTTP_HOST","").lower();path=env.get("PATH_INFO","");method=env.get("REQUEST_METHOD","GET")
        def send(status,body,**kw):return respond(start,status,body,**kw)
        try:
            if host==local_host:
                if path.startswith("/admin") or path.startswith("/api/admin/"):return send("403 Forbidden",{"error":"普通账号不能访问后台"})
                if method=="GET" and path in ("/","/login"):
                    authenticated=accounts.session(env)
                    if not authenticated:
                        csrf=secrets.token_hex(32)
                        return send("200 OK",login.replace("__LOGIN_CSRF_PLACEHOLDER__",csrf),page=True,referrer_policy="same-origin",extra=(("Set-Cookie",login_csrf_cookie(csrf)),))
                    if path=="/login":return send("303 See Other",{},extra=(("Location","/"),))
                    return native(env,start)
                if method=="GET" and path=="/account":
                    if not accounts.session(env):return send("303 See Other",{},extra=(("Location","/login"),))
                    return send("200 OK",account,page=True)
                if method=="POST" and path in ("/api/account/login","/api/account/change","/api/account/logout"):
                    d=request(env,local_origin,login=path=="/api/account/login")
                    if path.endswith("/login"):
                        token,limited=accounts.login(d["username"],d["password"])
                        if limited:return send("429 Too Many Requests",{"error":"尝试次数过多，请稍后再试"})
                        if not token:return send("401 Unauthorized",{"error":"账号或密码错误"})
                        return send("200 OK",{"ok":True},extra=(("Set-Cookie",login_csrf_cookie()),("Set-Cookie",cookie(token))))
                    if not accounts.session(env):return send("401 Unauthorized",{"error":"请重新登录"})
                    if path.endswith("/change"):accounts.change(env,d["old"],d["new"])
                    else:accounts.logout(env)
                    return send("200 OK",{"ok":True},extra=(("Set-Cookie",cookie()),))
                return native(env,start)
            if path in ("/admin/accounts","/api/admin/accounts"):
                if host!=access_host:return send("403 Forbidden",{"error":"请求域名不正确"})
                principal=access_principal(env)
                if not principal or principal[1] is not True:return send("403 Forbidden",{"error":"需要管理员身份"})
                if method=="GET":
                    if path=="/admin/accounts":return send("200 OK",admin,page=True)
                    return send("200 OK",{"accounts":accounts.list()})
                if method=="POST" and path=="/api/admin/accounts":
                    d=request(env,access_origin)
                    if d.get("action")=="create":return send("201 Created",accounts.create(d["username"],d["password"]))
                    if d.get("action")=="reset":return send("200 OK",accounts.reset(d["username"],d["password"]))
                    raise ValueError("无效操作")
                return send("405 Method Not Allowed",{"error":"不支持此请求"})
            return existing(env,start)
        except PermissionError as e:return send("403 Forbidden",{"error":str(e)})
        except (ValueError,TypeError,KeyError):return send("400 Bad Request",{"error":"输入不正确（账号3–64字符，密码12–128字符；或账号已存在）"})
    return app
