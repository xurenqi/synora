import json
import subprocess
import sys
import tempfile
import threading
import unittest
from concurrent.futures import ThreadPoolExecutor
from copy import deepcopy
from pathlib import Path
from synora.chat import Chat
from synora.cognition import CognitiveSpaces
from synora.scope_vocabulary_history import VocabularyHistory
from synora.scope_vocabulary_store import VocabularyStore,TOPIC
from synora.scope_vocabulary import ScopeVocabulary,UnknownScope
from synora.store import Store,Conflict

BASE={"documents":{"audience":{"aliases":[],"values":{"public":[],"internal":[]}}}}
def yes():return True
def expanded(alias="recipient"):
    s=deepcopy(BASE)
    s["documents"]["audience"]["aliases"]=[alias]
    return s

class PersistentVocabularyTests(unittest.TestCase):
    def setUp(self):
        self.tmp=tempfile.TemporaryDirectory()
        self.addCleanup(self.tmp.cleanup)
        self.root=Path(self.tmp.name)
        self.chat=Chat(Store(self.root/"chat.db"))
        self.identity=self.chat.member("Vocabulary fixture","ai")
        self.spaces=CognitiveSpaces(self.chat,self.root/"private")
        self.spaces.provision(self.identity)
        self.v=VocabularyStore(self.spaces,self.identity)
        self.genesis=VocabularyHistory(self.identity,BASE).head()
    def initialize(self):
        return self.v.initialize(BASE,self.genesis,approved=True,authorize=yes)
    def preview(self,v=None,alias="recipient"):
        return (v or self.v).preview(expanded(alias),reviewer="fixture reviewer",evidence="Explicit synthetic alias definition.",authorize=yes)
    def commit(self,p,v=None,authorize=yes):
        return (v or self.v).commit(p,p["review_digest"],approved=True,authorize=authorize)
    def test_explicit_initialization(self):
        with self.assertRaises(Conflict):self.v.read(authorize=yes)
        with self.assertRaises(PermissionError):self.v.initialize(BASE,self.genesis,approved=False,authorize=yes)
        with self.assertRaises(Conflict):self.v.initialize(BASE,"wrong",approved=True,authorize=yes)
        with self.v.store.transaction(write=False) as db:
            self.assertEqual(self.v._tables(db),set())
        r=self.initialize()
        self.assertEqual(r["head_sha256"],self.genesis)
        with self.assertRaises(Conflict):self.initialize()
    def test_preview_has_no_effect_and_denied_commit(self):
        self.initialize()
        before=self.v.read(authorize=yes);p=self.preview()
        self.assertEqual(self.v.read(authorize=yes),before)
        with self.assertRaises(PermissionError):self.commit(p,authorize=lambda:False)
        self.assertEqual(self.v.read(authorize=yes),before)
        with self.assertRaises(PermissionError):self.v.preview(expanded(),reviewer="fixture",evidence="test",authorize=lambda:False)
    def test_atomic_commit_and_historical_mapping(self):
        self.initialize();p=self.preview();r=self.commit(p)
        data=self.v.read(authorize=yes,expected_head_sha256=r["head_sha256"])
        self.assertEqual(len(data["history"]),2)
        self.assertEqual(data["history"][0]["spec"],BASE)
        self.assertEqual(data["snapshot"],r["snapshot"])
        with self.assertRaises(UnknownScope):ScopeVocabulary(data["history"][0]["spec"]).normalize("documents",{"recipient":"internal"})
        self.assertEqual(ScopeVocabulary(data["snapshot"]["spec"]).normalize("documents",{"recipient":"internal"}),{"audience":"internal"})
        with self.v.store.transaction(write=False) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events WHERE topic=?",(TOPIC,)).fetchone()[0],2)
            self.assertEqual(db.execute("PRAGMA quick_check").fetchone()[0],"ok")
        with self.assertRaises(Conflict):self.v.read(authorize=yes,expected_head_sha256=self.genesis)
    def test_independent_process_reopen(self):
        self.initialize();r=self.commit(self.preview())
        script="""import sys,json
from pathlib import Path
from synora.chat import Chat
from synora.store import Store
from synora.cognition import CognitiveSpaces
from synora.scope_vocabulary_store import VocabularyStore
p=Path(sys.argv[1]);v=VocabularyStore(CognitiveSpaces(Chat(Store(p/'chat.db')),p/'private'),sys.argv[2])
print(json.dumps(v.read(authorize=lambda:True,expected_head_sha256=sys.argv[3])))"""
        result=subprocess.run([sys.executable,"-B","-c",script,str(self.root),self.identity,r["head_sha256"]],check=True,capture_output=True,text=True,timeout=15)
        self.assertEqual(json.loads(result.stdout),self.v.read(authorize=yes))
    def test_concurrent_stale_preview(self):
        self.initialize()
        other=VocabularyStore(self.spaces,self.identity)
        proposals=[self.preview(),self.preview(other,"target_group")]
        start=threading.Barrier(2)
        def submit(args):
            v,p=args;start.wait(timeout=5)
            try:return ("applied",self.commit(p,v))
            except Conflict:return ("stale",None)
        with ThreadPoolExecutor(max_workers=2) as pool:
            results=list(pool.map(submit,zip([self.v,other],proposals)))
        self.assertCountEqual([r[0] for r in results],["applied","stale"])
        self.assertEqual(self.v.read(authorize=yes)["snapshot"]["revision"],2)
        with self.v.store.transaction(write=False) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events WHERE topic=?",(TOPIC,)).fetchone()[0],2)
    def test_revoked_before_write_rolls_back(self):
        self.initialize();p=self.preview();before=self.v.read(authorize=yes)
        checks=iter([True,True,False])
        with self.assertRaises(PermissionError):self.commit(p,authorize=lambda:next(checks))
        self.assertEqual(self.v.read(authorize=yes),before)
    def test_audit_insert_failure_rolls_back(self):
        self.initialize();p=self.preview();before=self.v.read(authorize=yes)
        # Inject a fixture-only failure after event insertion.
        import sqlite3
        with self.v.store.transaction() as db:
            db.execute("""CREATE TRIGGER reject_revision BEFORE INSERT ON scope_vocabulary_revisions_v1
                BEGIN SELECT RAISE(ABORT,'fixture failure'); END""")
        with self.assertRaises(sqlite3.IntegrityError):self.commit(p)
        self.assertEqual(self.v.read(authorize=yes),before)
        with self.v.store.transaction(write=False) as db:
            self.assertEqual(db.execute("SELECT count(*) FROM events WHERE topic=?",(TOPIC,)).fetchone()[0],1)
    def test_identity_isolation(self):
        self.initialize();p=self.preview()
        identity=self.chat.member("Other fixture","ai");self.spaces.provision(identity)
        other=VocabularyStore(self.spaces,identity)
        other.initialize(BASE,VocabularyHistory(identity,BASE).head(),approved=True,authorize=yes)
        with self.assertRaises(Conflict):self.commit(p,other)
        self.assertEqual(other.read(authorize=yes)["snapshot"]["revision"],1)
        self.assertEqual(self.v.read(authorize=yes)["snapshot"]["revision"],1)
    def test_event_mismatch_rejected(self):
        self.initialize();r=self.commit(self.preview())
        with self.v.store.transaction() as db:db.execute("UPDATE events SET payload='{}' WHERE seq=?",(r["event"],))
        with self.assertRaises(Conflict):self.v.read(authorize=yes)

if __name__=="__main__":unittest.main()
