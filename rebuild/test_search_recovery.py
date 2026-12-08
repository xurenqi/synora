import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import HTTPError
from rebuild import exa_public as exa,search_convergence as sc,web_lookup as web

class FakeSession:
    created=0
    def __init__(self,deadline):
        self.deadline=deadline;self.sid="fake";FakeSession.created+=1
    def initialize(self):pass

def item():
    return web._item("Official public news","https://example.org/news","Evidence","2026-12-08")

class SearchRecoveryTests(unittest.TestCase):
    def test_session_reuse_expiry_failure_and_stateless(self):
        FakeSession.created=0
        p=exa.SessionPool()
        def use():return p.run(time.monotonic()+5,lambda session:session,FakeSession)
        first=use();self.assertIs(first,use());self.assertEqual(FakeSession.created,1)
        p.last-=exa.SESSION_IDLE+1
        second=use();self.assertIsNot(first,second)
        with self.assertRaises(TimeoutError):
            p.run(time.monotonic()+5,lambda s:(_ for _ in ()).throw(TimeoutError()),FakeSession)
        self.assertIsNot(second,use())
        third=p.session
        p.run(time.monotonic()+5,lambda s:setattr(s,"sid",None),FakeSession)
        self.assertIsNot(third,use())

    def test_retry_transient_once_shared_budget(self):
        with tempfile.TemporaryDirectory() as root:
            gate=sc.Gate(root)
            calls=[]
            def discover():
                calls.append(1)
                if len(calls)==1:raise TimeoutError()
                return [item()]
            rows,_,meta=sc.execute("public news",False,time.monotonic()+8,gate,discover,None,web._url)
            self.assertEqual(len(calls),2)
            self.assertTrue(meta["transport_retry"])
            self.assertEqual(meta["search_attempts"],2)
            self.assertEqual(len(rows),1)

    def test_no_retry_denial_or_rate_limit_or_budget(self):
        for error in (HTTPError("https://example.org",429,"limited",{"Retry-After":"60"},None),HTTPError("https://example.org",403,"denied",{},None),TimeoutError()):
            with self.subTest(error=type(error)),tempfile.TemporaryDirectory() as root:
                calls=[]
                def fail():
                    calls.append(1);raise error
                with self.assertRaises(type(error)):
                    sc.execute("public news",False,time.monotonic()+(2 if isinstance(error,TimeoutError) else 10),sc.Gate(root),fail,None,web._url)
                self.assertEqual(len(calls),1)
    def test_expired_session_retryable_only_with_valid_session(self):
        self.assertTrue(exa.retryable(exa.SessionExpired()))
        self.assertFalse(exa.retryable(HTTPError("https://example.org",404,"missing",{},None)))
        self.assertFalse(exa.retryable(HTTPError("https://example.org",503,"later",{"Retry-After":"30"},None)))
    def test_configured_fallback_and_no_permission_fallback(self):
        providers={"exa_mcp":True}
        with patch.object(web,"_searxng",return_value=[]),patch.object(exa,"search",return_value=[item()]) as alt:
            result=web.search({"query":"public news"},port=8888,providers=providers)
            self.assertEqual(result["source"],"exa")
            self.assertEqual(result["fallback_from"],"searxng")
            alt.assert_called_once()
        with patch.object(web,"_searxng",side_effect=web.PublicSourceError(403)),patch.object(exa,"search") as alt:
            with self.assertRaises(web.PublicSourceError):web.search({"query":"public news"},port=8888,providers=providers)
            alt.assert_not_called()
        with patch.object(web,"_searxng",return_value=[]),patch.object(exa,"search") as alt:
            self.assertEqual(web.search({"query":"public news"},port=8888)["status"],"no_results")
            alt.assert_not_called()
