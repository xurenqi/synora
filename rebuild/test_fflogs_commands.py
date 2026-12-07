import json
import tempfile
import unittest
from pathlib import Path
from unittest.mock import patch
from rebuild import fflogs_commands as ff, observe, ace
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder,tid

class FFLogsCommandTests(unittest.TestCase):
    def test_keyword_parsing(self):
        p=ff.parse("#fflogs 白银乡 测试角色")
        self.assertEqual((p["name"],p["server"],p["region"],p["zones"]),("测试角色","白银乡","CN",()))
        self.assertEqual(ff.parse("/fflogs 测试角色 白银乡 绝本")["mode"],"绝本")
        p=ff.parse('/fflogs "Test Character" Typhon region=JP')
        self.assertEqual((p["name"],p["server"],p["zones"]),("Test Character","Typhon",()))
        self.assertEqual(ff.parse("#fflogs 白银乡 测试角色 zone=73")["zones"],(73,))
        self.assertEqual(ff.parse("#fflogs")["error"],"usage")
        self.assertEqual(ff.parse("#fflogs 白银乡 https://example.org")["error"],"usage")
        for text in ("请查询 fflogs","logs are useful","fflogsapi","你好吗"):
            self.assertIsNone(ff.parse(text))

    def test_cn_server_order_and_typo(self):
        expected=ff.parse("#fflogs 梦羽宝境 测试角色")
        self.assertEqual(expected["server"],"梦羽宝境")
        self.assertEqual(expected["name"],"测试角色")
        for command in ("#fflogs 测试角色 梦羽宝境","#fflogs 测试角色 梦雨宝境","#fflogs 梦雨宝境 测试角色","#fflgos 测试角色 梦雨宝境","/fflogs 梦羽宝境 测试角色","/fflogs 测试角色 梦雨宝境"):
            self.assertEqual(ff.parse(command),expected)
        self.assertEqual(ff.parse("#fflogs 于橘 梦雨宝境 绝本")["name"],"于橘")
        self.assertEqual(ff.parse("#fflogs 于橘 梦雨宝境 绝本")["mode"],"绝本")
        self.assertTrue(ff.parse("#fflogs 白银乡 梦雨宝境")["world_ambiguous"])
        self.assertEqual(ff.parse("#fflogs 白银乡 梦羽宝境")["error"],"usage")
        self.assertTrue(ff.parse("#fflogs 未知新服 测试角色")["world_ambiguous"])
        self.assertEqual(ff.parse('/fflogs "Test Character" Typhon region=JP')["server"],"Typhon")

    def test_short_world_and_ambiguous_fields(self):
        expected=ff.parse("#fflogs 梦羽宝境 于橘")
        for cmd in ("#ff 梦 于橘","#ff 于橘 梦","#fflogs 梦雨宝宝 于橘","#ff 于橘 梦雨宝宝","#FF 梦羽 于橘","#fflgos 梦雨宝宝 于橘"):
            self.assertEqual(ff.parse(cmd),expected,cmd)
        for cmd in ("#ff 梦 白银","#ff 梦羽宝境 梦雨宝宝","#ff 白 于橘","#ff 不存在 于橘"):
            parsed=ff.parse(cmd)
            self.assertTrue(parsed["world_ambiguous"],cmd)
            self.assertIn("请填写完整",ff.answer(parsed,{"status":"usage"}))
        self.assertIsNone(ff.parse("ff 梦 于橘"))
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[Recorder("DeepSeek",[],[])],independent_environment=True)
            sid=chat.create("owner")
            with patch.object(ff,"fetch",side_effect=AssertionError("ambiguous request must not query API")):
                result=chat.send("owner",sid,tid(),"DeepSeek","#ff 梦 白银")
            self.assertIn("请填写完整",result["answer"])

    def test_fuzzy_command_prefix_uses_same_matcher(self):
        expected=ff.parse("#fflogs 白银乡 测试角色")
        for cmd in ("#fflog","#fflgos","＃FFLOG","#fllogs"):
            self.assertEqual(ff.parse(cmd+" 白银乡 测试角色"),expected)
        self.assertEqual(ff.parse("/fflog 测试角色 白银乡"),expected)
        for text in ("fflog 白银乡 测试角色","#weather 白银乡 测试角色","我想了解fflgos","#abc 白银乡 测试角色"):
            self.assertIsNone(ff.parse(text))
        self.assertEqual(ff.parse("#fflog 白银乡 https://example.org")["error"],"usage")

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
                turn2=tid()
                ace.save_settings(chat.store,owner,"manual","C",False)
                direct=chat.send(owner,session,turn2,"DeepSeek",text,web_allowed=False)
                self.assertIn("0 次模型调用",direct["answer"])
                self.assertEqual(api.call_count,2)
                decision=observe.snapshot(chat,owner,session,turn2)["ace_dispatch"]
                self.assertEqual((decision["route"],decision["kind"],decision["reason"]),("D","direct_tool","explicit_command"))
                view=ace.view(chat.store,owner)
                self.assertEqual(view["system_route"]["route"],"D")
                self.assertEqual(view["command_runs"][0]["count"],2)
                self.assertEqual(view["predictions"],[])
                self.assertEqual(len(view["command_recent"]),2)
                ace.save_route(chat.store,owner,"D","existing route",["dialogue"],0)
                turn3=tid()
                chat.send(owner,session,turn3,"DeepSeek",text,web_allowed=False)
                self.assertEqual(observe.snapshot(chat,owner,session,turn3)["ace_dispatch"]["route"],"D_tool")
                self.assertEqual(ace.view(chat.store,owner)["routes"]["D"]["name"],"existing route")
            self.assertEqual(log,[])
            snap=observe.snapshot(chat,owner,session,turn)
            self.assertEqual(snap["ace_dispatch"]["route"],"D")
            self.assertEqual(snap["provider"],"FF Logs")
            self.assertEqual(snap["call_count"],0)
            self.assertEqual(snap["usage"]["total_tokens"],0)
            self.assertEqual(chat.history(owner,session)[0]["display_provider"],"FF Logs")
            self.assertIn({"label":"查询 FF Logs","status":"已完成"},observe.public_projection(snap)["steps"])


    def test_chinese_display_labels(self):
        current = ("Vamp Fatale", "Red Hot and Deep Blue", "The Tyrant", "Lindwurm", "Lindwurm II",
                   "Dancing Green", "Sugar Riot", "Brute Abombinator", "Howling Blade", "Black Cat",
                   "Honey B. Lovely", "Brute Bomber", "Wicked Thunder", "Trinity Seeker", "The Queen's Guard",
                   "Trinity Avowed", "The Queen", "Dancing Mad", "Futures Rewritten", "The Unending Coil of Bahamut",
                   "The Weapon's Refrain", "The Epic of Alexander", "Dragonsong's Reprise", "The Omega Protocol",
                   "Doomtrain", "Enuo", "Zelenia", "Necron", "Guardian Arkveld", "Valigarmanda", "Zoraal Ja", "Queen Eternal")
        self.assertEqual(len(current),32)
        for name in current:
            self.assertRegex(ff._display_encounter(name),r"[\u4e00-\u9fff]")
        self.assertEqual([ff._display_encounter(n) for n in current[:5]],["致命美人","极限兄弟","霸王","林德布鲁姆","林德布鲁姆 II"])
        self.assertEqual(ff._display_encounter("Unknown future encounter"),"Unknown future encounter")
        self.assertEqual(ff._display_job("White Mage"),"白魔法师")
        self.assertEqual(ff._display_job("Scholar"),"学者")
        self.assertEqual(ff._display_job("Unknown job"),"Unknown job")
        row={"zone":73,"encounter":"Vamp Fatale","job":"WhiteMage","percent":95.2,"rdps":12345,"kills":2}
        svg=ff._svg([row],"test")
        self.assertIn("致命美人",svg)
        self.assertIn("白魔法师",svg)
        self.assertIn("12,345",svg)
        self.assertNotIn("Vamp Fatale",svg)
        self.assertEqual(row["encounter"],"Vamp Fatale")

    def test_current_catalog_without_date_cutoff(self):
        zones=[
            {"id":68,"frozen":False,"name":"Old Savage","difficulties":[{"name":"Savage","id":101}],"encounters":[{"id":1,"name":"Old"}]},
            {"id":73,"frozen":False,"name":"Current Savage","difficulties":[{"name":"Savage","id":101}],"encounters":[{"id":2,"name":"First"},{"id":3,"name":"Second"}]},
            {"id":74,"frozen":False,"name":"Dungeons (Criterion)","difficulties":[{"name":"Savage","id":101}],"encounters":[{"id":90,"name":"Side"}]},
            {"id":65,"frozen":False,"name":"Futures Rewritten","difficulties":[{"name":"Ultimate","id":100}],"encounters":[{"id":4,"name":"Futures Rewritten"}]},
            {"id":72,"frozen":False,"name":"Trials III (Extreme)","difficulties":[{"name":"Trial","id":100}],"encounters":[{"id":6,"name":"New EX"},{"id":5,"name":"Other EX"}]},
            {"id":99,"name":"Unverified Savage","difficulties":[{"name":"Savage","id":101}],"encounters":[{"id":99,"name":"Unknown"}]},
        ]
        entries=ff._catalog(zones,"高难")
        self.assertEqual([e["id"] for e in entries],[2,3,4,6])
        new_zone={"id":80,"frozen":False,"name":"Future Savage","difficulties":[{"name":"Savage","id":101}],"encounters":[{"id":200,"name":"Future"}]}
        self.assertEqual([e["id"] for e in ff._catalog(zones+[new_zone],"零式")],[200])
        entry=entries[2]
        def rank(code,fight,timestamp,p,d):
            return {"report":{"code":code,"fightID":fight,"startTime":timestamp},"rankPercent":p,"rDPS":d,"spec":"Scholar"}
        old=rank("a"*16,1,1500000000000,99,123456)
        rows=[old,rank("b"*16,1,1796500000000,86,15294),old,rank("c"*16,2,None,80,16000)]
        val=ff._fight_rows({"ranks":rows,"totalKills":8},entry)
        self.assertEqual((val["percent"],val["rdps"],val["kills"],val["job"]),(99,123456,3,"Scholar"))
        self.assertTrue(val["partial"])
        self.assertEqual(ff._fight_rows({"ranks":[]},entry)["state"],"empty")
        self.assertEqual(ff._fight_rows(None,entry)["state"],"unknown")
        c=ff.parse("#fflogs 白银乡 测试角色")
        result={"status":"selected","profile":True,"name":"测试角色","rows":[val],"total_rows":1,"missing_zones":[]}
        answer=ff.answer(c,result)
        self.assertIn("绝伊甸",answer)
        self.assertIn("123,456",answer)
        self.assertIn("99.0",answer)
        self.assertIn("≥3",answer)
        self.assertNotIn("近两年",answer)
        import xml.etree.ElementTree as ET
        ET.fromstring(answer[answer.index("<svg"):])

    def test_no_clears_does_not_show_empty_or_fall_back(self):
        zones=[
            {"id":68,"frozen":False,"name":"Old Savage","difficulties":[{"name":"Savage","id":101}],"encounters":[{"id":1,"name":"Old"}]},
            {"id":73,"frozen":False,"name":"Current Savage","difficulties":[{"name":"Savage","id":101}],"encounters":[{"id":2,"name":"First"}]},
        ]
        def request(doc,variables=None):
            if "RaidCatalog" in doc:return {"data":{"worldData":{"zones":zones}}}
            self.assertIn("encounterID:2,",doc)
            self.assertNotIn("encounterID:1,",doc)
            return {"data":{"characterData":{"character":{"name":"测试角色","hidden":False,"e0":{"ranks":[]}}}}}
        c=ff.parse("#fflogs 白银乡 测试角色 零式")
        r=ff._profile_fetch(request,c,1796500000)
        self.assertEqual(r["status"],"selected")
        self.assertEqual(r["rows"],[])
        self.assertEqual(r["missing_sections"],[])
        ans=ff.answer(c,r)
        self.assertIn("未取得符合",ans)
        self.assertNotIn("<svg",ans)

    def test_mixed_profile_uses_independent_category_batches(self):
        zones=[
            {"id":73,"frozen":False,"name":"Current Savage","difficulties":[{"name":"Savage","id":101}],"encounters":[{"id":1,"name":"First"}]},
            {"id":65,"frozen":False,"name":"Futures Rewritten","difficulties":[],"encounters":[{"id":2,"name":"Futures Rewritten"}]},
            {"id":72,"frozen":False,"name":"Trials (Extreme)","difficulties":[],"encounters":[{"id":3,"name":"Latest EX"}]},
        ]
        queried=[]
        def request(doc,variables=None):
            if "RaidCatalog" in doc:return {"data":{"worldData":{"zones":zones}}}
            if "zoneRankings" in doc:return {"errors":[{"message":"optional summary unavailable"}]}
            ids=[i for i in (1,2,3) if ("encounterID:"+str(i)+",") in doc]
            self.assertEqual(len(ids),1)
            queried.extend(ids)
            character={"name":"测试角色","hidden":False}
            if ids==[1]:
                character["e0"]={"ranks":[{"report":{"code":"a"*16,"fightID":1},"rankPercent":90,"rDPS":11000,"spec":"Scholar"}]}
            elif ids==[2]:
                character["e0"]={"ranks":[{"report":{"code":"b"*16,"fightID":1},"rankPercent":86,"rDPS":12000,"spec":"Scholar","startTime":1796499000000}]}
            return {"data":{"characterData":{"character":character}}}
        r=ff._profile_fetch(request,ff.parse("#fflogs 白银乡 测试角色"),1796500000)
        self.assertEqual(queried,[1,3,2])
        self.assertEqual([v["kind"] for v in r["rows"]],["零式","绝本"])
        self.assertTrue(r["incomplete"])
        self.assertEqual(r["missing_zones"],[3])
        self.assertTrue(all(v.get("star_points") is None for v in r["rows"]))

    def test_full_profile_single_board_and_group_order(self):
        row={"zone":73,"id":101,"encounter":"Vamp Fatale","job":"Scholar","percent":80,"rdps":12345,"kills":1,"state":"ranked"}
        rows=[{**row,"kind":"零式"} for _ in range(5)]
        rows += [{**row,"kind":"绝本","id":1079,"encounter":"Futures Rewritten"} for _ in range(7)]
        rows += [{**row,"kind":"极神","id":1084,"encounter":"Enuo"}]
        command=ff.parse("#fflogs 白银乡 测试角色")
        result={"status":"selected","profile":True,"rows":rows,"missing_zones":[]}
        # Exercise worst-case allowed embedded image size.
        uri="data:image/png;base64,"+"A"*1600
        with patch.object(ff,"_cached_icon",return_value=uri):
            answer=ff._profile_answer(command,result)
            self.assertEqual(answer.count("<svg "),1)
            self.assertEqual(answer.count("<image "),26)
            svg=answer[answer.index("<svg "):]
            self.assertLessEqual(len(svg),60000)
            self.assertLess(svg.index("绝境战"),svg.index(">零式<"))
            self.assertLess(svg.index(">零式<"),svg.index(">极神<"))

    def test_embedded_icon_limits_and_fallback(self):
        import tempfile
        import base64
        from pathlib import Path
        from unittest.mock import patch
        from xml.etree import ElementTree as ET
        # A real 1x1 PNG fixture, small enough for the same preview limits.
        png=base64.b64decode("iVBORw0KGgoAAAANSUhEUgAAAAEAAAABCAQAAAC1HAwCAAAAC0lEQVR42mP8/x8AAwMCAO+aBf0AAAAASUVORK5CYII=")
        row={"kind":"零式","zone":73,"id":101,"encounter":"Vamp Fatale","job":"Scholar","percent":80,"rdps":12345,"kills":1,"state":"ranked"}
        with tempfile.TemporaryDirectory() as tmp, patch.object(ff,"ICON_CACHE",Path(tmp)):
            p=Path(tmp)
            (p/"boss-101.png").write_bytes(png)
            (p/"job-Scholar.png").write_bytes(png)
            self.assertEqual(ff._cached_icon("boss",101),"data:image/png;base64,"+base64.b64encode(png).decode())
            self.assertEqual(ff._cached_icon("boss","../101"),"")
            self.assertEqual(ff._cached_icon("job","../Scholar"),"")
            svg=ff._profile_svg(ff.parse("#fflogs 白银乡 测试角色"),{"rows":[row]})
            self.assertEqual(len(ET.fromstring(svg).findall("{http://www.w3.org/2000/svg}image")),2)
            (p/"boss-101.png").write_bytes(png+b"x"*1200)
            self.assertEqual(ff._cached_icon("boss",101),"")
            (p/"boss-101.png").write_bytes(png[:16]+bytes((0,0,0,49))+png[20:])
            self.assertEqual(ff._cached_icon("boss",101),"")
            (p/"job-Scholar.png").unlink()
            self.assertNotIn("<image",ff._profile_svg(ff.parse("#fflogs 白银乡 测试角色"),{"rows":[row]}))

    def test_dark_board_all_stars_and_low_ultimate_filter(self):
        zones=[{"id":59,"frozen":True,"name":"Ultimates (Legacy)","difficulties":[],
                "encounters":[{"id":1,"name":"The Weapon's Refrain"},{"id":2,"name":"The Epic of Alexander"}]}]
        def run(p1,p2,t1=1796499000000,t2=1796499000000):
            def rank(code,p,t):
                return {"report":{"code":code,"fightID":1},"rankPercent":p,"rDPS":12000,"spec":"Scholar","duration":513457,"startTime":t}
            def request(doc,variables=None):
                if "RaidCatalog" in doc:return {"data":{"worldData":{"zones":zones}}}
                c={"name":"测试角色","hidden":False,"e0":{"ranks":[rank("a"*16,p1,t1)]},"e1":{"ranks":[rank("b"*16,p2,t2)] if p2 is not None else []},
                   "s":{"rankings":[{"encounter":{"id":1},"bestSpec":"Scholar","allStars":{"points":83.69,"rank":2596,"rankPercent":57.94}},
                                      {"encounter":{"id":2},"bestSpec":"Scholar","allStars":{"points":95.12,"rank":1234,"rankPercent":80}}]}}
                return {"data":{"characterData":{"character":c}}}
            return ff._profile_fetch(request,ff.parse("#fflogs 白银乡 测试角色 绝本"),1796500000)
        self.assertEqual([r["id"] for r in run(1,80)["rows"]],[1,2])
        self.assertEqual([r["id"] for r in run(1,80,t1=1500000000000)["rows"]],[2])
        cutoff=ff._ultimate_cutoff(1796500000)
        self.assertEqual([r["id"] for r in run(1,80,t1=cutoff-1000)["rows"]],[2])
        self.assertEqual([r["id"] for r in run(1,80,t1=cutoff)["rows"]],[1,2])
        from datetime import datetime,timezone
        self.assertEqual(datetime.fromtimestamp(cutoff/1000,timezone.utc).year,2024)
        self.assertEqual([r["id"] for r in run(1,80,t2=1500000000000)["rows"]],[1,2])
        self.assertEqual([r["id"] for r in run(1,10)["rows"]],[1,2])
        self.assertEqual([r["id"] for r in run(1,10,t1=1500000000000,t2=1500000000000)["rows"]],[])
        self.assertEqual([r["id"] for r in run(1,80,t1=None)["rows"]],[1,2])
        r=run(1,None,t1=1500000000000)
        self.assertEqual([x["id"] for x in r["rows"]],[1])
        row=r["rows"][0]
        self.assertEqual((row["star_points"],row["star_rank"],row["fastest"]),(83.69,2596,513457))
        svg=ff._profile_svg(ff.parse("#fflogs 白银乡 测试角色"),r)
        for v in ("#090b10","83.69","2,596","8:33","全明星积分"):self.assertIn(v,svg)

    def test_profile_combines_versioned_ultimates(self):
        zones=[
            {"id":65,"frozen":False,"name":"Futures Rewritten","difficulties":[],"encounters":[{"id":1079,"name":"Futures Rewritten"}]},
            {"id":59,"frozen":False,"name":"Ultimates (Legacy)","difficulties":[],"encounters":[{"id":1075,"name":"The Epic of Alexander"}]},
            {"id":43,"frozen":True,"name":"Ultimates (Legacy)","difficulties":[],"encounters":[{"id":1062,"name":"The Epic of Alexander"}]},
        ]
        def rank(code,p,d):
            return {"report":{"code":code,"fightID":1},"rankPercent":p,"rDPS":d,"spec":"Scholar","startTime":1796499000000}
        def request(doc,variables=None):
            if "RaidCatalog" in doc:return {"data":{"worldData":{"zones":zones}}}
            return {"data":{"characterData":{"character":{"name":"测试角色","hidden":False,
                     "e0":{"ranks":[]},"e1":{"ranks":[rank("a"*16,86,12000)]},"e2":{"ranks":[rank("a"*16,86,12000),rank("b"*16,90,11000)]}}}}}
        r=ff._profile_fetch(request,ff.parse("#fflogs 白银乡 测试角色 绝本"),1796500000)
        self.assertEqual(r["status"],"selected")
        self.assertEqual(len(r["rows"]),1)
        v=r["rows"][0]
        self.assertEqual((v["percent"],v["rdps"],v["kills"]),(90,11000,2))
