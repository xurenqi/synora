import unittest
from copy import deepcopy
from synora.scope_vocabulary_history import VocabularyHistory
from synora.scope_vocabulary import UnknownScope
from synora.store import Conflict
from synora.claim_proposal import _digest

BASE={"tickets":{"tier":{"aliases":[],"values":{"ordinary":[],"vip":[]}}}}
def yes():return True
def extension():
    s=deepcopy(BASE);s["tickets"]["tier"]["aliases"]=["ticket_type"]
    s["tickets"]["tier"]["values"]["staff"]=[]
    return s
class VocabularyHistoryTests(unittest.TestCase):
    def setUp(self):
        self.h=VocabularyHistory("synthetic-fixture",BASE)
    def preview(self,s=None):
        return self.h.preview(extension() if s is None else s,reviewer="fixture-reviewer",evidence="Explicit synthetic definition of ticket_type and staff.")
    def commit(self,p):
        return self.h.commit(p,p["review_digest"],approved=True,authorize=yes)
    def test_additions_and_history(self):
        p=self.preview();before=self.h.head()
        self.assertEqual(self.h.current()["revision"],1)
        self.assertEqual(p["snapshot"]["parent_sha256"],before)
        r=self.commit(p)
        self.assertEqual(r["snapshot"]["revision"],2)
        self.assertNotEqual(self.h.head(),before)
        with self.assertRaises(UnknownScope):self.h.vocabulary(1).normalize("tickets",{"ticket_type":"vip"})
        self.assertEqual(self.h.vocabulary(2).normalize("tickets",{"ticket_type":"vip"}),{"tier":"vip"})
        self.assertEqual(self.h.vocabulary().normalize("tickets",{"tier":"staff"}),{"tier":"staff"})
        r["snapshot"]["spec"].clear()
        self.assertEqual(self.h.current()["spec"],extension())
    def test_missing_permission(self):
        p=self.preview();old=self.h.head()
        for approved,auth in ((False,yes),(True,lambda:False),(True,lambda:1)):
            with self.assertRaises(PermissionError):self.h.commit(p,p["review_digest"],approved=approved,authorize=auth)
        self.assertEqual(self.h.head(),old)
    def test_stale_preview_rejected(self):
        p=self.preview();self.commit(p)
        with self.assertRaises(Conflict):self.commit(p)
        self.assertEqual(self.h.current()["revision"],2)
    def test_modified_preview_not_covered_by_approval(self):
        p=self.preview();digest=p["review_digest"];q=deepcopy(p)
        q["snapshot"]["change"]["evidence"]="Different statement."
        q["review_digest"]=_digest(q["snapshot"])
        with self.assertRaises(Conflict):self.h.commit(q,digest,approved=True,authorize=yes)
        q=deepcopy(p);q["snapshot"]["change"]["additions"]=[]
        q["review_digest"]=_digest(q["snapshot"])
        with self.assertRaises(Conflict):self.commit(q)
    def test_removal_remap_and_no_change_rejected(self):
        p=self.preview();self.commit(p)
        for spec in (BASE,extension()):
            with self.assertRaises(Conflict):self.preview(spec)
        s=extension();s["tickets"]["tier"]["aliases"]=[];s["tickets"]["ticket_type"]={"aliases":[],"values":{"vip":[]}}
        with self.assertRaises(Conflict):self.preview(s)
    def test_alias_collision_and_duplicate_rejected(self):
        s=extension();s["tickets"]["tier"]["values"]["vip"]=["staff"]
        with self.assertRaises(ValueError):self.preview(s)
        s=extension();s["tickets"]["tier"]["aliases"]=["ticket_type","ticket_type"]
        with self.assertRaises(ValueError):self.preview(s)
    def test_empty_review_rejected(self):
        with self.assertRaises(ValueError):self.h.preview(extension(),reviewer="fixture",evidence="")
    def test_reopen_pins_and_tamper(self):
        g=self.h.head();self.commit(self.preview());head=self.h.head();history=self.h.export()
        def reopen(h,scope="synthetic-fixture",pin=head):
            return VocabularyHistory.reopen(h,expected_scope=scope,expected_genesis_sha256=g,expected_head_sha256=pin)
        self.assertEqual(reopen(history).export(),history)
        with self.assertRaises(Conflict):reopen(history,scope="other")
        with self.assertRaises(Conflict):reopen(history,pin=g)
        with self.assertRaises(Conflict):reopen(history[:1])
        tampered=deepcopy(history);tampered[1]["change"]["evidence"]="Changed"
        with self.assertRaises(Conflict):reopen(tampered)
        tampered=deepcopy(history);tampered[1]["parent_sha256"]="wrong"
        with self.assertRaises(Conflict):reopen(tampered)
    def test_foreign_scope_preview_rejected(self):
        other=VocabularyHistory("other",BASE)
        p=other.preview(extension(),reviewer="fixture",evidence="Definition")
        with self.assertRaises(Conflict):self.commit(p)
if __name__=="__main__":unittest.main()
