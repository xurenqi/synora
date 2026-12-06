import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from rebuild.invites import InviteList
from rebuild.test_admin_boundary import AdminBoundaryTests
from rebuild.chat import make_app

class InviteTests(AdminBoundaryTests):
    def setUp(self):
        super().setUp()
        root=tempfile.TemporaryDirectory();self.addCleanup(root.cleanup)
        self.invites=InviteList(root.name,"owner@example.test",["friend@example.test"])
        self.auth.invites=self.invites
        self.app=make_app(self.chat,self.auth,"https://example.test",verified_principal=self.auth.authenticate,invites=self.invites)
    def test_owner_only_live_invitation_and_revoke(self):
        endpoint="/api/admin/invites"
        self.assertEqual(self.request(endpoint)[0],401)
        self.assertEqual(self.request(endpoint,"friend")[0],403)
        self.assertEqual(self.request(endpoint,"friend","POST",{"action":"add","email":"other@example.test"})[0],403)
        self.assertEqual(self.request("/","other")[0],401)
        self.assertEqual(self.request(endpoint,"owner","POST",{"action":"add","email":" Other@EXAMPLE.test "})[0],200)
        self.assertEqual(self.request("/","other")[0],200)
        self.assertEqual(self.request("/admin","other")[0],403)
        self.assertEqual(self.request(endpoint,"owner","POST",{"action":"revoke","email":"owner@example.test"})[0],400)
        self.assertEqual(self.request(endpoint,"owner","POST",{"action":"revoke","email":"other@example.test"})[0],200)
        self.assertEqual(self.request("/","other")[0],401)
        reopened=InviteList(self.invites.root,"owner@example.test",["other@example.test"])
        self.assertFalse(reopened.allows("other@example.test"))
        self.assertEqual(reopened.view()["sync"],"manual")
        self.assertEqual(self.invites.path.stat().st_mode & 0o777,0o600)
    def test_sync_preserves_owner_and_revokes_locally_on_failure(self):
        p={"id":"fixture","name":"owner","decision":"allow","reusable":False,"exclude":[],"require":[],"precedence":1,
           "include":[{"email":{"email":"owner@example.test"}}]}
        calls=[]
        def request(method,token,body=None):
            calls.append(method)
            if method=="PUT":p.update(body)
            return dict(p)
        with patch.object(self.invites,"_request",side_effect=request):
            result=self.invites.update({"action":"configure","token":"fixture_token_only_1234567890"})
            self.assertTrue(result["cloudflare_configured"]);self.assertEqual(result["sync"],"synced")
            self.assertNotIn("token",result)
            self.assertEqual(self.invites._emails(p),{"owner@example.test","friend@example.test"})
            self.invites.update({"action":"add","email":"new@example.test"})
            self.assertIn("new@example.test",self.invites._emails(p))
            self.invites.update({"action":"revoke","email":"new@example.test"})
            self.assertNotIn("new@example.test",self.invites._emails(p))
            p["include"].append({"email":{"email":"unknown@example.test"}})
            n=calls.count("PUT")
            result=self.invites.update({"action":"sync"})
            self.assertEqual(result["sync"],"pending");self.assertEqual(calls.count("PUT"),n)
        with patch.object(self.invites,"_request",side_effect=TimeoutError):
            result=self.invites.update({"action":"revoke","email":"friend@example.test"})
            self.assertEqual(result["sync"],"pending")
            self.assertEqual(self.request("/","friend")[0],401)
        self.assertEqual(self.request("/admin","owner")[0],200)
        self.assertEqual(self.invites.secret.stat().st_mode & 0o777,0o600)

if __name__=="__main__":unittest.main()
