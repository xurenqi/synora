"""Conventional WSGI composition for a new instance.

All identity, model settings and credentials are supplied by the owner of this
instance. No old data, grant, gateway or migration state is consulted.
"""
from __future__ import annotations
import os
import re
from urllib.parse import urlsplit
import jwt
from synora.runtime import CompatibleProvider
from .chat import Chat, make_app
from .model_config import ModelConfig, dialogue_sampling
from .mcp_lookup import configured_tools
from .web_lookup import configured_tools as configured_web
from .invites import InviteList
from .tool_startup import start as start_tools


class AccessAuth:
    def __init__(self, issuer, audience, owner_email, *, key_client=None, guest_emails=(), invites=None):
        if not re.fullmatch(r"https://[a-z0-9-]+\.cloudflareaccess\.com",issuer):
            raise ValueError("invalid Access issuer")
        if not re.fullmatch(r"[a-f0-9]{64}",audience):
            raise ValueError("invalid Access audience")
        if "@" not in owner_email or not owner_email.strip():
            raise ValueError("owner email required")
        self.issuer=issuer
        self.audience=audience
        self.owner=owner_email.strip().casefold()
        self.guests=frozenset(email.strip().casefold() for email in guest_emails if isinstance(email,str) and email.strip())
        if any('@' not in email for email in self.guests):
            raise ValueError('invalid guest email')
        self.invites=invites
        self.keys=key_client if key_client is not None else jwt.PyJWKClient(
            issuer+"/cdn-cgi/access/certs",cache_jwk_set=True,lifespan=300,timeout=5)

    def __call__(self,environ):
        principal=self.authenticate(environ)
        return principal[0] if principal else None

    def authenticate(self,environ):
        """Authenticate a signed app token, then determine its role from server configuration."""
        token=environ.get("HTTP_CF_ACCESS_JWT_ASSERTION","")
        if not isinstance(token,str) or not 32<=len(token)<=16384 or "," in token:
            return None
        try:
            header=jwt.get_unverified_header(token)
            if header.get("alg")!="RS256" or not isinstance(header.get("kid"),str) or not header["kid"]:
                return None
            key=self.keys.get_signing_key_from_jwt(token).key
            claims=jwt.decode(token,key,algorithms=["RS256"],issuer=self.issuer,
                audience=self.audience,options={"require":["exp","iat","iss","aud","sub","email"]})
            email=claims["email"]
            subject=claims["sub"]
            if claims.get("type")!="app" or not isinstance(email,str) or not isinstance(subject,str) or not subject:
                return None
            normalized=email.casefold()
            if normalized!=self.owner and not (self.invites.allows(normalized) if self.invites is not None else normalized in self.guests):
                return None
            return subject,normalized==self.owner
        except Exception:
            return None


def qwen_endpoint(value):
    u=urlsplit(value)
    host=u.hostname or ""
    known=host in ("dashscope.aliyuncs.com","dashscope-intl.aliyuncs.com")
    dedicated=bool(re.fullmatch(r"[a-z0-9-]+\.(cn-beijing|cn-hongkong|ap-southeast-1|ap-northeast-1|us-east-1)\.maas\.aliyuncs\.com",host))
    if u.scheme!="https" or not (known or dedicated) or u.port not in (None,443) or u.username or u.password or u.query or u.fragment or u.path!="/compatible-mode/v1/chat/completions":
        raise ValueError("invalid Qwen endpoint")
    return value


def configured_providers(env):
    result=[]
    if env.get("DEEPSEEK_API_KEY") and env.get("SYNORA_DEEPSEEK_MODEL"):
        result.append(CompatibleProvider("DeepSeek","https://api.deepseek.com/chat/completions",
            env["SYNORA_DEEPSEEK_MODEL"],"DEEPSEEK_API_KEY",max_tokens=2048,**dialogue_sampling("DeepSeek")))
    if env.get("DASHSCOPE_API_KEY") and env.get("SYNORA_QWEN_MODEL") and env.get("SYNORA_QWEN_ENDPOINT"):
        result.append(CompatibleProvider("Qwen",qwen_endpoint(env["SYNORA_QWEN_ENDPOINT"]),
            env["SYNORA_QWEN_MODEL"],"DASHSCOPE_API_KEY",max_tokens=2048))
    return result


def create_app():
    env=os.environ
    origin=env["SYNORA_ORIGIN"]
    u=urlsplit(origin)
    if u.scheme!="https" or not u.hostname or u.username or u.password or u.path or u.query or u.fragment:
        raise ValueError("HTTPS origin required")
    invites=InviteList(env["SYNORA_DATA_DIR"],env["SYNORA_OWNER_EMAIL"],env.get("SYNORA_GUEST_EMAILS","").split(","))
    identity=AccessAuth(env["SYNORA_ACCESS_ISSUER"],env["SYNORA_ACCESS_AUDIENCE"],env["SYNORA_OWNER_EMAIL"],invites=invites)
    settings=ModelConfig(env["SYNORA_DATA_DIR"],configured_providers(env),qwen_endpoint)
    tools={**configured_tools(env),**configured_web(env)}
    chat=Chat(env["SYNORA_DATA_DIR"],settings.providers(),independent_environment=True,automatic_feedback=True,cognitive_tools=tools,defer_maintenance=True,ma_available=env.get("SYNORA_MA_AVAILABLE")=="1")
    local_origin=env.get("SYNORA_LOCAL_ORIGIN","")
    existing=make_app(chat,identity,origin,settings,verified_principal=identity.authenticate,invites=invites,account_ui="admin" if local_origin else None)
    if not local_origin:
        start_tools(env,tools)
        return existing
    from .local_accounts import LocalAccounts, mount, origin_host
    if origin_host(local_origin)==origin_host(origin):
        raise ValueError("native login requires a separate HTTPS origin")
    accounts=LocalAccounts(chat.store)
    native=make_app(chat,lambda e: None,local_origin,settings,verified_principal=accounts.authenticate,account_ui="native")
    app=mount(existing,native,accounts,identity.authenticate,origin,local_origin)
    start_tools(env,tools)
    return app
