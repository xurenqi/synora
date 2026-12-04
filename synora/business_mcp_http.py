"""Optional HTTP adapter for the same Synora Access application.

Cloudflare Managed OAuth terminates at the trusted edge. The signed Access
assertion (NOT the OAuth bearer token) is validated at the origin. The
application API is the other component of the SAME resource/audience.
No cross-application token forwarding, automatic authorization or deployment.
"""
from contextvars import ContextVar
from email.message import Message
from http.client import HTTPConnection
import json
from urllib.parse import urlsplit
from starlette.concurrency import run_in_threadpool
from starlette.responses import JSONResponse
from mcp.server.transport_security import TransportSecuritySettings
from .access_identity import AccessIdentity
from .business_mcp import build_server

_LIMIT = 1024 * 1024


def build_http_app(access, *, public_origin, api_port):
    """Build an unmounted ASGI app for an existing verified Access identity.

    Operator must independently verify SAME Access audience, trusted local API,
    and edge enforcement for /mcp. No public route is installed by this module.
    """
    if not isinstance(access, AccessIdentity):
        raise TypeError("verified Access identity required")
    origin = urlsplit(public_origin)
    if (origin.scheme != "https" or not origin.hostname or origin.username
            or origin.password or origin.path or origin.query or origin.fragment
            or origin.port not in (None, 443)
            or origin.netloc != origin.hostname):
        raise ValueError("exact HTTPS origin required")
    if type(api_port) is not int or not 1 <= api_port <= 65535:
        raise ValueError("fixed local application port required")

    assertion = ContextVar("synora_access_assertion", default=None)

    def verified_headers(token):
        headers = Message()
        headers["Cf-Access-Jwt-Assertion"] = token
        return headers

    def request(method, path, body):
        token = assertion.get()
        if token is None:
            raise PermissionError("request identity required")
        # Recheck JWT expiry, issuer, audience, human mapping and live member.
        access.authenticate(verified_headers(token))
        headers = {"Host": origin.netloc, "Origin": public_origin,
                   "Cf-Access-Jwt-Assertion": token}
        payload = None
        if body is not None:
            payload = json.dumps(body, ensure_ascii=False).encode("utf-8")
            headers["Content-Type"] = "application/json"
        connection = HTTPConnection("127.0.0.1", api_port, timeout=10)
        try:
            # Fixed loopback, no redirects, no user-controlled host, no retries.
            connection.request(method, path, payload, headers)
            response = connection.getresponse()
            if response.status in (401, 403):
                raise PermissionError("application authorization required")
            if response.status != 200:
                raise RuntimeError("application request failed")
            data = response.read(_LIMIT + 1)
            if len(data) > _LIMIT:
                raise RuntimeError("response too large")
            return json.loads(data)
        finally:
            connection.close()

    mcp = build_server(request)
    app = mcp.streamable_http_app(
        stateless_http=True, json_response=True,
        max_request_body_size=65536,
        transport_security=TransportSecuritySettings(
            enable_dns_rebinding_protection=True,
            allowed_hosts=[origin.netloc], allowed_origins=[public_origin]))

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
        if values(b"host") != [origin.netloc.encode("ascii")]:
            await reject(403)
            return
        supplied_origin = values(b"origin")
        if supplied_origin and supplied_origin != [public_origin.encode("ascii")]:
            await reject(403)
            return
        tokens = values(b"cf-access-jwt-assertion")
        if len(tokens) != 1 or not 32 <= len(tokens[0]) <= 16384:
            await reject(401)
            return
        try:
            token = tokens[0].decode("ascii")
            await run_in_threadpool(access.authenticate, verified_headers(token))
        except (PermissionError, UnicodeError, ValueError):
            await reject(401)
            return
        reset = assertion.set(token)
        async def no_store(message):
            if message["type"] == "http.response.start":
                message = dict(message)
                message["headers"] = [
                    (k, v) for k, v in message.get("headers", [])
                    if k.lower() != b"cache-control"
                ] + [(b"cache-control", b"no-store")]
            await send(message)
        try:
            await app(scope, receive, no_store)
        finally:
            assertion.reset(reset)

    return authenticated
