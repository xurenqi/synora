import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from rebuild import fflogs_commands as ff, observe
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder,tid

class FFLogsCommandTests(unittest.TestCase):
    def test_keyword_parsing(self):
        p=ff.parse("#fflogs 白银乡 测试角色")
        self.assertEqual((p["name"],p["server"],p["region"],p["zones"]),("测试角色","白银乡","CN",ff.SAVAGE))
        self.assertEqual(ff.parse("/fflogs 测试角色 白银乡 绝本")["zones"],ff.ULTIMATE)
        p=ff.parse('/fflogs "Test Character" Typhon region=JP')
        self.assertEqual((p["name"],p["server"],p["zones"]),("Test Character","Typhon",(None,)))
        self.assertEqual(ff.parse("#fflogs 白银乡 测试角色 zone=73")["zones"],(73,))
        self.assertEqual(ff.parse("#fflogs")["error"],"usage")
        self.assertEqual(ff.parse("#fflogs 白银乡 https://example.org")["error"],"usage")
        for text in ("请查询 fflogs","logs are useful","fflogsapi","你好吗"):
            self.assertIsNone(ff.parse(text))

    def test_projection_hidden_and_missing(self):
        self.assertEqual(ff.project({"hidden":True,"z0":{"rankings":[{"encounter":{"name":"private"}}]}},(73,)),{"status":"hidden"})
        self.assertEqual(ff.project(None,(73,)),{"status":"not_found"})
        p=ff.project({"hidden":False,"name":"Fixture","z0":{"rankings":[
            {"encounter":{"name":"Boss A"},"bestSpec":"Samurai","rankPercent":95.2,"bestAmount":12345,"totalKills":3},
            {"encounter":{"name":"No kill"},"rankPercent":0,"bestAmount":0,"totalKills":0},
            {"encounter":{"name":"Unknown"},"bestAmount":None,"totalKills":None}
        ]}},(73,68))
        self.assertEqual(p["status"],"selected")
        self.assertEqual(p["missing_zones"],[68])
        self.assertEqual(len(p["rows"]),1)
        self.assertEqual(p["rows"][0]["percent"],95.2)

    def test_api_fixed_endpoint_variables(self):
        with tempfile.TemporaryDirectory() as root:
            calls=[]
            def api(url,deadline,**kw):
                calls.append((url,kw))
                if url==ff.TOKEN_URL:return {"access_token":"synthetic.fixture.token"}
                self.assertEqual(url,ff.QUERY_URL)
                data=json.loads(kw["body"])
                self.assertEqual(data["variables"],{"name":"测试角色","server":"白银乡","region":"cn"})
                self.assertIn("includePrivateLogs:false",data["query"])
                self.assertNotIn("测试角色",data["query"])
                return {"data":{"characterData":{"character":{"hidden":False,"name":"测试角色","z0":{"rankings":[
                    {"encounter":{"name":"Boss <A> & B"},"bestSpec":"Samurai","rankPercent":98.2,"bestAmount":12345.0,"totalKills":4}
                ]}}}}}
            command=ff.parse("#fflogs 白银乡 测试角色 zone=73")
            result=ff.fetch(root,command,api=api,creds=("1","fixture-secret"))
            self.assertEqual(result["status"],"selected")
            self.assertEqual(len(calls),2)
            answer=ff.answer(command,result)
            self.assertIn("0 次模型调用",answer)
            self.assertIn("98.2",answer)
            self.assertIn("Boss &lt;A&gt; &amp; B",answer)
            self.assertNotIn("fixture-secret",answer)
            self.assertNotIn("synthetic.fixture.token",answer)
            self.assertEqual(ff.fetch(root,command,api=api,creds=("1","fixture-secret"))["status"],"cooldown")
            self.assertEqual(len(calls),2)

    def test_configured_without_disclosure(self):
        with tempfile.TemporaryDirectory() as root,patch.dict("os.environ",{"SYNORA_FFLOGS_CLIENT_ID":"","SYNORA_FFLOGS_CLIENT_SECRET":""}):
            self.assertEqual(ff.configured(root),{"configured":False})
            self.assertEqual(ff.configure(root,{"client_id":"1","client_secret":"synthetic-secret"}),{"configured":True})
            self.assertEqual(ff.configured(root),{"configured":True})
            self.assertEqual((Path(root)/ff.CONFIG).stat().st_mode&0o777,0o600)
            with self.assertRaises(ValueError):ff.configure(root,{"client_id":"bad space","client_secret":"secret"})

    def test_command_no_model_no_maintenance_and_idempotent(self):
        with tempfile.TemporaryDirectory() as root:
            log=[]
            ds=Recorder("DeepSeek",["normal answer"],log)
            q=Recorder("Qwen",[],log)
            async def unexpected(args):raise AssertionError("model search should never be used")
            chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=True,cognitive_tools={"public_web_search":("search",unexpected)})
            owner="owner";session=chat.create(owner);turn=tid()
            text="#fflogs 白银乡 测试角色 zone=73"
            data={"status":"selected","name":"测试角色","rows":[{"zone":73,"encounter":"Fixture boss","job":"Samurai","percent":95.0,"rdps":12345,"kills":3}],"total_rows":1,"missing_zones":[]}
            with patch.object(ff,"fetch",return_value=data) as api,patch.object(chat,"_schedule_maintenance",side_effect=AssertionError("maintenance called")):
                first=chat.send(owner,session,turn,"DeepSeek",text,web_allowed=True)
                again=chat.send(owner,session,turn,"DeepSeek",text,web_allowed=True)
                self.assertEqual(first,again)
                api.assert_called_once()
                denied=chat.send(owner,session,tid(),"DeepSeek",text,web_allowed=False)
                self.assertIn("打开联网",denied["answer"])
                self.assertEqual(api.call_count,1)
            self.assertEqual(log,[])
            snap=observe.snapshot(chat,owner,session,turn)
            self.assertEqual(snap["provider"],"FF Logs")
            self.assertEqual(snap["call_count"],0)
            self.assertEqual(snap["usage"]["total_tokens"],0)
            self.assertEqual(chat.history(owner,session)[0]["display_provider"],"FF Logs")
            self.assertIn({"label":"查询 FF Logs","status":"已完成"},observe.public_projection(snap)["steps"])
