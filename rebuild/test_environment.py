import io
import json
import tempfile
import unittest
import uuid
from unittest.mock import patch

from rebuild import environment, recall
from rebuild.chat import Chat, make_app
from rebuild.test_feedback import Capture


class EnvironmentTests(unittest.TestCase):
    def test_continuity_and_correlated_weather(self):
        # Noon in the simulated timezone, well after a weather transition.
        noon=12*3600-environment.OFFSET+20*86400
        with patch("rebuild.environment._weather",return_value="晴朗"):
            clear=environment.sample("owner",noon)["blocks"][0]["properties"]
            night=environment.sample("owner",noon+12*3600)["blocks"][0]["properties"]
        with patch("rebuild.environment._weather",return_value="下雨"):
            rain=environment.sample("owner",noon)["blocks"][0]["properties"]
        self.assertLess(night["光照(0–100)"],clear["光照(0–100)"])
        # Noon is a transition boundary, but both periods are patched identically.
        self.assertLess(rain["光照(0–100)"],clear["光照(0–100)"])
        self.assertLess(rain["温度(℃)"],clear["温度(℃)"])
        self.assertIn("雨声",rain["声音"])
        for hour in range(24*8):
            t=20*86400+hour*3600
            a=environment.sample("owner",t)
            self.assertEqual(a,environment.sample("owner",t))
            v=a["blocks"][0]["properties"]
            self.assertTrue(16<=v["温度(℃)"]<=26)
            self.assertTrue(0<=v["光照(0–100)"]<=100)
            self.assertLessEqual(abs(v["温度(℃)"]-environment.sample("owner",t-1)["blocks"][0]["properties"]["温度(℃)"]),.11)
        self.assertNotIn("室内",recall.cues(environment.sample("owner",noon)["blocks"]))

    def test_sound_events_have_bounded_duration(self):
        start=20*86400
        with patch("rebuild.environment._weather",return_value="下雨"), patch("rebuild.environment._draw",return_value=.1):
            values=[environment.sample("owner",start+t)["blocks"][0]["properties"]["声音"] for t in range(600)]
        active=[i for i,v in enumerate(values) if v=="雨声夹杂短暂风声"]
        self.assertEqual(len(active),72)
        self.assertEqual(active,list(range(active[0],active[-1]+1)))

    def test_production_mode_readonly_and_observed_snapshot(self):
        with tempfile.TemporaryDirectory() as root:
            a=Capture("a","answer")
            b=Capture("Qwen","summary")
            chat=Chat(root,[a,b],independent_environment=True)
            owner="owner"
            app=make_app(chat,lambda env:env.get("owner"),"https://example.test")
            def call(path,data=None,identity=owner):
                raw=json.dumps(data).encode() if data is not None else b""
                status=[]
                body=app({"PATH_INFO":path,"REQUEST_METHOD":"POST" if data is not None else "GET",
                          "owner":identity,"HTTP_ORIGIN":"https://example.test","CONTENT_TYPE":"application/json",
                          "CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw)},
                          lambda s,h:status.append(s))
                return status[0],json.loads(b"".join(body))
            self.assertTrue(call("/api/state/live",identity=None)[0].startswith("401"))
            old=[{"name":"旧配置","source":"simulated","properties":{"温度":99},"body":""}]
            chat.states.write(owner,old,0)
            self.assertTrue(call("/api/state",{"revision":1,"blocks":[]})[0].startswith("403"))
            t=20*86400
            with patch("rebuild.chat.time.time",return_value=t):
                status,live=call("/api/state/live")
                self.assertTrue(status.startswith("200"))
                self.assertEqual(live,environment.sample(owner,t))
                sid=chat.create(owner)
                rid=uuid.uuid4().hex
                chat.send(owner,sid,rid,"a","hello")
            self.assertFalse(any("我此刻的模拟环境" in m["content"] or "独立模拟环境" in m["content"] for m in a.requests[-1]))
            self.assertFalse(any("光照(0–100)" in m["content"] or "温度(℃)" in m["content"] for m in a.requests[-1]))
            self.assertEqual(a.requests[-1][0]["role"],"system")
            self.assertIn("我正在和一位网友聊天",a.requests[-1][0]["content"])
            self.assertIn("交流本身就是目的",a.requests[-1][0]["content"])
            self.assertEqual(a.requests[-1][-1]["content"],"hello")
            self.assertFalse(any("旧配置" in m["content"] for m in a.requests[-1]))
            with patch("rebuild.chat.time.time",return_value=t+12*3600):
                self.assertNotEqual(chat.live_state(owner)["blocks"],live["blocks"])
                chat.reflect(owner,sid,rid,"Qwen")
            self.assertIn("第一人称认知记录",b.requests[-1][0]["content"])
            observed=json.loads(b.requests[-1][-1]["content"])["configured_state_at_observation"]
            self.assertEqual(observed,live["blocks"])
            self.assertEqual(chat.states.read(owner)["blocks"],old)
            self.assertEqual(len(a.requests)+len(b.requests),2)
            reopened=Chat(root,[a,b],independent_environment=True)
            with patch("rebuild.chat.time.time",return_value=t):
                self.assertEqual(reopened.live_state(owner),live)
