"""Independent adapter with a real local ledger and simulated transport only."""
import json
import unittest
from copy import deepcopy

from synora.claim_native_application import NativeApplication, SLOT
from synora.independent_native_client import bind_completion
from synora.store import Conflict
import test_claim_native_application as fixture


class IndependentClientTests(unittest.TestCase):
    setUp = fixture.NativeIntegrationTests.setUp
    open = fixture.NativeIntegrationTests.open
    admit = fixture.NativeIntegrationTests.admit
    proposal = fixture.NativeIntegrationTests.proposal

    def bind(self, seq, exchange, *, authorize=fixture.yes, variant="v1"):
        native = NativeApplication(self.app, prompt_variant=variant)
        with self.app.store.transaction(write=False) as db:
            row = self.app._row(db, seq)
            case, expected, _ = native._request(db, row)
        return native, bind_completion(case, exchange, authorize=authorize,
                                       prompt_variant=variant), expected

    def test_reviewed_commit_and_cached_receipt(self):
        seq, evidence = self.admit()
        calls = []

        def exchange(raw):
            wire = json.loads(raw)
            calls.append(wire)
            self.assertEqual(wire["model"], "deepseek-flash")
            self.assertIs(wire["stream"], False)
            self.assertEqual(wire["thinking"], {"type": "disabled"})
            return json.dumps(self.proposal(wire)).encode()

        native, complete, _ = self.bind(seq, exchange, variant="scope-v2")
        self.assertEqual(native.infer(seq, complete, authorize=fixture.yes)["proposal_status"], "preview")
        self.assertEqual(native.infer(seq, complete, authorize=fixture.yes)["status"], "cached")
        self.assertEqual(len(calls), 1)
        p = native.preview(seq, authorize=fixture.yes)
        self.assertEqual(self.cap.get(self.target)["revision"], 1)
        with self.assertRaises(PermissionError):
            native.apply(seq, p["native_review_digest"], approved=False, authorize=fixture.yes)
        result = native.apply(seq, p["native_review_digest"], approved=True, authorize=fixture.yes)
        self.assertEqual(result["revision"], 2)
        reopened = NativeApplication(self.open(), prompt_variant="scope-v2")
        self.assertEqual(reopened.apply(seq, p["native_review_digest"], approved=True,
                                        authorize=fixture.yes), result)
        self.assertEqual(self.cap.get(self.target)["attrs"]["records"][0]["evidence_id"], evidence["id"])
        with self.app.store.transaction(write=False) as db:
            self.assertEqual(db.execute("select count(*) from model_calls").fetchone()[0], 1)
            self.assertEqual(db.execute("select count(*) from usage").fetchone()[0], 1)

    def test_transport_error_is_uncertain_no_resend(self):
        seq, _ = self.admit()
        calls = []

        def exchange(raw):
            calls.append(raw)
            raise TimeoutError("synthetic transport timeout")

        native, complete, _ = self.bind(seq, exchange)
        self.assertEqual(native.infer(seq, complete, authorize=fixture.yes)["status"], "uncertain")
        with self.assertRaises(Conflict):
            NativeApplication(self.open()).infer(seq, complete, authorize=fixture.yes)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.cap.get(self.target)["revision"], 1)

    def test_completed_invalid_response_cannot_apply(self):
        seq, _ = self.admit()
        calls = []

        def exchange(raw):
            calls.append(raw)
            return b'{"choices":[],"choices":[]}'

        native, complete, _ = self.bind(seq, exchange)
        self.assertEqual(native.infer(seq, complete, authorize=fixture.yes)["proposal_status"],
                         "invalid_envelope")
        self.assertEqual(native.infer(seq, complete, authorize=fixture.yes)["status"], "cached")
        with self.assertRaises(Conflict):
            native.preview(seq, authorize=fixture.yes)
        self.assertEqual(len(calls), 1)
        self.assertEqual(self.cap.get(self.target)["revision"], 1)

    def test_revocation_and_snapshot_mismatch_block_exchange(self):
        seq, _ = self.admit()
        allowed = True
        def grant():
            return allowed
        def exchange(raw):
            self.fail("unauthorized or changed request must not reach exchange")
        _, complete, expected = self.bind(seq, exchange, authorize=grant)
        changed = deepcopy(expected)
        changed["max_tokens"] = 513
        with self.assertRaises(Conflict):
            complete(changed)
        allowed = False
        with self.assertRaises(PermissionError):
            complete(expected)
        with self.app.store.transaction(write=False) as db:
            self.assertEqual(db.execute("select count(*) from model_calls").fetchone()[0], 0)
