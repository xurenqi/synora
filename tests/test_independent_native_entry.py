"""Independent owner configuration integration, with synthetic HTTP only."""
import json
from pathlib import Path
import unittest
from unittest.mock import patch
from urllib.error import URLError

from synora.model_setup import ModelSetup
from synora.independent_native_entry import infer_independent
from synora.independent_native_wire import ENDPOINT
from synora.store import Conflict
import test_claim_chat_native_intake as fixture
from test_claim_native_application import response, yes


class IndependentEntryTests(unittest.IsolatedAsyncioTestCase):
    open = fixture.NativeIntakeTests.open
    build = fixture.NativeIntakeTests.build
    send = fixture.NativeIntakeTests.send
    claim = fixture.NativeIntakeTests.claim
    proposal = fixture.NativeIntakeTests.proposal
    select = fixture.NativeIntakeTests.select
    capture = fixture.NativeIntakeTests.capture
    admit = fixture.NativeIntakeTests.admit
    counts = fixture.NativeIntakeTests.counts
    task = fixture.NativeIntakeTests.task
    reopen = fixture.NativeIntakeTests.reopen

    def setUp(self):
        fixture.NativeIntakeTests.setUp(self)

    def configured(self):
        # Use an independently created directory inside the synthetic fixture.
        import tempfile
        temp = tempfile.TemporaryDirectory()
        self.addCleanup(temp.cleanup)
        setup = ModelSetup(Path(temp.name), self.human)
        setup.save("sk-synthetic-fixture-000001")
        return setup, {"kind": "human", "id": self.human}

    async def test_owner_native_inference_and_review(self):
        setup, owner = self.configured()
        e, _, _ = await self.task("以后报告使用CSV。")
        requests = []
        class FakeResponse:
            def __enter__(self): return self
            def __exit__(self,*args): return False
            def read(self,n): return json.dumps(response([],["current_turn"])).encode()
        class FakeOpener:
            def open(self,req,timeout):
                requests.append((req,timeout))
                return FakeResponse()
        with patch("synora.model_setup.build_opener",return_value=FakeOpener()):
            r = infer_independent(self.queue,e["seq"],setup,identity=owner,
                                  authorize=yes,allow_network=True)
            cached = infer_independent(self.queue,e["seq"],setup,identity=owner,
                                       authorize=yes,allow_network=True)
        self.assertEqual(r["proposal_status"],"no_change")
        self.assertEqual(cached["status"],"cached")
        self.assertEqual(len(requests),1)
        req, timeout = requests[0]
        self.assertEqual(req.full_url,ENDPOINT)
        self.assertEqual(timeout,30)
        body = json.loads(req.data)
        self.assertIs(body["tools"][0]["function"]["strict"],True)
        self.assertIs(body["stream"],False)
        self.assertEqual(body["max_tokens"],512)
        self.assertEqual(body["thinking"],{"type":"disabled"})
        self.assertEqual(req.get_header("Authorization"),"Bearer sk-synthetic-fixture-000001")
        self.assertEqual(self.cap.get(self.target)["revision"],1)
        preview = self.queue.preview_native(e["seq"])
        result = self.queue.apply_native(e["seq"],preview["vocabulary_review_digest"],approved=True)
        self.assertEqual(result["status"],"no_change")

    async def test_disabled_or_wrong_owner_never_opens_network(self):
        setup, owner = self.configured()
        e, _, _ = await self.task("以后报告使用CSV。")
        with patch("synora.model_setup.build_opener") as opener:
            for identity, grant, enabled in (
                (owner,yes,False),(owner,lambda:False,True),
                ({"kind":"ai","id":self.human},yes,True),
                ({"kind":"human","id":"b"*32},yes,True),
            ):
                with self.assertRaises(PermissionError):
                    infer_independent(self.queue,e["seq"],setup,identity=identity,
                                      authorize=grant,allow_network=enabled)
            opener.assert_not_called()
        self.assertEqual(self.queue.native_status(e["seq"])["call_status"],"not_started")

    async def test_http_failure_uncertain_no_resend(self):
        setup, owner = self.configured()
        e, _, _ = await self.task("以后报告使用CSV。")
        with patch("synora.model_setup.build_opener") as opener:
            opener.return_value.open.side_effect = URLError("synthetic connection failure")
            r = infer_independent(self.queue,e["seq"],setup,identity=owner,
                                  authorize=yes,allow_network=True)
            self.assertEqual(r["status"],"uncertain")
            with self.assertRaises(Conflict):
                infer_independent(self.queue,e["seq"],setup,identity=owner,
                                  authorize=yes,allow_network=True)
            self.assertEqual(opener.return_value.open.call_count,1)
        self.assertEqual(self.cap.get(self.target)["revision"],1)

    async def test_separate_release_scope_and_revocation(self):
        from synora.independent_native_release import IndependentNativeRelease
        import time
        setup, owner = self.configured()
        e, _, _ = await self.task("以后报告使用CSV。")
        policy = {"owner": self.human, "room": self.room, "identity": self.ai,
                  "target": self.target, "policy_hash": self.queue.policy_hash,
                  "after_chat_event": e["seq"]-1, "expires": int(time.time())+120,
                  "grant": "/run/synora/synora-independent-native.enabled"}
        with patch("synora.independent_native_release.read_source_policy",
                   return_value=policy.copy()) as read, patch(
                   "synora.independent_native_release.grant_active",return_value=True) as grant:
            release = IndependentNativeRelease(self.queue,setup,"/etc/synora/native.json")
            read.assert_called_with(Path("/etc/synora/native.json"),protected=True)
            self.assertTrue(release.allowed(owner,e["seq"]))
            self.assertFalse(release.allowed(owner,e["seq"]-1))
            self.assertFalse(release.allowed({"kind":"ai","id":self.human},e["seq"]))
            with patch("synora.independent_native_release.infer_independent",
                       return_value={"status":"fixture"}) as infer:
                with self.assertRaises(PermissionError):
                    release.infer(e["seq"],identity=owner)
                self.assertEqual(release.infer(e["seq"],identity=owner,allow_network=True),
                                 {"status":"fixture"})
                infer.assert_called_once()
                check = infer.call_args.kwargs["authorize"]
                grant.return_value=False
                self.assertFalse(check())
                with self.assertRaises(PermissionError):
                    release.infer(e["seq"],identity=owner,allow_network=True)
                grant.return_value=True
                read.return_value={**policy,"expires":policy["expires"]+1}
                self.assertFalse(check())
                read.return_value=policy.copy()
                with patch("synora.independent_native_release.time.time",return_value=policy["expires"]):
                    self.assertFalse(check())
            read.return_value={**policy,"target":"b"*32}
            with self.assertRaises(PermissionError):
                IndependentNativeRelease(self.queue,setup,"/etc/synora/native.json")
            read.return_value={**policy,"grant":"/run/synora/shared.enabled"}
            with self.assertRaises(ValueError):
                IndependentNativeRelease(self.queue,setup,"/etc/synora/native.json")
