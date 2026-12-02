import asyncio
from concurrent.futures import ThreadPoolExecutor
import hashlib
from pathlib import Path
import tempfile
import unittest
from unittest.mock import patch
from urllib.request import Request
from synora import Store, Conflict, Runtime, MockProvider
from synora.events import EventConsumer
from synora.knowledge import Knowledge
from synora.runtime import NoRedirect

class ExtensionTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.db=self.root/"test.db"
        self.s=Store(self.db)

    def test_atomic_snapshot(self):
        a=self.s.create("state","a")
        b=self.s.create("state","b")
        self.assertEqual([v["body"] for v in self.s.snapshot([b["id"],a["id"]])],["b","a"])

    def test_two_writers(self):
        a=self.s.create("state",attrs={"value":0})
        def write(value):
            try:
                Store(self.db).update(a["id"],1,attrs={"value":value})
                return "ok"
            except Conflict:
                return "conflict"
        with ThreadPoolExecutor(max_workers=2) as pool:
            self.assertCountEqual(list(pool.map(write,[1,2])),["ok","conflict"])
        self.assertEqual(len(self.s.history(a["id"])),2)

    def test_event_delivery_persists(self):
        e=self.s.emit("message",{"text":"a"})
        next_event=self.s.emit("message",{"text":"b"})
        c=EventConsumer(self.s,"consumer")
        lease=c.claim()
        self.assertEqual(lease["event"]["seq"],e)
        other=EventConsumer(Store(self.db),"consumer")
        self.assertIsNone(other.claim())
        with self.assertRaises(Conflict):
            other.finish(e,"invalid",{})
        c.finish(e,lease["ticket"],{"ok":True})
        self.assertEqual(other.status()["cursor"],e)
        self.assertEqual(other.claim()["event"]["seq"],next_event)

    def test_expired_delivery_requires_resolution(self):
        e=self.s.emit("message",{})
        c=EventConsumer(self.s,"consumer")
        with patch("synora.events.time.time",return_value=100):
            lease=c.claim(10)
        with patch("synora.events.time.time",return_value=111):
            self.assertIsNone(c.claim())
            self.assertEqual(c.status()["delivery"]["status"],"uncertain")
            with self.assertRaises(Conflict):
                c.finish(e,lease["ticket"],{})
            with self.assertRaises(ValueError):
                c.resolve(e,outcome="retry",evidence="")
            c.resolve(e,outcome="retry",evidence="test confirms no side effect")
            retry=c.claim()
            self.assertNotEqual(retry["ticket"],lease["ticket"])
            c.finish(e,retry["ticket"],{"ok":True})
            self.assertEqual(c.status()["delivery"]["attempts"],2)
            self.assertIsNone(c.claim())

    def test_knowledge_import(self):
        f=self.root/"source.txt"
        raw="本地资料".encode()
        f.write_bytes(raw)
        item=Knowledge(self.s).import_text(f)
        self.assertEqual(item["attrs"]["sha256"],hashlib.sha256(raw).hexdigest())
        self.assertEqual(self.s.search("本地资料")[0]["id"],item["id"])
        with self.assertRaises(ValueError):
            Knowledge(self.s).import_text(f,max_bytes=1)
        symlink=self.root/"link.txt"
        symlink.symlink_to(f)
        with self.assertRaises(OSError):
            Knowledge(self.s).import_text(symlink)

    def test_provider_redirect_denied(self):
        handler=NoRedirect()
        req=Request("https://example.invalid",headers={"Authorization":"Bearer synthetic"})
        self.assertIsNone(handler.redirect_request(req,None,302,"Moved",{},"https://other.invalid"))

if __name__=="__main__":
    unittest.main()
