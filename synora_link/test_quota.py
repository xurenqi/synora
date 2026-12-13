"""Offline boundary tests against the real lab scheduler with dispatch stopped."""
import importlib.util
import unittest
from unittest.mock import patch


@unittest.skipUnless(importlib.util.find_spec("rebuild.model_lab"), "requires original lab source")
class QuotaTests(unittest.TestCase):
    def setUp(self):
        from rebuild.test_model_lab import LabTests
        from rebuild.model_lab import Lab
        fixture = LabTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.trial = fixture.trial
        self.lab = Lab(fixture.settings)
        self.addCleanup(self.lab.lock.release)
        self.addCleanup(self.lab.pool.shutdown)
        guard = patch.object(self.lab.pool, "submit")
        self.submit = guard.start()
        self.addCleanup(guard.stop)

    def test_queue_cap(self):
        for count in (0, 33):
            with self.assertRaises(ValueError):
                self.lab.submit([self.trial]*count)
        eid, _ = self.lab.submit([self.trial]*32)
        with self.assertRaisesRegex(ValueError, "queue full"):
            self.lab.submit([self.trial])
        self.assertEqual(self.submit.call_count, 1)
        self.lab.get(eid, True)
        with self.lab.db() as db:
            self.assertEqual(self.lab.used(db), 0)
        self.lab.submit([self.trial]*32)

    def test_daily_limit(self):
        self.assertEqual(self.lab.limit, 1000)
        with self.lab.db() as db:
            db.executemany("INSERT INTO runs VALUES(?,?,date('now'),'failed',?,NULL)",
                           [("a"*32, i, self.trial.model_dump_json()) for i in range(968)])
        self.lab.submit([self.trial]*32)
        with self.lab.db() as db:
            db.execute("UPDATE runs SET state='failed' WHERE state='queued'")
            self.assertEqual(self.lab.used(db), 1000)
        with self.assertRaisesRegex(ValueError, "daily experiment quota exceeded"):
            self.lab.submit([self.trial])
        self.assertEqual(self.submit.call_count, 1)
