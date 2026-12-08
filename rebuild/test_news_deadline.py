import asyncio
import socket
import ssl
import tempfile
import time
import unittest
from unittest.mock import patch
from urllib.error import URLError,HTTPError
from rebuild import cognition, web_lookup as web, observe
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder,tid
from rebuild import ace
import json

class NewsDeadlineTests(unittest.TestCase):
    def test_budgets(self):
        self.assertEqual(web.search_budget("auto"),20)
        self.assertEqual(web.search_budget("news"),20)
        self.assertEqual(web.search_budget("weather"),8)
        with patch.object(web,"_searxng",return_value=[]) as search:
            start=time.monotonic()
            web.search({"query":"public news"},port=8888)
            self.assertGreaterEqual(search.call_args.args[2]-start,19)
    def test_fixed_diagnostic_labels(self):
        for exc,expected in [(TimeoutError("private"),"timeout"),(URLError(TimeoutError()),"timeout"),(URLError(socket.gaierror()),"dns_error"),(ssl.SSLError(),"tls_error"),(HTTPError("https://example.org",429,"private",{},None),"http_429"),(RuntimeError("search cooldown"),"cooldown"),(RuntimeError("search busy"),"busy"),(ValueError("private"),"invalid_response"),(RuntimeError("private"),"tool_error")]:
            self.assertEqual(web.failure_reason(exc),expected)
    def test_lookup_diagnostic_and_no_extra_calls(self):
        for outcome,reason in [(TimeoutError("private"),"timeout"),({"status":"no_results"},"no_results"),({"status":"selected","source":"exa","results":[{"title":"public","url":"https://example.org/news","excerpt":"evidence"}]},None)]:
            with self.subTest(reason=reason),tempfile.TemporaryDirectory() as root:
                calls=[]; log=[]
                async def lookup(args):
                    calls.append(args)
                    if isinstance(outcome,Exception):raise outcome
                    return outcome
                ds=Recorder("DeepSeek",["正常回复"],log)
                q=Recorder("Qwen",[json.dumps({"web_lookup":{"allow":True,"query":"public news","source":"auto"}})],log)
                chat=Chat(root,[ds,q],independent_environment=True,cognitive_tools={web.TOOL:(web.DESCRIPTION,lookup)})
                owner="a"; session=chat.create(owner);turn=tid()
                ace.save_settings(chat.store,owner,"manual","B",False)
                chat.send(owner,session,turn,"DeepSeek","查询公开新闻",web_allowed=True)
                self.assertEqual(log,["Qwen","DeepSeek"])
                self.assertEqual(len(calls),1)
                with chat.store.transaction(write=False) as db:
                    records=db.execute("SELECT payload FROM events WHERE topic='rebuild.cognition.lookup.finished' AND actor=?",(owner,)).fetchall()
                    self.assertEqual(len(records),1)
                    p=json.loads(records[0]["payload"])
                self.assertEqual(p["status"],"unavailable" if reason else "selected")
                self.assertEqual(p.get("reason"),reason)
                self.assertNotIn("private",str(p))
                snap=observe.snapshot(chat,owner,session,turn)
                self.assertTrue(any(s.get("tool")==web.TOOL and s.get("label")=="查询结束" for s in snap["stages"]))
