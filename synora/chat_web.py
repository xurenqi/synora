"""Separate, loopback-only chat service. Operator provisions identities locally."""
from __future__ import annotations
import argparse
from contextlib import ExitStack
import json
from http.cookies import SimpleCookie, CookieError
from http.server import BaseHTTPRequestHandler, ThreadingHTTPServer
from pathlib import Path
from urllib.parse import urlsplit, parse_qs
from .chat import Chat
from .store import Store, Conflict
from .chat_live import AIUnavailable

UI=Path(__file__).with_name("chat.html")

def make_handler(chat,port,public_origin=None,*,access=None,preview=False,model_setup=None,live=None,choices=None,cognition_review=None):
    if choices is not None and (access is None or live is None or preview):
        raise ValueError("cognition choices require live authenticated chat")
    if live is not None and (access is None or public_origin is None or preview):
        raise ValueError("live chat requires verified HTTPS Access outside preview")
    if model_setup is not None and (access is None or public_origin is None):
        raise ValueError("model setup requires verified Access over HTTPS")
    if access is not None and public_origin is None:
        raise ValueError("Access mode requires an HTTPS origin")
    if cognition_review is not None:
        from .cognition_review import CognitionReview
        if (access is None or public_origin is None or preview
            or not isinstance(cognition_review,CognitionReview)
            or cognition_review.queue.chat.store.path.resolve()!=chat.store.path.resolve()):
            raise ValueError("cognition review requires explicitly bound authenticated host")
    # Public origin is an operator setting. Server still binds loopback only.
    hosts={f"127.0.0.1:{port}",f"localhost:{port}"}
    origins={"http://"+h for h in hosts}
    if public_origin is not None:
        url=urlsplit(public_origin)
        if url.scheme!="https" or not url.hostname or url.username or url.password or url.path or url.query or url.fragment:
            raise ValueError("public origin must be an HTTPS origin without a path")
        hosts={url.netloc}
        origins={public_origin}
    cookie_name="__Host-synora" if public_origin else "synora_local"
    class Handler(BaseHTTPRequestHandler):
        def log_message(self,*args):
            pass  # Never log authorization headers or message content.

        def reply(self,status,body,mime="application/json; charset=utf-8",cookie=None):
            data=body if isinstance(body,bytes) else json.dumps(body,ensure_ascii=False).encode()
            self.send_response(status)
            self.send_header("Content-Type",mime)
            self.send_header("Content-Length",str(len(data)))
            self.send_header("Cache-Control","no-store")
            self.send_header("X-Content-Type-Options","nosniff")
            self.send_header("X-Frame-Options","DENY")
            self.send_header("Referrer-Policy","no-referrer")
            if cookie is not None:
                self.send_header("Set-Cookie",cookie)
            if public_origin:
                self.send_header("Strict-Transport-Security","max-age=31536000")
            self.send_header("Content-Security-Policy","default-src 'none'; script-src 'unsafe-inline'; style-src 'unsafe-inline'; connect-src 'self'; base-uri 'none'; frame-ancestors 'none'; form-action 'none'")
            self.end_headers()
            self.wfile.write(data)

        def credential(self):
            auth=self.headers.get("Authorization")
            if auth is not None:
                if not auth.startswith("Bearer "):
                    raise PermissionError("authentication required")
                return auth[7:]
            cookies=SimpleCookie()
            try:
                cookies.load(self.headers.get("Cookie",""))
                return cookies[cookie_name].value
            except (CookieError,KeyError):
                raise PermissionError("authentication required") from None

        def cookie(self,token,clear=False):
            value=f"{cookie_name}={token}; Path=/; HttpOnly; SameSite=Strict"
            if public_origin:
                value+="; Secure"
            if clear:
                value+="; Max-Age=0"
            return value

        def read_json(self):
            if self.headers.get_content_type()!="application/json" or self.headers.get("Transfer-Encoding"):
                raise ValueError("JSON required")
            lengths=self.headers.get_all("Content-Length") or []
            if len(lengths)!=1 or not 1<=int(lengths[0])<=65536:
                raise ValueError("invalid request size")
            body=json.loads(self.rfile.read(int(lengths[0])))
            if not isinstance(body,dict):
                raise ValueError("object required")
            return body

        def dispatch(self,method):
            try:
                if self.headers.get("Host") not in hosts:
                    self.reply(403,{"error":"invalid host"})
                    return
                if method=="POST" and self.headers.get("Origin") not in origins:
                    self.reply(403,{"error":"invalid origin"})
                    return
                url=urlsplit(self.path)
                if access is not None:
                    try:
                        identity=access.authenticate(self.headers)
                    except PermissionError:
                        self.reply(401,{"error":"Access authentication required"})
                        return
                    if url.path=="/api/login" or url.path=="/api/logout":
                        self.reply(404,{"error":"use Cloudflare Access"})
                        return
                if url.path=="/" and method=="GET":
                    ui=UI.read_bytes()
                    if access is not None:
                        ui=ui.replace(b'<body>',b'<body data-access="true">',1)
                    if preview or live is None:
                        ui=ui.replace(b'<body',b'<body data-preview="true"',1)
                    self.reply(200,ui,"text/html; charset=utf-8")
                    return
                if url.path=="/api/login" and method=="POST":
                    body=self.read_json()
                    if set(body)!={"token"}:
                        raise ValueError("invalid login")
                    token=body["token"]
                    try:
                        identity=chat.authenticate(token)
                    except PermissionError:
                        self.reply(401,{"error":"invalid or expired session"})
                        return
                    self.reply(200,identity,cookie=self.cookie(token))
                    return
                if url.path=="/api/logout" and method=="POST":
                    try:
                        chat.revoke_session(self.credential())
                    except PermissionError:
                        pass
                    self.reply(200,{"ok":True},cookie=self.cookie("",clear=True))
                    return
                if access is None:
                    try:
                        identity=chat.authenticate(self.credential())
                    except PermissionError:
                        self.reply(401,{"error":"invalid or expired session"})
                        return
                member=identity["id"]
                if url.path in ("/settings/models","/api/settings/models"):
                    if model_setup is None:
                        self.reply(404,{"error":"not found"})
                        return
                    if not model_setup.authorized(identity):
                        self.reply(403,{"error":"owner required"})
                        return
                    if url.query:
                        self.reply(400,{"error":"query parameters not allowed"})
                        return
                    if method=="GET" and url.path=="/settings/models":
                        self.reply(200,UI.with_name("model_setup.html").read_bytes(),"text/html; charset=utf-8")
                    elif method=="GET":
                        self.reply(200,model_setup.status())
                    elif method=="POST" and url.path=="/api/settings/models":
                        try:
                            body=self.read_json()
                            if set(body)!={"key","replace"}:
                                raise ValueError("invalid configuration request")
                            result=model_setup.save(body["key"],replace=body["replace"])
                        except (FileExistsError,FileNotFoundError):
                            self.reply(409,{"error":"configuration changed; refresh first"})
                            return
                        except (OSError,ValueError,TypeError,KeyError):
                            self.reply(400,{"error":"could not save configuration"})
                            return
                        self.reply(200,result)
                    else:
                        self.reply(404,{"error":"not found"})
                    return
                if url.path in ("/settings/cognition","/api/settings/cognition"):
                    if cognition_review is None:
                        self.reply(404,{"error":"not found"})
                        return
                    if not cognition_review.allowed(identity):
                        self.reply(403,{"error":"owner review required"})
                        return
                    if url.query:
                        self.reply(400,{"error":"query parameters not allowed"})
                        return
                    if method=="GET" and url.path=="/settings/cognition":
                        self.reply(200,UI.with_name("cognition_review.html").read_bytes(),"text/html; charset=utf-8")
                    elif method=="GET":
                        self.reply(200,cognition_review.view(identity))
                    elif method=="POST" and url.path=="/api/settings/cognition":
                        self.reply(200,cognition_review.decide(identity,self.read_json()))
                    else:
                        self.reply(404,{"error":"not found"})
                    return
                p=parse_qs(url.query)
                def arg(key,default=None):
                    vals=p.get(key)
                    if vals is None:
                        return default
                    if len(vals)!=1:
                        raise ValueError("repeated query argument")
                    return vals[0]
                if method=="GET":
                    if url.path=="/api/me":
                        result=dict(identity)
                        if cognition_review is not None and cognition_review.allowed(identity):
                            result["cognition_review"]=True
                        if model_setup is not None and model_setup.authorized(identity):
                            result["model_settings"]=True
                        if choices is not None and member==choices.human:
                            with chat.store.transaction(write=False) as db:
                                if choices.available(choices.room,member) and live.cognition_ready(db,choices.identity,choices.policy_hash):
                                    result["cognition_room"]=choices.room
                                    result["cognition_target"]=choices.identity
                            if choices.autonomy is not None:
                                result["autonomy_room"]=choices.room
                                result["autonomy"]=choices.autonomy.status(choices.room,member)
                                with chat.store.transaction(write=False) as db:
                                    result["autonomy_ready"]=bool(live.autonomy_ready(db,choices.identity,choices.policy_hash))
                    elif url.path=="/api/rooms":
                        result=chat.rooms(member)
                    elif url.path=="/api/invitations":
                        result=chat.invitations(member)
                    elif url.path=="/api/members":
                        result=chat.members(arg("room"),member)
                        for item in result:
                            item["available"]=bool(not preview and live is not None and item["kind"]=="ai" and live.member_ready(item["id"]))
                    elif url.path=="/api/cognition/status":
                        if choices is None:raise PermissionError("cognition unavailable")
                        result=choices.statuses(arg("room"),member)
                    elif url.path=="/api/messages":
                        a,b=arg("after"),arg("before")
                        result=chat.history(arg("room"),member,after=int(a) if a is not None else None,
                                            before=int(b) if b is not None else None)
                    else:
                        self.reply(404,{"error":"not found"})
                        return
                elif method=="POST" and url.path in ("/api/room/create","/api/room/rename","/api/room/invite","/api/invite/decide","/api/room/kick","/api/room/leave"):
                    body=self.read_json()
                    schemas={"/api/room/create":{"name","request"},"/api/room/rename":{"room","name"},
                             "/api/room/invite":{"room","target"},"/api/invite/decide":{"id","decision"},
                             "/api/room/kick":{"room","target"},"/api/room/leave":{"room"}}
                    if set(body)!=schemas[url.path] or not all(isinstance(v,str) for v in body.values()):
                        raise ValueError("invalid management fields")
                    if url.path=="/api/room/create":
                        result=chat.create_room(member,body["name"],body["request"])
                    elif url.path=="/api/room/rename":
                        result=chat.rename_room(body["room"],member,body["name"])
                    elif url.path=="/api/room/invite":
                        result=chat.invite(body["room"],member,body["target"])
                    elif url.path=="/api/invite/decide":
                        result=chat.decide_invite(member,body["id"],body["decision"])
                    elif url.path=="/api/room/kick":
                        result=chat.kick_member(body["room"],member,body["target"])
                    else:
                        result=chat.leave_room(body["room"],member)
                elif method=="POST" and url.path=="/api/cognition/autonomy":
                    if choices is None or choices.autonomy is None:
                        self.reply(404,{"error":"not found"})
                        return
                    body=self.read_json()
                    if set(body)!={"room","enabled"}:
                        raise ValueError("invalid autonomy setting")
                    result=choices.autonomy.set_enabled(body["room"],member,body["enabled"])
                elif method=="POST" and url.path=="/api/cognition/choice":
                    if choices is None:
                        self.reply(404,{"error":"not found"})
                        return
                    body=self.read_json()
                    if set(body)!={"room","message_seq","revoke"}:
                        raise ValueError("invalid cognition choice")
                    result=choices.select(body["room"],member,body["message_seq"],revoke=body["revoke"])
                elif method=="POST" and url.path=="/api/read":
                    body=self.read_json()
                    if set(body)!={"room","seq"} or not isinstance(body["room"],str):
                        raise ValueError("invalid read fields")
                    result=chat.mark_read(body["room"],member,body["seq"])
                elif method=="POST" and url.path=="/api/profile":
                    body=self.read_json()
                    if set(body)!={"name"}:
                        raise ValueError("invalid profile fields")
                    result=chat.rename(member,body["name"])
                elif method=="POST" and url.path=="/api/messages":
                    if self.headers.get_content_type()!="application/json" or self.headers.get("Transfer-Encoding"):
                        self.reply(415,{"error":"JSON required"})
                        return
                    lengths=self.headers.get_all("Content-Length") or []
                    if len(lengths)!=1 or not 1<=int(lengths[0])<=65536:
                        self.reply(413,{"error":"invalid request size"})
                        return
                    body=json.loads(self.rfile.read(int(lengths[0])))
                    if not isinstance(body,dict) or not {"room","body","request"}<=body.keys() or body.keys()-{"room","body","request","reply_to","target","use_cognition"}:
                        raise ValueError("invalid message fields")
                    if not isinstance(body["room"],str):
                        raise ValueError("invalid room")
                    def admit(db,target):
                        if preview or live is None:
                            raise AIUnavailable("AI not connected")
                        live.admit(db,target)
                    use=body.get("use_cognition",False)
                    if type(use) is not bool:
                        raise ValueError("explicit cognition choice required")
                    if use and choices is None:
                        raise PermissionError("cognition disabled")
                    context_choice=(lambda db,seq,replay:choices.record_context(db,body["room"],member,
                        body.get("target"),seq,replay)) if use else None
                    result=chat.send(body["room"],member,body["body"],body["request"],body.get("reply_to"),
                                     target=body.get("target"),admit=admit,context_choice=context_choice)
                else:
                    self.reply(404,{"error":"not found"})
                    return
                self.reply(200,result)
            except PermissionError:
                self.reply(403,{"error":"not a room member"})
            except AIUnavailable:
                self.reply(409,{"error":"ai_unavailable"})
            except Conflict:
                self.reply(409,{"error":"request conflict"})
            except (ValueError,TypeError,KeyError):
                self.reply(400,{"error":"invalid request"})

        def do_GET(self):
            self.dispatch("GET")
        def do_POST(self):
            self.dispatch("POST")
    return Handler

def main():
    parser=argparse.ArgumentParser()
    parser.add_argument("--db",default="data/synora.db")
    sub=parser.add_subparsers(dest="cmd",required=True)
    serve=sub.add_parser("serve")
    serve.add_argument("--port",type=int,default=8767)
    serve.add_argument("--public-origin",help="Exact HTTPS origin behind a trusted local TLS proxy; unset for local only")
    serve.add_argument("--access-config",help="Private JSON identity mapping; disables bearer/session login")
    serve.add_argument("--preview",action="store_true",help="Disable AI-targeted messages during UI preview")
    serve.add_argument("--live-config",help="Operator-controlled non-secret shared worker configuration")
    serve.add_argument("--live-grant",help="Root-controlled shared API authorization marker")
    serve.add_argument("--chat-observation-policy",help="Explicit root-controlled source policy")
    serve.add_argument("--model-setup-dir",help="Private owner-only setup directory; opt in explicitly")
    serve.add_argument("--structured-host",help="Protected reviewed structured host policy")
    serve.add_argument("--fresh-release",help="Separately approved fresh installation release decision")
    serve.add_argument("--business-mcp-policy",help="Protected policy for the independent business MCP")
    serve.add_argument("--business-mcp-port",type=int,help="Independent business MCP IPv4 loopback port")
    member=sub.add_parser("member")
    member.add_argument("name")
    member.add_argument("--kind",choices=["human","ai"],default="human")
    room=sub.add_parser("room")
    room.add_argument("name")
    room.add_argument("members",nargs="+")
    token=sub.add_parser("session")
    token.add_argument("member")
    token.add_argument("--hours",type=int,default=24)
    args=parser.parse_args()
    if args.cmd=="serve":
        if (args.business_mcp_policy is None) != (args.business_mcp_port is None):
            parser.error("business MCP requires both its protected policy and loopback port")
        if args.business_mcp_port is not None and (
                not 1<=args.business_mcp_port<=65535 or args.business_mcp_port==args.port
                or not args.access_config or not args.public_origin or args.preview
                or not args.live_config or not args.live_grant):
            parser.error("business MCP requires authenticated live chat and a distinct loopback port")
    chat=Chat(Store(args.db))
    if args.cmd=="member":
        print(chat.member(args.name,args.kind))
    elif args.cmd=="room":
        print(chat.room(args.name,args.members))
    elif args.cmd=="session":
        print(chat.issue_session(args.member,args.hours))
    elif args.cmd=="serve":
        if not 1<=args.port<=65535:
            parser.error("invalid port")
        access=None
        if args.access_config:
            from .access_identity import AccessIdentity
            access=AccessIdentity.from_file(chat,args.access_config)
        model_setup=None
        if args.model_setup_dir:
            from .model_setup import ModelSetup
            model_setup=ModelSetup.from_directory(args.model_setup_dir)
        if args.fresh_release and not args.structured_host:
            parser.error("fresh release requires explicit structured host")
        if args.structured_host and (args.chat_observation_policy or not args.live_config
            or not args.live_grant or model_setup is None or access is None or args.preview
            or not args.public_origin):
            parser.error("structured host requires authenticated existing live activation and independent owner setup")
        live=None
        if args.live_config or args.live_grant:
            if not args.live_config or not args.live_grant or not access or args.preview:
                parser.error("live chat requires Access, both live settings and no preview")
            from .chat_live import LiveChat
            if args.structured_host:
                from .chat_worker import read_source_policy
                config=read_source_policy(args.live_config,protected=True)
                if set(config)!={"providers","bindings","cognition"}:
                    parser.error("structured host cannot run legacy feedback")
            else:
                config=json.loads(Path(args.live_config).read_text(encoding="utf-8"))
            if "cognition" not in config:
                parser.error("live chat requires cognitive configuration")
            live=LiveChat(chat.store,config,args.live_grant)
        choices=None
        if args.chat_observation_policy:
            if live is None or "feedback" not in config:
                parser.error("cognition choices require activated feedback")
            from .chat_worker import read_source_policy
            from .chat_choices import ChatChoices
            policy=read_source_policy(args.chat_observation_policy,protected=True)
            def admit_cognition(db,target,policy_hash):
                if not live.cognition_ready(db,target,policy_hash):
                    raise AIUnavailable("cognition policy unavailable")
            choices=ChatChoices(chat,policy,config["feedback"]["identity"],admit=admit_cognition)
            from .chat_autonomy import Autonomy
            def admit_autonomy(db,target,policy_hash):
                if not live.autonomy_ready(db,target,policy_hash):
                    raise AIUnavailable("autonomy unavailable")
            choices.autonomy=Autonomy(choices,admit=admit_autonomy)
        from .activation_migration import activation_lock
        with ExitStack() as stack:
            if args.structured_host:
                stack.enter_context(activation_lock(args.db))
            cognition_review=None
            if args.structured_host:
                from .structured_startup import StructuredHost
                if args.fresh_release:
                    from .fresh_structured_startup import FreshStructuredHost
                    host=FreshStructuredHost(chat,config,live,model_setup,args.structured_host,args.fresh_release)
                else:
                    host=StructuredHost(chat,config,live,model_setup,args.structured_host)
                choices=host.choices
                cognition_review=host.review
            handler=make_handler(chat,args.port,args.public_origin,access=access,
                preview=args.preview,model_setup=model_setup,live=live,choices=choices,
                cognition_review=cognition_review)
            server=stack.enter_context(ThreadingHTTPServer(("127.0.0.1",args.port),handler))
            if args.business_mcp_policy is not None:
                from .business_listener import business_listener
                stack.enter_context(business_listener(access,website_origin=args.public_origin,
                    policy_path=args.business_mcp_policy,port=args.business_mcp_port,
                    live=live,choices=choices,cognition_review=cognition_review))
            server.serve_forever()

if __name__=="__main__":
    main()
