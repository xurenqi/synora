import asyncio
import tempfile
import unittest
from pathlib import Path
from synora import Store, Conflict, Runtime, MockProvider

class FoundationTests(unittest.TestCase):
    def setUp(self):
        self.tmp = tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.path = Path(self.tmp.name) / "test.db"
        self.s = Store(self.path)

    def test_versions_and_reopen(self):
        a = self.s.create("text", "hello", {"x":1}, actor="a")
        b = self.s.update(a["id"], 1, body="new", actor="b")
        self.assertEqual(b["revision"], 2)
        with self.assertRaises(Conflict):
            self.s.update(a["id"], 1, body="stale")
        other = Store(self.path)
        self.assertEqual(other.get(a["id"])["body"], "new")
        self.assertEqual([r["actor"] for r in other.history(a["id"])], ["a","b"])
        self.assertEqual(len(other.events()), 2)

    def test_tree_and_links(self):
        a = self.s.create("root")
        b = self.s.create("child", parent=a["id"])
        self.assertEqual(self.s.list(parent=a["id"])[0]["id"],b["id"])
        with self.assertRaises(ValueError):
            self.s.move(a["id"], b["id"], 1)
        self.assertTrue(self.s.link(a["id"],b["id"]))
        self.assertFalse(self.s.link(a["id"],b["id"]))
        self.assertEqual(len(self.s.links(b["id"])),1)

    def test_search_updates(self):
        a = self.s.create("knowledge","认知机制测试 abc")
        self.assertEqual(self.s.search("认知机制")[0]["id"],a["id"])
        self.s.update(a["id"],1,body="new data")
        self.assertEqual(self.s.search("认知机制"),[])
        self.assertEqual(self.s.search("new")[0]["id"],a["id"])
        self.assertEqual(self.s.search("ew")[0]["id"],a["id"])

    def test_backup(self):
        a = self.s.create("state",attrs={"value":12})
        p = self.s.backup(Path(self.tmp.name)/"backup.db")
        self.assertEqual(Store(p).get(a["id"])["attrs"]["value"],12)
        with self.assertRaises(FileExistsError):
            self.s.backup(p)

    def test_runtime_and_usage(self):
        async def run():
            r = Runtime(self.s)
            r.register_provider(MockProvider())
            with self.assertRaises(ValueError):
                await r.respond("mock",[{"role":"user","content":"hi"}],event_seq=999)
            key = self.s.create("rule","fixed")["id"]
            seq = self.s.emit("message",{"text":"hi"})
            result = await r.respond("mock",r.context([key],[{"role":"user","content":"hi"}]),event_seq=seq)
            self.assertEqual(result.text,"hi")
            self.assertEqual(len(self.s.usage()),1)
            seen=[]
            async def handler(event):
                seen.append(event["seq"])
            r.subscribe("message",handler)
            await r.dispatch(self.s.events(after=seq-1)[0])
            self.assertEqual(seen,[seq])
            async def tool(args):
                return args
            r.register_tool("echo",tool)
            with self.assertRaises(PermissionError):
                await r.call_tool("echo",{},allowed=set())
            self.assertEqual(await r.call_tool("echo",{"x":1},allowed={"echo"}),{"x":1})
        asyncio.run(run())

if __name__ == "__main__":
    unittest.main()
