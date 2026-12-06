import json
import tempfile
import unittest
from unittest.mock import patch
from rebuild import ace, cognition, observe, web_lookup as web
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder, tid

class PublicWebTests(unittest.TestCase):
    def test_configuration_and_query_constraints(self):
        self.assertEqual(web.configured_tools({}),{})
        self.assertEqual(web.configured_tools({"SYNORA_WEB_ENABLED":"1","SYNORA_SEARXNG_PORT":"80"}),{})
        self.assertIn(web.TOOL,web.configured_tools({"SYNORA_WEB_ENABLED":"1","SYNORA_SEARXNG_PORT":"8888"}))
        for bad in ("name@example.com","password: test","12345678901","!google test","http://localhost","密钥：ABC"):
            self.assertIsNone(web.clean_query({"query":bad}),bad)
        self.assertIsNone(web.clean_query({"query":"FF Logs","url":"https://example.com"}))
        self.assertEqual(web.clean_query({"query":"FF Logs 公开战斗记录"})["query"],"FF Logs 公开战斗记录")
        for url in ("http://example.com","https://127.0.0.1/","https://10.0.0.1/","https://name@example.org/","https://example.org:1234/","https://localhost/"):
            self.assertIsNone(web._url(url))
        with patch.object(web.socket,"getaddrinfo",return_value=[(2,1,6,"",("169.254.169.254",443))]):
            with self.assertRaises(ValueError): web._public_ips("example.org")

    def test_release_source_allowlist(self):
        import asyncio
        invoke=web.configured_tools({"SYNORA_WEB_ENABLED":"1"})[web.TOOL][1]
        with patch.object(web,"search",return_value={"status":"selected"}) as search:
            for source in ("wikipedia","auto"):
                result=asyncio.run(invoke({"query":"public test","source":source}))
                self.assertEqual(result["status"],"not_configured")
            search.assert_not_called()
            self.assertEqual(asyncio.run(invoke({"query":"public test","source":"github"}))["status"],"selected")
            search.assert_called_once()
        self.assertEqual(web.configured_tools({"SYNORA_WEB_ENABLED":"1","SYNORA_WEB_SOURCES":"auto"}),{})

    def test_search_routing_and_budget(self):
        item={"title":"Public article","url":"https://example.org/article","excerpt":"a"*420}
        with patch.object(web,"_github",return_value=[item,item]) as api,patch.object(web,"_searxng") as search:
            result=web.search({"query":"Synora","source":"github"})
            self.assertEqual(len(result["results"]),1)
            api.assert_called_once()
            search.assert_not_called()
        self.assertEqual(web.search({"query":"FF Logs"})["status"],"not_configured")
        with patch.object(web,"_searxng",return_value=[{"title":"x"*150,"url":"https://example.org/"+str(i),"excerpt":"a"*420} for i in range(10)]) as api,patch.object(web,"_read_article",return_value="b"*1200) as reader:
            result=web.search({"query":"FF Logs","read_article":True},port=8888,hosts={"example.org"})
            self.assertLessEqual(len(json.dumps(result,ensure_ascii=False)),web.MAX_EVIDENCE)
            self.assertLessEqual(len(result["results"]),4)
            reader.assert_called_once()
        with patch.object(web,"_https") as fetch:
            self.assertIsNone(web._read_article({"url":"https://example.org/logout"}, {"example.org"}, 1))
            self.assertIsNone(web._read_article({"url":"https://example.org/article?token=test"}, {"example.org"}, 1))
            self.assertIsNone(web._read_article({"url":"https://other.org/article"}, {"example.org"}, 1))
            fetch.assert_not_called()

    def test_model_gate_and_per_turn_consent(self):
        for consent,allowed,failed in ((False,True,False),(True,False,False),(True,True,True),(True,True,False)):
            with self.subTest(consent=consent,allowed=allowed,failed=failed),tempfile.TemporaryDirectory() as root:
                log=[];calls=[]
                async def search(args):
                    calls.append(args)
                    if failed: raise RuntimeError("offline")
                    return {"source":"github","status":"selected","results":[{"url":"https://github.com/example/public","title":"Public source","excerpt":"test result"}]}
                ds=Recorder("DeepSeek",["正常回复"],log)
                q=Recorder("Qwen",[json.dumps({"web_lookup":{"allow":allowed,"query":"公开项目","source":"github"}})],log)
                chat=Chat(root,[ds,q],independent_environment=True,cognitive_tools={web.TOOL:(web.DESCRIPTION,search)})
                owner="a";session=chat.create(owner)
                ace.save_settings(chat.store,owner,"manual","B",False)
                turn=tid()
                out=chat.send(owner,session,turn,"DeepSeek","查询公开项目",web_allowed=consent)
                self.assertEqual(out["state"],"done")
                self.assertEqual(log,["Qwen","DeepSeek"])
                self.assertEqual(len(calls),int(consent and allowed))
                snap=observe.snapshot(chat,owner,session,turn)
                self.assertEqual(chat.history(owner,session)[0]["answer"],"正常回复")
                if consent and allowed and not failed:
                    self.assertIn("https://github.com/example/public",ds.requests[-1][-2]["content"])
                    self.assertIn("搜索公开网络",json.dumps(observe.public_projection(snap),ensure_ascii=False))
                else:
                    self.assertNotIn("test result",str(ds.requests))
                self.assertEqual(chat.send(owner,session,turn,"DeepSeek","查询公开项目",web_allowed=consent),out)
                self.assertEqual(len(calls),int(consent and allowed))

    def test_ambiguous_selection_does_not_trigger_network(self):
        p=cognition.preflight_packet({"web_lookup":{"allow":True,"query":"公开项目"},"time_lookup":{}})
        self.assertTrue(p["lookup_unavailable"])
        self.assertNotIn("web_lookup",p)


    def test_weather_and_redundant_clock(self):
        packet={"need":"天气预报","web_lookup":{"allow":True,"query":"上海天气预报 明天","source":"weather","read_article":False},"time_lookup":{"timezone":"Asia/Shanghai"}}
        p=cognition.preflight_packet(packet)
        self.assertEqual(p["web_lookup"]["query"],"上海")
        self.assertNotIn("time_lookup",p)
        self.assertNotIn("lookup_unavailable",p)
        denied={**packet,"web_lookup":{**packet["web_lookup"],"allow":False}}
        self.assertTrue(cognition.preflight_packet(denied)["lookup_unavailable"])
        self.assertTrue(cognition.preflight_packet({**packet,"history_lookup":{"order":"oldest","query":""}})["lookup_unavailable"])
        self.assertIsNone(web.clean_query({"source":"weather","query":"name@example.com 天气预报 明天"}))
        self.assertEqual(web.clean_query({"source":"weather","query":"Shanghai,CN"})["query"],"Shanghai,CN")
        for consent in (True,False):
            with self.subTest(consent=consent),tempfile.TemporaryDirectory() as root:
                log=[];calls=[]
                async def search(args):
                    calls.append(args)
                    return {"source":"weather","status":"selected","results":[{"url":"https://open-meteo.com/","title":"上海天气","excerpt":"明日预报降水概率30%"}]}
                ds=Recorder("DeepSeek",["正常回复"],log)
                q=Recorder("Qwen",[json.dumps(packet,ensure_ascii=False)],log)
                chat=Chat(root,[ds,q],independent_environment=True,cognitive_tools={web.TOOL:(web.DESCRIPTION,search)})
                owner="a";session=chat.create(owner)
                ace.save_settings(chat.store,owner,"manual","B",False)
                turn=tid()
                out=chat.send(owner,session,turn,"DeepSeek","明天上海会下雨吗？",web_allowed=consent)
                self.assertEqual(out["state"],"done")
                self.assertEqual(log,["Qwen","DeepSeek"])
                self.assertEqual(len(calls),int(consent))
                if consent:
                    self.assertEqual(calls[0]["query"],"上海")
                    self.assertIn("https://open-meteo.com/",str(ds.requests))
                else:
                    self.assertNotIn("https://open-meteo.com/",str(ds.requests))


    def test_web_consent_overrides_auto_route_only(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[],independent_environment=True)
            owner="a"
            def choose(scores,consent=True,available=True):
                with chat.store.transaction() as db:
                    return ace.choose_dispatch(db,owner,tid(),{"version":1,"scores":scores,"metrics":{}},cognition_available=available,web_allowed=consent)
            for scores in ({"A":.95,"B":.03,"C":.02},{"C":.95,"A":.03,"B":.02},{},{"B":.95,"A":.03,"C":.02}):
                result=choose(scores)
                self.assertEqual((result["route"],result["reason"]),("B","web_consent_preflight"))
                self.assertEqual(result["scores"],scores)
            self.assertEqual(choose({"A":.95,"B":.03,"C":.02},False)["route"],"A")
            self.assertEqual(choose({"A":.95,"B":.03,"C":.02},True,False)["route"],"A")
            ace.save_settings(chat.store,owner,"manual","A",False)
            self.assertEqual(choose({"B":.99})["route"],"A")
            ace.save_settings(chat.store,owner,"shadow",None,False)
            self.assertEqual(choose({"B":.99})["kind"],"legacy")

    def test_web_consent_auto_chat_and_no_automatic_label(self):
        for consent,configured,search_needed in ((True,True,True),(True,True,False),(False,True,False),(True,False,False)):
            with self.subTest(consent=consent,configured=configured,search_needed=search_needed),tempfile.TemporaryDirectory() as root:
                log=[];calls=[]
                async def search(args):
                    calls.append(args)
                    return {"source":"weather","status":"selected","results":[{"url":"https://open-meteo.com/","title":"上海天气","excerpt":"公开预报"}]}
                ds=Recorder("DeepSeek",["正常回复"],log)
                packet={"context":"","need":"","ace_route":"B"}
                if search_needed:
                    packet["web_lookup"]={"allow":True,"source":"weather","query":"上海"}
                q=Recorder("Qwen",[json.dumps(packet,ensure_ascii=False)],log)
                chat=Chat(root,[ds,q],independent_environment=True,cognitive_tools={web.TOOL:(web.DESCRIPTION,search)} if configured else {})
                owner="a";session=chat.create(owner)
                ace.save_settings(chat.store,owner,"auto",None,False)
                package={"schema":"synora.aco.policy.v1","feature_id":ace.FEATURE_ID,"dimension":ace.DIM,
                    "routes":{k:{"revision":0,"steps":v["steps"]} for k,v in ace.ROUTES.items()},
                    "parameters":{k:[0.0]*ace.DIM+[6.0 if k=="A" else 0.0] for k in ace.ROUTES}}
                model=ace.import_policy(chat.store,owner,package)
                ace.activate(chat.store,owner,model["version"])
                turn=tid()
                out=chat.send(owner,session,turn,"DeepSeek","明天上海会下雨吗？",web_allowed=consent)
                self.assertEqual(out["state"],"done")
                overridden=consent and configured
                self.assertEqual(log,["Qwen","DeepSeek"] if overridden else ["DeepSeek"])
                self.assertEqual(len(calls),int(search_needed))
                d=observe.snapshot(chat,owner,session,turn)["ace_dispatch"]
                self.assertEqual(d["route"],"B" if overridden else "A")
                self.assertEqual(d["reason"],"web_consent_preflight" if overridden else "learned")
                if overridden:
                    with chat.store.transaction() as db:
                        row=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(turn,)).fetchone()
                        ace.teach(db,owner,row["event"],[{"ref":"1","turn":turn,"visible_context":{"complete":True}}],[{"ref":"1","route":"B"}],ace.routes(db,owner))
                        self.assertEqual(db.execute("SELECT count(*) FROM rebuild_ace_labels WHERE owner=? AND turn=?",(owner,turn)).fetchone()[0],0)
                    self.assertEqual(ace.correct(chat.store,owner,turn,"B",0)["route"],"B")
