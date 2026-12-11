"""Synthetic failure paths; no live provider or model calls."""
import asyncio
import json
import tempfile
import unittest
import uuid
from unittest.mock import patch, AsyncMock
from rebuild import web_lookup as web, cognition, observe
from rebuild.chat import Chat
from rebuild.test_observe import Capture

def item(title="Guangzhou forecast"):
    return web._item(title,"https://example.org/weather","Forecast for Guangzhou, check the date.")

class WeatherFallbackStatusTests(unittest.TestCase):
    def test_primary_success_and_no_fallback_on_empty(self):
        for rows in ([item()],[]):
            with patch.object(web.adapters,"weather",return_value=rows),patch.object(web,"_exa_search") as search:
                result=web.search({"query":"广州","source":"weather"},providers={"weather_fallback_exa":True})
                self.assertEqual(result["status"],"selected" if rows else "no_results")
                self.assertEqual(len(result["source_attempts"]),1)
                search.assert_not_called()

    def test_fallback_success_and_failure(self):
        for rows in ([item()],[]):
            with patch.object(web.adapters,"weather",side_effect=TimeoutError()),patch.object(web,"_exa_search",return_value=(rows,len(rows),{})) as search:
                result=web.search({"query":"广州","source":"weather"},providers={"weather_fallback_exa":True})
                self.assertEqual(result["status"],"selected" if rows else "no_results")
                self.assertEqual([x["source"] for x in result["source_attempts"]],["weather","exa"])
                self.assertEqual(result["source_attempts"][0]["reason"],"timeout")
                self.assertFalse(search.call_args.kwargs["allow_retry"])
                if rows:
                    self.assertEqual(result["source"],"exa")
                    self.assertEqual(result["evidence_kind"],"weather_web_search")
                    self.assertIn("不是实时天气API",result["evidence_note"])
                    self.assertLessEqual(len(json.dumps(result,ensure_ascii=False)),web.MAX_EVIDENCE)

    def test_denied_and_unconfigured_do_not_fallback(self):
        for failure,enabled in ((web.PublicSourceError(403),True),(web.PublicSourceError(429),True),(web.PublicSourceError(503,"120"),True),(TimeoutError(),False)):
            with patch.object(web.adapters,"weather",side_effect=failure),patch.object(web,"_exa_search") as search:
                result=web.search({"query":"广州","source":"weather"},providers={"weather_fallback_exa":enabled})
                self.assertEqual(result["status"],"unavailable")
                self.assertEqual(len(result["source_attempts"]),1)
                search.assert_not_called()

    def test_recorded_sources_and_failures_are_separate(self):
        with tempfile.TemporaryDirectory() as root:
            chat=Chat(root,[Capture()],independent_environment=True,automatic_feedback=False)
            sid=chat.create("owner");turn=uuid.uuid4().hex
            chat.send("owner",sid,turn,"DeepSeek","synthetic query")
            with chat.store.transaction(write=False) as db:
                event=db.execute("SELECT event FROM rebuild_turns WHERE id=?",(turn,)).fetchone()[0]
            receipts=[
                {"source":"exa","status":"selected","results":[item()],
                 "source_attempts":[{"source":"weather","status":"unavailable","reason":"timeout","elapsed_ms":8000},
                                     {"source":"exa","status":"selected","elapsed_ms":1000}]},
                {"source":"exa","status":"unavailable","reason":"http_429","results":[]},
                {"source":"exa","status":"selected","results":[item("another result")]},
            ]
            class Runtime:
                store=chat.store
            async def exercise():
                handler=AsyncMock(side_effect=receipts)
                tools={web.TOOL:("public query",handler)}
                evidence=await cognition.public_web_lookup(Runtime(),"owner",event,tools,{"query":"广州","source":"weather"})
                self.assertNotIn("source_attempts",evidence)
                await cognition.public_web_lookup(Runtime(),"owner",event,tools,{"query":"public topic","source":"auto"})
                await cognition.public_web_lookup(Runtime(),"owner",event,tools,{"query":"another topic","source":"auto"})
            asyncio.run(exercise())
            snap=observe.snapshot(chat,"owner",sid,turn)
            finishes=[s for s in snap["stages"] if s["label"]=="查询结束"]
            self.assertEqual(len(finishes),3)
            self.assertIn("Open-Meteo 天气 · 失败：查询超时",finishes[0]["detail"])
            self.assertIn("Exa 网页搜索 · 成功",finishes[0]["detail"])
            self.assertIn("请求过多",finishes[1]["detail"])
            self.assertEqual(len({x["lookup_id"] for x in finishes}),3)
            public=observe.public_projection(snap)
            steps=[x for x in public["steps"] if x["label"] in ("查询天气","搜索公开网络")]
            self.assertEqual(len(steps),3)
            self.assertIn("已使用网页查询",steps[0]["status"])
            self.assertIn("限流",steps[1]["status"])
            self.assertEqual(steps[2]["status"],"已完成")
            self.assertNotIn("example.org",json.dumps(public))
            self.assertNotIn("source_attempts",json.dumps(public))

if __name__=="__main__":
    unittest.main()
