"""Read-only, independent business grant policy.

Reuse the existing protected policy reader; no grant creation, no migration,
no remote management endpoint. The trusted operator owns the policy file.
"""
import re
import time
from pathlib import Path
from .chat_worker import read_source_policy


class BusinessGrants:
    def __init__(self, path, *, issuer, audience, members):
        self.path = Path(path)
        if not self.path.is_absolute() or self.path.name != "synora-business-grants.json":
            raise ValueError("dedicated absolute business grant policy required")
        if not isinstance(issuer, str) or not re.fullmatch(
                r"https://[a-z0-9-]+\.cloudflareaccess\.com", issuer):
            raise ValueError("invalid issuer")
        if not isinstance(audience, str) or not re.fullmatch(r"[0-9a-f]{64}", audience):
            raise ValueError("invalid audience")
        self.issuer, self.audience = issuer, audience
        self.members = frozenset(members)
        if not self.members or any(not isinstance(x, str) or
                not re.fullmatch(r"[0-9a-f]{32}", x) for x in self.members):
            raise ValueError("explicit human member scope required")

    def __call__(self, identity):
        if not isinstance(identity, dict) or identity.get("kind") != "human":
            return False
        member = identity.get("id")
        if not isinstance(member, str) or member not in self.members:
            return False
        try:
            policy = read_source_policy(self.path, protected=True)
            if not isinstance(policy, dict) or set(policy) != {"issuer", "audience", "grants"}:
                return False
            if (policy["issuer"], policy["audience"]) != (self.issuer, self.audience):
                return False
            grants = policy["grants"]
            if not isinstance(grants, dict) or not set(grants) <= self.members:
                return False
            # Every entry must have an explicit finite expiry. Removing an entry
            # revokes that member without affecting website access.
            if any(type(expiry) is not int or expiry <= 0
                   for expiry in grants.values()):
                return False
            return time.time() < grants.get(member, 0)
        except (OSError, ValueError, TypeError, PermissionError):
            return False
