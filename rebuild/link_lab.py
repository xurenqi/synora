"""Lab-only second audience. No changes to the original business audience."""
import hashlib
import hmac
import os
import time
from contextvars import ContextVar
from pathlib import Path

from .mcp_host import BusinessAuth

_proof = ContextVar("link_lab_proof", default=None)


def credential():
    data = (Path(os.environ["CREDENTIALS_DIRECTORY"]) / "lab-bridge").read_bytes()
    if len(data) != 32:
        raise PermissionError
    return data


class ScopedAuth(BusinessAuth):
    def __init__(self, issuer, audience, owner_email, *, website_audience,
                 link_audience, secret=credential, key_client=None):
        super().__init__(issuer, audience, owner_email, website_audience=website_audience,
                         key_client=key_client)
        if link_audience == audience:
            raise ValueError("distinct Link audience required")
        self.link = BusinessAuth(issuer, link_audience, owner_email,
                                 website_audience=website_audience, key_client=key_client)
        self.secret = secret

    def __call__(self, environ):
        proof = _proof.get()
        if proof is None:
            return super().__call__(environ)
        try:
            stamp, signature = proof.decode("ascii").split(".")
            if abs(time.time() - int(stamp)) > 30:
                return None
            token = environ["HTTP_CF_ACCESS_JWT_ASSERTION"]
            expected = hmac.new(self.secret(), (stamp + "." + token).encode(), hashlib.sha256)
            if not hmac.compare_digest(signature, expected.hexdigest()):
                return None
            return self.link(environ)
        except Exception:
            return None


def scoped(app):
    async def wrapped(scope, receive, send):
        value = None
        if (scope["type"] == "http" and scope.get("path") == "/lab/mcp"
                and scope.get("method") == "POST"):
            proofs = [v for k, v in scope.get("headers", []) if k.lower() == b"x-link-proof"]
            if len(proofs) == 1:
                value = proofs[0]
        reset = _proof.set(value)
        try:
            return await app(scope, receive, send)
        finally:
            _proof.reset(reset)
    return wrapped


def create_app():
    from .mcp_host import Chat, ModelConfig, build_http_app, configured_providers, qwen_endpoint
    env = os.environ
    auth = ScopedAuth(env["SYNORA_ACCESS_ISSUER"], env["SYNORA_MCP_AUDIENCE"],
                      env["SYNORA_OWNER_EMAIL"], website_audience=env["SYNORA_ACCESS_AUDIENCE"],
                      link_audience=env["SYNORA_LINK_AUDIENCE"])
    settings = ModelConfig(env["SYNORA_DATA_DIR"], configured_providers(env), qwen_endpoint)
    return scoped(build_http_app(Chat(env["SYNORA_DATA_DIR"], settings.providers()), settings,
                                 auth, env["SYNORA_MCP_ORIGIN"]))
