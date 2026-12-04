import hashlib
import json
from pathlib import Path
import sqlite3
import tempfile
import unittest
from contextlib import closing
from synora.release_check import DATABASES, compare, fingerprint, main


class ReleaseCheckTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.old = Path(self.tmp.name) / "old"
        self.new = Path(self.tmp.name) / "new"
        self.a, self.b = "a" * 40, "b" * 40
        for directory in (self.old, self.new):
            directory.mkdir()
            for name in DATABASES:
                with closing(sqlite3.connect(directory / (name + ".db"))) as db:
                    db.execute("CREATE TABLE example (id INTEGER PRIMARY KEY)")
                    db.commit()
        self.contract = {"from": self.a, "to": self.b, "databases": {}}
        self.refresh_contract()

    def refresh_contract(self):
        for name in DATABASES:
            self.contract["databases"][name] = {
                "before": fingerprint(self.old / (name + ".db")),
                "after": fingerprint(self.new / (name + ".db")),
                "migration": None,
            }

    def check(self):
        return compare(self.old, self.new, self.a, self.b, self.contract)

    def change(self):
        with closing(sqlite3.connect(self.new / "private.db")) as db:
            db.execute("ALTER TABLE example ADD COLUMN value TEXT")
            db.commit()

    def test_matching_schema_is_not_release_approval(self):
        report = self.check()
        self.assertEqual(report["status"], "schema_match_only")
        self.assertFalse(report["release_authorized"])

    def test_changed_schema_without_updated_contract(self):
        self.change()
        self.assertEqual(self.check()["databases"]["private"]["state"], "fingerprint_mismatch")

    def test_forgotten_migration(self):
        self.change()
        self.refresh_contract()
        self.assertEqual(self.check()["status"], "blocked")
        self.assertEqual(self.check()["databases"]["private"]["state"], "undeclared_change")

    def test_declared_migration_still_needs_review(self):
        self.change()
        self.refresh_contract()
        self.contract["databases"]["private"]["migration"] = "reviewed-change-reference"
        self.assertEqual(self.check()["status"], "migration_review_required")
        self.assertFalse(self.check()["release_authorized"])

    def test_wrong_version(self):
        self.contract["to"] = "c" * 40
        with self.assertRaises(ValueError):
            self.check()

    def test_missing_database(self):
        (self.new / "public.db").unlink()
        with self.assertRaises(ValueError):
            self.check()

    def test_missing_declaration(self):
        del self.contract["databases"]["qwen_receipts"]
        with self.assertRaises(ValueError):
            self.check()

    def test_sidecar_rejected(self):
        (self.new / "private.db-wal").touch()
        with self.assertRaises(ValueError):
            self.check()

    def test_integrity_and_no_writes(self):
        files = list(self.old.glob("*.db")) + list(self.new.glob("*.db"))
        before = [hashlib.sha256(p.read_bytes()).digest() for p in files]
        self.check()
        self.assertEqual(before, [hashlib.sha256(p.read_bytes()).digest() for p in files])
        (self.new / "private.db").write_bytes(b"not SQLite")
        with self.assertRaises(sqlite3.Error):
            self.check()

    def test_cli_rejects_invalid_contract(self):
        path = Path(self.tmp.name) / "contract.json"
        path.write_text(json.dumps({}))
        self.assertEqual(main([str(self.old), str(self.new), self.a, self.b, str(path)]), 2)
