"""Independent business audience and bounded application handler (not installed).

Reuse the original web application's authorization logic without accepting
MCP tokens at its website. A trusted host must supply a current independent
business grant check. No administration, migration or deployment endpoints.
"""
from urllib.parse import urlsplit
from .access_identity import AccessIdentity
from .chat_web import make_handler


class BusinessAccessIdentity(AccessIdentity):
    def __init__(self, website, config, *, authorize, key_client=None):
        if type(website) is not AccessIdentity or not callable(authorize):
            raise TypeError("original website identity and independent grant required")
        super().__init__(website.chat, config, key_client=key_client)
        if self.issuer != website.issuer or self.audience == website.audience:
            raise ValueError("separate business audience on original issuer required")
        if any(website.members.get(email) != member
               for email, member in self.members.items()):
            raise ValueError("business mapping must be a subset of original members")
        self.website = website
        self.authorize = authorize

    def authenticate(self, headers):
        # Reject multi-audience assertions even if the business audience is present.
        # This unverified inspection only rejects; authorization is decided by
        # the original signature/issuer/expiry/member checks below.
        try:
            values = headers.get_all("Cf-Access-Jwt-Assertion") or []
            if len(values) != 1 or not 32 <= len(values[0]) <= 16384:
                raise ValueError("single assertion required")
            claims = self.jwt.decode(values[0], options={"verify_signature": False})
            if claims.get("aud") not in (self.audience, [self.audience]):
                raise ValueError("exclusive business audience required")
        except Exception:
            raise PermissionError("business identity denied") from None
        identity = super().authenticate(headers)
        try:
            if (self.website.members.get(claims["email"].casefold()) != identity["id"]
                    or self.authorize(dict(identity)) is not True):
                raise PermissionError("business authorization required")
        except Exception:
            raise PermissionError("business authorization required") from None
        return identity


# No generic passthrough, room administration, profile changes, model settings,
# autonomy settings, credentials, or release operations.
_ROUTES = {
    "GET": frozenset({"/api/me", "/api/rooms", "/api/members", "/api/messages",
                      "/api/cognition/status", "/api/settings/cognition"}),
    "POST": frozenset({"/api/messages", "/api/cognition/choice",
                       "/api/settings/cognition"}),
}


def make_business_handler(access, *, public_origin, website_origin, port,
                          live=None, choices=None, cognition_review=None):
    """Separate application handler for a trusted local host, never the website.

    Existing application permission checks, review guards and original
    admission logic remain in make_handler. No listener or route is installed.
    """
    if not isinstance(access, BusinessAccessIdentity):
        raise TypeError("independent business identity required")
    business = urlsplit(public_origin)
    website = urlsplit(website_origin)
    for url in (business, website):
        if (url.scheme != "https" or not url.hostname
                or url.netloc != url.hostname or url.path or url.query or url.fragment):
            raise ValueError("exact HTTPS origins required")
    if business.hostname == website.hostname:
        raise ValueError("independent business hostname required")
    base = make_handler(access.chat, port, public_origin, access=access,
                        live=live, choices=choices, cognition_review=cognition_review)

    class BusinessHandler(base):
        def dispatch(self, method):
            url = urlsplit(self.path)
            if (url.scheme or url.netloc or url.fragment
                    or url.path not in _ROUTES.get(method, ())):
                self.reply(404, {"error": "not found"})
                return
            super().dispatch(method)

    return BusinessHandler
