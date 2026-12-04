"""Owner-provisioned standalone gateway, separate from the existing shared host.

This is a trusted component for a separately reviewed installation. It neither
provisions an OS identity nor generates a policy, credential, grant or service.
The original shared gateway and its fixed worker identity remain unchanged.
"""
from __future__ import annotations

import os
from pathlib import Path
import pwd
import re
import socket
import struct

from .chat_worker import read_source_policy
from .fresh_install_review import _private
from .model_setup import MODEL, ModelSetup
from .shared_model_gateway import grant_active, start

_KEYS = {"contract", "instance", "uid", "owner", "model", "envelope_mode"}


def load_policy(path):
    path = Path(path)
    value = read_source_policy(path, protected=True)
    if (not isinstance(value, dict) or set(value) != _KEYS
            or value["contract"] != "owner-gateway-v1"
            or not isinstance(value["instance"], str)
            or not re.fullmatch(r"[a-f0-9]{8}", value["instance"])
            or type(value["uid"]) is not int or value["uid"] <= 0
            or not isinstance(value["owner"], str)
            or not re.fullmatch(r"[a-f0-9]{32}", value["owner"])
            or value["model"] != MODEL
            or value["envelope_mode"] not in (None, "synora_reply_v1:forced")):
        raise ValueError("explicit standalone gateway policy required")
    name = "synora-" + value["instance"]
    if path != Path("/etc") / name / "gateway.json":
        raise PermissionError("dedicated protected configuration required")
    user = pwd.getpwnam(name)
    if (user.pw_uid != value["uid"] or pwd.getpwuid(value["uid"]).pw_name != name
            or os.getuid() != value["uid"] or os.geteuid() != value["uid"]):
        raise PermissionError("dedicated non-root gateway identity required")
    return value


def _peer(conn, uid, unit):
    try:
        pid, actual, _ = struct.unpack("3i", conn.getsockopt(socket.SOL_SOCKET, socket.SO_PEERCRED, 12))
        if actual != uid or pid <= 1:
            return False
        lines = Path(f"/proc/{pid}/cgroup").read_text(encoding="utf-8").splitlines()
        return any(line.split(":", 2)[-1] == "/system.slice/" + unit for line in lines)
    except (OSError, ValueError, struct.error):
        return False


def start_owner_gateway(policy_path):
    """Bind an already approved new installation to its own owner credential.

    Never reads another installation's settings. The provider endpoint and
    credential storage are the existing fixed ModelSetup contract. This
    function does not initialize or release the chat host.
    """
    policy_path = Path(policy_path)
    policy = load_policy(policy_path)
    name = "synora-" + policy["instance"]
    root = Path("/var/lib") / name
    gateway = root / "gateway"
    setup_root = root / "data" / "model-setup"
    for directory in (root, root / "data", gateway, setup_root):
        if directory.resolve(strict=True) != directory:
            raise PermissionError("resolved isolated gateway paths required")
        _private(directory, directory=True)
    setup = ModelSetup.from_directory(setup_root)
    owner = {"kind": "human", "id": policy["owner"]}
    if not setup.authorized(owner) or not setup.status()["configured"]:
        raise PermissionError("independent owner model configuration required")

    grant = policy_path.parent / "gateway.enabled"

    def allowed():
        try:
            return (load_policy(policy_path) == policy
                    and grant_active(grant)
                    and setup.authorized(owner)
                    and ModelSetup.from_directory(setup_root).authorized(owner))
        except (OSError, ValueError, PermissionError, KeyError, TypeError):
            return False

    if not allowed():
        raise PermissionError("independent gateway not authorized")

    def peer(conn, uid):
        return (uid == policy["uid"] and allowed()
                and _peer(conn, uid, name + "-worker.service"))

    def complete(payload):
        if not allowed():
            raise PermissionError("independent gateway authorization revoked")
        # Trusted, validated gateway payload. ModelSetup supplies only this
        # installation's credential, fixed HTTPS endpoint and model.
        return setup._complete(payload)

    mode = policy["envelope_mode"]
    return start(gateway, MODEL, complete, grant, peer=peer,
                 envelope_mode=mode, envelope_complete=complete if mode else None)


def main(argv=None):
    """Run the explicitly approved standalone gateway under its own identity."""
    import argparse
    import signal
    import sys
    import threading

    parser = argparse.ArgumentParser(description=__doc__)
    parser.add_argument("--policy", type=Path, required=True,
                        help="Existing protected per-instance gateway policy")
    args = parser.parse_args(argv)
    if not args.policy.is_absolute():
        parser.error("absolute protected policy path required")
    ending = threading.Event()
    for sig in (signal.SIGTERM, signal.SIGINT):
        signal.signal(sig, lambda *_: ending.set())
    try:
        stop, thread = start_owner_gateway(args.policy)
    except Exception:
        print("independent gateway unavailable; inspect configuration and authorization",
              file=sys.stderr)
        return 2
    try:
        while thread.is_alive() and not ending.wait(1):
            pass
        clean = ending.is_set() and thread.is_alive()
    finally:
        stop.set()
        thread.join(40)
    return 0 if clean and not thread.is_alive() else 2


if __name__ == "__main__":
    raise SystemExit(main())
