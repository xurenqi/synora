import io,json,re,tempfile,unittest
from rebuild.chat import Chat,make_app
from rebuild.local_accounts import LocalAccounts,mount,COOKIE

ADMIN="https://admin.example.test"
LOCAL="https://local.example.test"
PW="InitialFixture12!"
NEW="ChangedFixture34!"
RESET="ResetFixture567!"

class LocalAccountTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.chat=Chat(self.tmp.name,[])
        self.accounts=LocalAccounts(self.chat.store)
        self.app=self.build(self.accounts)

    def build(self,accounts):
        # Test-only principal: production continues to verify the signed token.
        def principal(e):return ("email-owner",True) if e.get("test_admin") else ("email-friend",False) if e.get("test_friend") else None
        existing=make_app(self.chat,lambda e:None,ADMIN,verified_principal=principal,account_ui="admin")
        native=make_app(self.chat,lambda e:None,LOCAL,verified_principal=accounts.authenticate,account_ui="native")
        return mount(existing,native,accounts,principal,ADMIN,LOCAL)

    def call(self,path,body=None,*,host=LOCAL,origin=None,admin=False,friend=False,session=None,omit_origin=False,referer=None,fetch_site=None):
        data=json.dumps(body).encode() if body is not None else b""
        env={"PATH_INFO":path,"REQUEST_METHOD":"POST" if body is not None else "GET","HTTP_HOST":host.split("://")[1],
            "HTTP_ORIGIN":host if origin is None else origin,"CONTENT_TYPE":"application/json",
            "CONTENT_LENGTH":str(len(data)),"wsgi.input":io.BytesIO(data),"test_admin":admin,"test_friend":friend}
        if omit_origin:env.pop("HTTP_ORIGIN",None)
        if referer is not None:env["HTTP_REFERER"]=referer
        if fetch_site is not None:env["HTTP_SEC_FETCH_SITE"]=fetch_site
        if session:env["HTTP_COOKIE"]=session
        result=[]
        raw=b"".join(self.app(env,lambda s,h:result.append((s,dict(h)))))
        status,headers=result[0]
        return int(status.split()[0]),headers,raw.decode()

    def create(self,name="friend-one"):
        s,h,b=self.call("/api/admin/accounts",{"action":"create","username":name,"password":PW},host=ADMIN,admin=True)
        self.assertEqual(s,201,b)
        self.assertNotIn(PW,b)

    def login(self,name="friend-one",pw=PW):
        s,h,b=self.call("/api/account/login",{"username":name,"password":pw})
        self.assertEqual(s,200,b)
        for field in ("HttpOnly","Secure","SameSite=Strict","Path=/"):
            self.assertIn(field,h["Set-Cookie"])
        self.assertNotIn("Domain=",h["Set-Cookie"])
        self.assertNotIn(h["Set-Cookie"].split(";")[0].split("=")[1],b)
        return h["Set-Cookie"].split(";")[0]

    def test_admin_only_and_origin(self):
        self.assertEqual(self.call("/")[0],200)
        self.assertIn("账号登录",self.call("/")[2])
        self.assertEqual(self.call("/",host=ADMIN)[0],401)
        self.assertEqual(self.call("/api/sessions")[0],401)
        for host,admin,friend,origin in [(ADMIN,False,False,ADMIN),(ADMIN,False,True,ADMIN),(LOCAL,True,False,LOCAL),(ADMIN,True,False,"https://bad.test")]:
            self.assertEqual(self.call("/api/admin/accounts",{"action":"create","username":"test-user","password":PW},host=host,admin=admin,friend=friend,origin=origin)[0],403)
        self.create()
        self.assertEqual(self.call("/api/admin/accounts",host=ADMIN,admin=True)[0],200)
        self.assertNotIn("verifier",self.call("/api/admin/accounts",host=ADMIN,admin=True)[2])
        self.assertEqual(self.call("/api/admin/accounts",{"action":"create","username":"friend-one","password":PW},host=ADMIN,admin=True)[0],400)
        self.assertEqual(self.call("/api/account/login",{"username":"friend-one","password":PW},origin="https://bad.test")[0],403)

    def test_native_login_verified_referer_fallback(self):
        self.create()
        body={"username":"friend-one","password":PW}
        path="/api/account/login"
        self.assertEqual(self.call("/login")[1]["Referrer-Policy"],"same-origin")
        self.assertEqual(self.call("/admin/accounts",host=ADMIN,admin=True)[1]["Referrer-Policy"],"no-referrer")
        for ref in (LOCAL+"/login",LOCAL+":443/"):
            self.assertEqual(self.call(path,body,omit_origin=True,referer=ref)[0],200)
        for ref in (None,"",LOCAL+".evil.test/", "http://local.example.test/",LOCAL+":444/",LOCAL+":0/", "https://evil.test/?next="+LOCAL,"https://user@local.example.test/",LOCAL+"/#bad",LOCAL+"\\@evil.test/"):
            self.assertEqual(self.call(path,body,omit_origin=True,referer=ref)[0],403,ref)
        for origin in ("null","","https://evil.test"):
            self.assertEqual(self.call(path,body,origin=origin,referer=LOCAL+"/login")[0],403)
        for site in ("cross-site","same-site"):
            self.assertEqual(self.call(path,body,omit_origin=True,referer=LOCAL+"/login",fetch_site=site)[0],403)
        token=self.login()
        self.assertEqual(self.call("/api/account/logout",{},session=token,omit_origin=True,referer=LOCAL+"/account")[0],403)
        self.assertEqual(self.call("/api/admin/accounts",{"action":"reset","username":"friend-one","password":RESET},host=ADMIN,admin=True,omit_origin=True,referer=ADMIN+"/admin/accounts")[0],403)
        self.assertEqual(self.call(path,body,omit_origin=True,referer=LOCAL+"/login",fetch_site="same-origin")[0],200)

    def test_browser_bound_login_page_token(self):
        self.create()
        status,headers,html=self.call("/login")
        self.assertEqual(status,200)
        csrf=re.search(r'name="csrf" value="([a-f0-9]{64})"',html).group(1)
        cookie=headers["Set-Cookie"]
        self.assertIn("__Host-synora_login_csrf="+csrf,cookie)
        for attr in ("Secure","HttpOnly","SameSite=Strict","Path=/","Max-Age=600"):
            self.assertIn(attr,cookie)
        session=cookie.split(";")[0]
        body={"username":"friend-one","password":PW,"csrf":csrf}
        path="/api/account/login"
        self.assertEqual(self.call(path,body,omit_origin=True,session=session)[0],200)
        self.assertEqual(self.call(path,body,origin="null",session=session)[0],200)
        self.assertEqual(self.call(path,body,origin="",session=session)[0],200)
        self.assertEqual(self.call(path,body,omit_origin=True)[0],403)
        self.assertEqual(self.call(path,{**body,"csrf":"0"*64},omit_origin=True,session=session)[0],403)
        self.assertEqual(self.call(path,body,origin="https://evil.test",session=session)[0],403)
        self.assertEqual(self.call(path,body,omit_origin=True,referer="https://evil.test/",session=session)[0],403)
        self.assertEqual(self.call(path,body,omit_origin=True,fetch_site="cross-site",session=session)[0],403)
        self.assertEqual(self.call("/api/admin/accounts",{"action":"reset","username":"friend-one","password":RESET,"csrf":csrf},host=ADMIN,admin=True,omit_origin=True,session=session)[0],403)
        self.assertEqual(self.call("/api/account/logout",{"csrf":csrf},omit_origin=True,session=session)[0],403)

    def test_isolation_and_existing_identity(self):
        self.create("friend-one");self.create("friend-two")
        a=self.login();b=self.login("friend-two")
        self.assertEqual(self.call("/admin",session=a,admin=True)[0],403)
        self.assertEqual(self.call("/api/ace",session=a)[0],403)
        self.assertEqual(self.call("/api/sessions",host=ADMIN,session=a)[0],401)
        self.assertEqual(self.call("/api/sessions",host=LOCAL,admin=True)[0],401)
        self.assertEqual(self.call("/api/sessions",host=ADMIN,friend=True)[0],200)
        self.assertIn('data-local-account="true"',self.call("/",session=a)[2])
        self.assertIn('id="environment-privacy"',self.call("/account",session=a)[2])
        self.assertNotIn('id="environment-open"',self.call("/",session=a)[2])
        self.assertIn('data-local-accounts-admin="true"',self.call("/admin",host=ADMIN,admin=True)[2])
        s,h,body=self.call("/api/sessions",{"title":"fixture"},session=a)
        self.assertEqual(s,201,body);sid=json.loads(body)["id"]
        self.assertEqual(self.call("/api/history/"+sid,session=a)[0],200)
        self.assertEqual(self.call("/api/history/"+sid,session=b)[0],404)
        self.assertEqual(self.call("/api/history/"+sid,host=ADMIN,admin=True)[0],404)
        self.assertEqual(self.call("/api/sessions",session=COOKIE+"="+"0"*64)[0],401)
        self.app=self.build(LocalAccounts(self.chat.store))
        self.assertEqual(self.call("/api/history/"+sid,session=a)[0],200)

    def test_change_reset_logout_and_stable_history(self):
        self.create();a=self.login();b=self.login()
        s,h,body=self.call("/api/sessions",{"title":"keep"},session=a);sid=json.loads(body)["id"]
        self.assertEqual(self.call("/api/account/change",{"old":"wrong","new":NEW},session=a)[0],403)
        self.assertEqual(self.call("/api/account/change",{"old":PW,"new":NEW},session=a)[0],200)
        for cookie in (a,b):self.assertEqual(self.call("/api/sessions",session=cookie)[0],401)
        self.assertEqual(self.call("/api/account/login",{"username":"friend-one","password":PW})[0],401)
        c=self.login(pw=NEW);self.assertEqual(self.call("/api/history/"+sid,session=c)[0],200)
        self.assertEqual(self.call("/api/admin/accounts",{"action":"reset","username":"friend-one","password":RESET},host=ADMIN,admin=True)[0],200)
        self.assertEqual(self.call("/api/sessions",session=c)[0],401)
        d=self.login(pw=RESET)
        self.assertEqual(self.call("/api/history/"+sid,session=d)[0],200)
        self.assertEqual(self.call("/api/account/logout",{},session=d)[0],200)
        self.assertEqual(self.call("/api/sessions",session=d)[0],401)

    def test_rate_limit(self):
        self.create()
        for i in range(8):
            self.assertEqual(self.call("/api/account/login",{"username":"friend-one","password":"bad"})[0],401)
        self.assertEqual(self.call("/api/account/login",{"username":"friend-one","password":PW})[0],429)
        self.assertEqual(self.call("/api/admin/accounts",{"action":"reset","username":"friend-one","password":RESET},host=ADMIN,admin=True)[0],200)
        self.login(pw=RESET)

if __name__=="__main__":unittest.main()
