from pathlib import Path
from types import SimpleNamespace
import struct
import unittest
from unittest.mock import Mock, patch

from synora import owner_gateway as gateway
from synora.model_setup import MODEL

NAME = "synora-a1b2c3d4"
POLICY = Path("/etc") / NAME / "gateway.json"
ROOT = Path("/var/lib") / NAME
UID = 1234
OWNER = "a" * 32


class OwnerGatewayTests(unittest.TestCase):
    def setUp(self):
        self.policy = {"contract": "owner-gateway-v1", "instance": "a1b2c3d4",
                       "uid": UID, "owner": OWNER, "model": MODEL,
                       "envelope_mode": "synora_reply_v1:forced"}
        self.user = SimpleNamespace(pw_uid=UID, pw_name=NAME)

    def test_policy_binds_independent_account_and_path(self):
        with patch.object(gateway, "read_source_policy", side_effect=lambda *a, **k: dict(self.policy)), patch.object(
                gateway.pwd, "getpwnam", return_value=self.user), patch.object(
                gateway.pwd, "getpwuid", return_value=self.user), patch.object(
                gateway.os, "getuid", return_value=UID), patch.object(
                gateway.os, "geteuid", return_value=UID):
            self.assertEqual(gateway.load_policy(POLICY), self.policy)
            with self.assertRaises(PermissionError):
                gateway.load_policy(Path("/etc/synora/gateway.json"))
            with patch.object(gateway.os, "geteuid", return_value=0):
                with self.assertRaises(PermissionError):
                    gateway.load_policy(POLICY)
            self.policy["envelope_mode"] = "synora_reply_v1:strict"
            with self.assertRaises(ValueError):
                gateway.load_policy(POLICY)

    def test_peer_requires_exact_kernel_uid_and_cgroup(self):
        conn = Mock()
        conn.getsockopt.return_value = struct.pack("3i", 50, UID, 99)
        unit = NAME + "-worker.service"
        with patch.object(Path, "read_text", return_value="0::/system.slice/" + unit + "\n"):
            self.assertTrue(gateway._peer(conn, UID, unit))
            self.assertFalse(gateway._peer(conn, UID + 1, unit))
            self.assertFalse(gateway._peer(conn, UID, "synora-chat-worker.service"))
        with patch.object(Path, "read_text", return_value="0::/system.slice/" + unit + "/child\n"):
            self.assertFalse(gateway._peer(conn, UID, unit))

    def test_bound_callbacks_use_only_new_owner_and_fail_on_revocation(self):
        setup = Mock()
        setup.authorized.side_effect = lambda identity: identity == {"kind": "human", "id": OWNER}
        setup.status.return_value = {"configured": True}
        setup._complete.return_value = {"synthetic": True}
        enabled = [True]
        with patch.object(gateway, "load_policy", side_effect=lambda *a: dict(self.policy)), patch.object(
                gateway, "grant_active", side_effect=lambda *a: enabled[0]), patch.object(
                gateway, "_private"), patch.object(Path, "resolve", lambda self, **kw: self), patch.object(
                gateway.ModelSetup, "from_directory", return_value=setup) as load, patch.object(
                gateway, "_peer", return_value=True) as peer_check, patch.object(gateway, "start", return_value=("stop", "thread")) as listener:
            self.assertEqual(gateway.start_owner_gateway(POLICY), ("stop", "thread"))
            args, kwargs = listener.call_args
            self.assertEqual(args[0], ROOT / "gateway")
            self.assertEqual(args[1], MODEL)
            self.assertEqual(args[3], POLICY.parent / "gateway.enabled")
            load.assert_called_with(ROOT / "data" / "model-setup")
            conn = Mock()
            self.assertTrue(kwargs["peer"](conn, UID))
            peer_check.assert_called_with(conn, UID, NAME + "-worker.service")
            self.assertFalse(kwargs["peer"](conn, UID + 1))
            self.assertIs(args[2], kwargs["envelope_complete"])
            self.assertEqual(args[2]({"synthetic": True}), {"synthetic": True})
            enabled[0] = False
            self.assertFalse(kwargs["peer"](conn, UID))
            with self.assertRaises(PermissionError):
                args[2]({"synthetic": True})
            setup._complete.assert_called_once()
