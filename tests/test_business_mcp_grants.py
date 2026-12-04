"""Persistent business grant policy tests; only synthetic policy files."""
import json
import tempfile
import time
import unittest
from pathlib import Path
from unittest.mock import patch
from synora.business_grants import BusinessGrants
from synora.chat_worker import read_source_policy


class BusinessGrantTests(unittest.TestCase):
    def setUp(self):
        tmp=tempfile.TemporaryDirectory()
        self.addCleanup(tmp.cleanup)
        self.path=Path(tmp.name)/"synora-business-grants.json"
        self.issuer="https://example.cloudflareaccess.com"
        self.audience="b"*64
        self.owner="a"*32
        self.other="c"*32
        self.identity={"kind":"human","id":self.owner}
        self.future=int(time.time())+600

    def grant(self):
        return BusinessGrants(self.path,issuer=self.issuer,
            audience=self.audience,members=[self.owner,self.other])

    def write(self,grants,**changes):
        self.path.write_text(json.dumps({"issuer":self.issuer,
            "audience":self.audience,"grants":grants,**changes}))

    def fixture_read(self,path,*,protected):
        # CI temporary directories are intentionally NOT trusted root paths.
        self.assertIs(protected,True)
        return read_source_policy(path,protected=False)

    def test_restart_and_independent_revocation(self):
        with patch("synora.business_grants.read_source_policy",self.fixture_read):
            self.assertFalse(self.grant()(self.identity))
            self.write({self.owner:self.future,self.other:self.future})
            running=self.grant()
            self.assertTrue(running(self.identity))
            self.assertTrue(self.grant()(self.identity))
            self.write({self.other:self.future})
            self.assertFalse(running(self.identity))
            self.assertTrue(running({"kind":"human","id":self.other}))
            self.path.unlink()
            self.assertFalse(running({"kind":"human","id":self.other}))

    def test_expiry_invalid_scope_and_untrusted_file(self):
        g=self.grant()
        self.write({self.owner:self.future})
        self.assertFalse(g(self.identity))  # actual protected reader rejects /tmp
        with patch("synora.business_grants.read_source_policy",self.fixture_read):
            self.assertTrue(g(self.identity))
            self.assertFalse(g({"kind":"ai","id":self.owner}))
            for grants,changes in (
                ({self.owner:int(time.time())-1},{}),
                ({self.owner:True},{}),
                ({self.owner:self.future,"d"*32:self.future},{}),
                ({self.owner:self.future},{"audience":"e"*64}),
                ({self.owner:self.future},{"issuer":"https://other.cloudflareaccess.com"}),
                ({self.owner:self.future},{"unexpected":True}),
            ):
                self.write(grants,**changes)
                self.assertFalse(g(self.identity))
            self.path.write_text("{")
            self.assertFalse(g(self.identity))
