"""Optional independent business host. No website token forwarding.

Cloudflare Managed OAuth performs client authorization at the edge. This
origin accepts only its own signed application assertion. Both applications
use the same account-scoped, verified Access subject as the database owner.
"""
from __future__ import annotations

from contextvars import ContextVar
import io
import json
import os
from urllib.parse import urlsplit

import jwt
from .chat import Chat, make_app
from .host import AccessAuth, configured_providers, qwen_endpoint
from .model_config import ModelConfig
from .mcp_tools import build_server


class BusinessAuth(AccessAuth):
    def __init__(self, issuer, audience, owner_email, *, website_audience, key_client=None):
        if audience == website_audience:
            raise ValueError("independent business audience required")
        super().__init__(issuer, audience, owner_email, key_client=key_client)

    def __call__(self, environ):
        subject = super().__call__(environ)
        if subject is None:
            return None
        try:
            claims = jwt.decode(environ["HTTP_CF_ACCESS_JWT_ASSERTION"],
                                options={"verify_signature": False})
            if claims.get("aud") not in (self.audience, [self.audience]):
                return None
        except Exception:
            return None
        return subject


def build_http_app(chat, settings, auth, origin):
    from starlette.concurrency import run_in_threadpool
    from starlette.responses import JSONResponse
    from mcp.server.transport_security import TransportSecuritySettings

    if not isinstance(auth, BusinessAuth):
        raise TypeError("independent business authentication required")
    parsed = urlsplit(origin)
    if (parsed.scheme != "https" or not parsed.hostname or parsed.netloc != parsed.hostname
            or parsed.path or parsed.query or parsed.fragment):
        raise ValueError("exact HTTPS business origin required")
    assertion = ContextVar("business_assertion", default=None)
    # This application instance is NOT mounted as a public website. The only
    # external operations are the six fixed tools in mcp_tools.
    application = make_app(chat, auth, origin, settings)

    def request(method, path, body):
        token = assertion.get()
        if token is None:
            raise PermissionError("business authentication required")
        raw = json.dumps(body, ensure_ascii=False).encode("utf-8") if body is not None else b""
        env = {"REQUEST_METHOD": method, "PATH_INFO": path,
               "CONTENT_TYPE": "application/json", "CONTENT_LENGTH": str(len(raw)),
               "HTTP_ORIGIN": origin, "HTTP_CF_ACCESS_JWT_ASSERTION": token,
               "wsgi.input": io.BytesIO(raw)}
        result = []
        data = b"".join(application(env, lambda status, headers: result.append(status)))
        if not result or not result[0].startswith("2"):
            raise PermissionError("business API request rejected")
        if len(data) > 1024 * 1024:
            raise ValueError("response exceeds limit")
        return json.loads(data)

    server = build_server(request)
    app = server.streamable_http_app(stateless_http=True, json_response=True,
        max_request_body_size=65536,
        transport_security=TransportSecuritySettings(enable_dns_rebinding_protection=True,
            allowed_hosts=[parsed.netloc], allowed_origins=[origin]))

    async def authenticated(scope, receive, send):
        if scope["type"] != "http":
            await app(scope, receive, send)
            return
        def values(name):
            return [v for k, v in scope.get("headers", []) if k.lower() == name]
        async def reject(status):
            await JSONResponse({"error": "request denied"}, status_code=status,
                               headers={"Cache-Control": "no-store"})(scope, receive, send)
        if scope.get("path") != "/mcp":
            await reject(404)
            return
        if values(b"host") != [parsed.netloc.encode("ascii")]:
            await reject(403)
            return
        supplied = values(b"origin")
        if supplied and supplied != [origin.encode("ascii")]:
            await reject(403)
            return
        tokens = values(b"cf-access-jwt-assertion")
        if len(tokens) != 1 or not 32 <= len(tokens[0]) <= 16384:
            await reject(401)
            return
        try:
            token = tokens[0].decode("ascii")
        except UnicodeError:
            await reject(401)
            return
        if not await run_in_threadpool(auth, {"HTTP_CF_ACCESS_JWT_ASSERTION": token}):
            await reject(401)
            return
        reset = assertion.set(token)
        async def no_store(message):
            if message["type"] == "http.response.start":
                message = dict(message)
                message["headers"] = [(k,v) for k,v in message.get("headers", [])
                                      if k.lower() != b"cache-control"] + [(b"cache-control", b"no-store")]
            await send(message)
        try:
            await app(scope, receive, no_store)
        finally:
            assertion.reset(reset)

    return authenticated


def create_app():
    env = os.environ
    auth = BusinessAuth(env["SYNORA_ACCESS_ISSUER"], env["SYNORA_MCP_AUDIENCE"],
                        env["SYNORA_OWNER_EMAIL"], website_audience=env["SYNORA_ACCESS_AUDIENCE"])
    settings = ModelConfig(env["SYNORA_DATA_DIR"], configured_providers(env), qwen_endpoint)
    return build_http_app(Chat(env["SYNORA_DATA_DIR"], settings.providers()), settings,
                          auth, env["SYNORA_MCP_ORIGIN"])
