import tempfile,json,unittest
from rebuild.test_admin_boundary import AdminBoundaryTests
from rebuild.invites import BlockList
from rebuild.chat import make_app

class BlockListTests(unittest.TestCase):
    def setUp(self):
        fixture=AdminBoundaryTests()
        fixture.setUp()
        self.addCleanup(fixture.doCleanups)
        self.fixture=fixture
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.blocks=BlockList(root.name,"owner@example.test")
        fixture.auth.invites=self.blocks
        fixture.app=make_app(fixture.chat,fixture.auth,"https://example.test",verified_principal=fixture.auth.authenticate,invites=self.blocks)
        self.request=fixture.request
    def test_open_verified_email_isolation_and_revoke(self):
        self.assertEqual(self.request("/")[0],401)
        self.assertEqual(self.request("/","newuser")[0],200)
        self.assertEqual(self.request("/admin","newuser")[0],403)
        self.assertEqual(self.request("/","newuser",claims={"aud":["b"*64]})[0],401)
        self.assertEqual(self.request("/","newuser",claims={"email":"invalid"})[0],401)
        sid=self.fixture.chat.create("newuser-subject","fixture")
        self.assertEqual(self.request("/api/history/"+sid,"friend")[0],404)
        self.assertEqual(self.request("/api/admin/invites","newuser")[0],403)
        self.assertEqual(self.request("/api/admin/invites","newuser","POST",{"action":"block","email":"friend@example.test"})[0],403)
        self.assertEqual(self.request("/api/admin/invites","owner","POST",{"action":"block","email":"owner@example.test"})[0],400)
        self.assertEqual(self.request("/api/admin/invites","owner","POST",{"action":"block","email":" NewUser@EXAMPLE.TEST "})[0],200)
        self.assertEqual(self.request("/","newuser")[0],401)
        self.assertEqual(self.request("/api/history/"+sid,"newuser")[0],401)
        self.assertFalse(BlockList(self.blocks.root,"owner@example.test").allows("newuser@example.test"))
        self.assertEqual(self.request("/admin","owner")[0],200)
        self.assertEqual(self.request("/api/admin/invites","owner","POST",{"action":"unblock","email":"newuser@example.test"})[0],200)
        self.assertEqual(self.request("/api/history/"+sid,"newuser")[0],200)
        self.assertEqual(self.blocks.path.stat().st_mode & 0o777,0o600)
        self.assertEqual(self.request("/api/admin/invites","owner","POST",{"action":"sync"})[0],400)
        self.assertEqual(self.request("/api/admin/invites","owner","POST",{"action":"configure"})[0],400)
    def test_missing_blocklist_fails_closed(self):
        self.blocks.path.unlink()
        self.assertEqual(self.request("/","newuser")[0],401)
        self.assertEqual(self.request("/admin","owner")[0],200)
