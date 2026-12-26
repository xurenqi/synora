import base64
import ctypes as c
import json
import os
import pathlib
import time
from mcp.shared.auth import OAuthClientInformationFull, OAuthMetadata, OAuthToken


class Blob(c.Structure):
    _fields_ = [("size", c.c_uint32), ("data", c.c_void_p)]


def protect(raw, decrypt=False):
    buf = c.create_string_buffer(raw)
    src = Blob(len(raw), c.addressof(buf))
    out = Blob()
    fn = c.windll.crypt32.CryptUnprotectData if decrypt else c.windll.crypt32.CryptProtectData
    if not fn(c.byref(src), None, None, None, None, 1, c.byref(out)):
        raise c.WinError()
    try:
        return c.string_at(out.data, out.size)
    finally:
        c.windll.kernel32.LocalFree(c.c_void_p(out.data))


def _jwt_exp(token_str):
    """Best-effort extract numeric JWT exp claim without logging or verifying signature."""
    if not isinstance(token_str, str) or token_str.count(".") != 2:
        return None
    try:
        payload = token_str.split(".")[1]
        payload += "=" * (-len(payload) % 4)
        claims = json.loads(base64.urlsafe_b64decode(payload.encode("ascii")))
        exp = claims.get("exp")
        if isinstance(exp, (int, float)) and exp > 0:
            return float(exp)
    except Exception:
        return None
    return None


class Vault:
    def __init__(self, root):
        self.path = pathlib.Path(root) / "oauth.dpapi"
        try:
            self.data = json.loads(protect(self.path.read_bytes(), True))
            if not isinstance(self.data, dict):
                self.data = {}
        except (OSError, ValueError):
            self.data = {}

    def save(self):
        tmp = self.path.with_suffix(".new")
        tmp.write_bytes(protect(json.dumps(self.data).encode("utf-8")))
        os.replace(tmp, self.path)

    async def get_client_info(self):
        if self.data.get("client"):
            return OAuthClientInformationFull.model_validate(self.data["client"])
        return None

    async def set_client_info(self, client_info):
        # Preserve existing tokens/metadata when updating client info
        self.data["client"] = client_info.model_dump(mode="json")
        self.save()

    async def set_tokens(self, tokens):
        prior = self.data.get("tokens") or {}
        dumped = tokens.model_dump(mode="json")
        # RFC 6749 §6: preserve prior refresh_token/scope if AS omits them on rotation/refresh
        if not dumped.get("refresh_token") and prior.get("refresh_token"):
            dumped["refresh_token"] = prior["refresh_token"]
        if not dumped.get("scope") and prior.get("scope"):
            dumped["scope"] = prior["scope"]

        now = time.time()
        exp = None
        if tokens.expires_in is not None and tokens.expires_in > 0:
            exp = now + float(tokens.expires_in)
        else:
            exp = _jwt_exp(dumped.get("access_token"))
        if exp is None:
            exp = now + 300.0

        self.data["tokens"] = dumped
        self.data["expiry"] = exp
        self.save()

    async def get_tokens(self):
        if self.data.get("tokens"):
            t = self.data["tokens"].copy()
            exp = self.get_expiry()
            if exp is not None:
                remaining = int(exp - time.time())
                # Keep expires_in >= 1 for pydantic validation if required, while exact expiry is exposed via get_expiry()
                t["expires_in"] = max(1, remaining) if remaining > 0 else 1
            return OAuthToken.model_validate(t)
        return None

    def get_expiry(self):
        exp = self.data.get("expiry")
        if isinstance(exp, (int, float)) and exp > 0:
            return float(exp)
        tok = self.data.get("tokens") or {}
        return _jwt_exp(tok.get("access_token"))

    def has_refresh_token(self):
        tok = self.data.get("tokens") or {}
        return bool(tok.get("refresh_token"))

    def set_oauth_metadata(self, metadata):
        if metadata is None:
            return
        self.data["oauth_metadata"] = metadata.model_dump(mode="json")
        self.save()

    def get_oauth_metadata(self):
        raw = self.data.get("oauth_metadata")
        if not raw:
            return None
        try:
            return OAuthMetadata.model_validate(raw)
        except Exception:
            return None
