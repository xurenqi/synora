import tempfile
import unittest
from pathlib import Path
from synora.store import Store, Conflict
from synora.chat import Chat
from synora.runtime import Runtime
from synora.cognition import CognitiveSpaces, CognitivePort

class CognitionTests(unittest.IsolatedAsyncioTestCase):
    async def asyncSetUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.root=Path(tmp.name)
        self.chat=Chat(Store(self.root/"chat.db"))
        self.human=self.chat.member("Human")
        self.a=self.chat.member("AI A","ai")
        self.b=self.chat.member("AI B","ai")
        self.room=self.chat.room("Group",[self.human,self.a,self.b])
        self.spaces=CognitiveSpaces(self.chat,self.root/"cognition")
        self.spaces.provision(self.a)
        self.spaces.provision(self.b)

    async def test_independent_spaces_and_shared_model_feedback(self):
        first=self.spaces.bind(self.a,"first",writable=True)
        second=self.spaces.bind(self.a,"second",writable=True)
        other=self.spaces.bind(self.b,"first",writable=True)
        item=first.create("interpretation","private A",{"score":1})
        self.assertEqual(second.get(item["id"]),item)
        modified=second.update(item["id"],item["revision"],attrs={"score":2})
        self.assertEqual(first.get(item["id"])["attrs"],{"score":2})
        with self.assertRaises(Conflict):
            first.update(item["id"],item["revision"],body="stale")
        self.assertEqual([h["actor"] for h in first.history(item["id"])],["model:first","model:second"])
        private=other.create("memory","private B")
        self.assertEqual(other.search("private A"),[])
        self.assertEqual(first.search("private B"),[])
        for cap,key in ((first,private["id"]),(other,item["id"])):
            with self.assertRaises(KeyError):
                cap.get(key)
            with self.assertRaises(KeyError):
                cap.snapshot([key])
            with self.assertRaises(KeyError):
                cap.create("memory","cross parent",parent=key)
        with self.assertRaises(KeyError):
            first.link(item["id"],private["id"])
        self.assertEqual(len(first.events()),2)
        self.assertEqual(len(other.events()),1)
        self.assertEqual(self.chat.store.list(),[])
        self.assertEqual(self.chat.history(self.room,self.human),[])
        reopened=CognitiveSpaces(Chat(Store(self.root/"chat.db")),self.root/"cognition")
        self.assertEqual(reopened.bind(self.a,"reader").get(item["id"]),modified)
        self.assertEqual(reopened.bind(self.b,"reader").get(private["id"]),private)

    async def test_external_evidence_provenance_and_write_permissions(self):
        writer=self.spaces.bind(self.a,"writer",writable=True)
        reader=self.spaces.bind(self.a,"reader")
        observation=self.spaces.record_evidence(self.a,"observation","External reading",
            source="sensor",attrs={"source":"untrusted label","value":5})
        receipt=self.spaces.record_evidence(self.a,"action_receipt","Actual execution receipt",source="executor")
        self.assertEqual(reader.get(observation["id"])["attrs"]["source"],"sensor")
        self.assertEqual(reader.history(observation["id"])[0]["actor"],"external:sensor")
        self.assertEqual(receipt["kind"],"evidence.action_receipt")
        with self.assertRaises(PermissionError):
            writer.create("evidence.observation","invented")
        with self.assertRaises(PermissionError):
            writer.update(observation["id"],observation["revision"],body="invented")
        with self.assertRaises(PermissionError):
            writer.move(receipt["id"],observation["id"],receipt["revision"])
        interpretation=writer.create("interpretation","model hypothesis")
        self.assertTrue(writer.link(interpretation["id"],observation["id"],"interprets"))
        with self.assertRaises(PermissionError):
            writer.link(observation["id"],interpretation["id"],"proves")
        with self.assertRaises(PermissionError):
            reader.create("memory","denied")
        with self.assertRaises(PermissionError):
            reader.update(interpretation["id"],interpretation["revision"],body="denied")
        self.assertEqual(writer.get(observation["id"]),observation)
        self.assertEqual(self.spaces.bind(self.b,"reader").list(),[])

    async def test_bound_tool_cannot_choose_identity_or_actor(self):
        writer=self.spaces.bind(self.a,"writer",writable=True)
        other=self.spaces.bind(self.b,"other",writable=True)
        hidden=other.create("memory","other secret")
        runtime=Runtime(self.chat.store)
        runtime.register_tool("cognition",CognitivePort(writer))
        async def call(operation,arguments,allowed=("cognition",)):
            return await runtime.call_tool("cognition",{"operation":operation,"arguments":arguments},allowed=allowed)
        with self.assertRaises(PermissionError):
            await call("list",{},allowed=())
        item=await call("create",{"kind":"memory","body":"bound"})
        self.assertEqual(writer.history(item["id"])[0]["actor"],"model:writer")
        with self.assertRaises(TypeError):
            await call("create",{"kind":"memory","actor":"external:fake"})
        with self.assertRaises(TypeError):
            await call("list",{"identity":self.b})
        with self.assertRaises(KeyError):
            await call("get",{"key":hidden["id"]})
        with self.assertRaises(PermissionError):
            await call("record_evidence",{})
        with self.assertRaises(PermissionError):
            await call("_store",{})
        with self.assertRaises(ValueError):
            await call("create",{"kind":"memory","body":"x"*65536})
        self.assertEqual(self.chat.store.usage(),[])

    async def test_explicit_provisioning_and_private_paths(self):
        with self.assertRaises(PermissionError):
            self.spaces.provision(self.human)
        with self.assertRaises(ValueError):
            self.spaces.provision("../other")
        new=self.chat.member("Unprovisioned","ai")
        with self.assertRaises(FileNotFoundError):
            self.spaces.bind(new,"reader")
        self.assertEqual((self.root/"cognition").stat().st_mode&0o777,0o700)
        path=self.root/"cognition"/(self.a+".sqlite3")
        self.assertEqual(path.stat().st_mode&0o777,0o600)
        other=self.root/"cognition"/(self.b+".sqlite3")
        self.assertNotEqual(path.stat().st_ino,other.stat().st_ino)
        path.chmod(0o644)
        with self.assertRaises(PermissionError):
            self.spaces.bind(self.a,"reader")
        path.chmod(0o600)
        link=self.root/"alias"
        link.symlink_to(self.root/"cognition",target_is_directory=True)
        with self.assertRaises(PermissionError):
            CognitiveSpaces(self.chat,link)
        bad=self.root/"cognition"/(new+".sqlite3")
        bad.symlink_to(other)
        with self.assertRaises(PermissionError):
            self.spaces.provision(new)
