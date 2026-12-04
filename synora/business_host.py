"""Compose independent MCP business components in an already trusted host.

No CLI that initializes stores, activates a model, migrates data, or modifies
the original website. Binding is explicitly opt-in and loopback only.
"""
from contextlib import contextmanager
from http.server import ThreadingHTTPServer
from threading import Thread
from .access_identity import AccessIdentity
from .business_access import BusinessAccessIdentity, make_business_handler
from .business_grants import BusinessGrants
from .business_mcp_http import build_http_app
from .chat_worker import read_source_policy


@contextmanager
def business_host(website, *, website_origin, policy_path,
                  live=None, choices=None, cognition_review=None):
    """Yield an ASGI app, using the host's existing business objects.

    The caller is responsible for the original activation and its lifetime
    lock. This function neither constructs a Store nor activates cognition.
    The private API is accessible only on loopback at an ephemeral port.
    No external ASGI listener or Cloudflare route is installed.
    """
    if type(website) is not AccessIdentity:
        raise TypeError("existing website identity required")
    if live is not None and live.store.path.resolve() != website.chat.store.path.resolve():
        raise ValueError("live runtime belongs to a different store")
    if choices is not None and choices.store.path.resolve() != website.chat.store.path.resolve():
        raise ValueError("cognition choices belong to a different store")
    policy = read_source_policy(policy_path, protected=True)
    if not isinstance(policy, dict) or set(policy) != {
            "origin", "identity", "grants_path"}:
        raise ValueError("explicit business host policy required")
    config = policy["identity"]
    if (not isinstance(config, dict) or set(config) != {
            "issuer", "audience", "members"} or
            not isinstance(config["members"], dict)):
        raise ValueError("explicit business identity required")
    grants = BusinessGrants(policy["grants_path"], issuer=config["issuer"],
        audience=config["audience"], members=config["members"].values())

    def allowed(identity):
        try:
            # Changing the host scope requires restarting the trusted host.
            return (read_source_policy(policy_path, protected=True) == policy
                    and grants(identity))
        except (OSError, ValueError, TypeError, PermissionError):
            return False

    access = BusinessAccessIdentity(website, config, authorize=allowed,
                                   key_client=website.keys)
    handler = make_business_handler(access, public_origin=policy["origin"],
        website_origin=website_origin, port=0, live=live, choices=choices,
        cognition_review=cognition_review)
    with ThreadingHTTPServer(("127.0.0.1", 0), handler) as server:
        app = build_http_app(access, public_origin=policy["origin"],
                             api_port=server.server_address[1])
        thread = Thread(target=server.serve_forever, daemon=True)
        thread.start()
        try:
            yield app
        finally:
            server.shutdown()
            thread.join()
