import asyncio,io,json,os,tempfile,time,unittest,uuid
from datetime import datetime,timedelta
from zoneinfo import ZoneInfo
from unittest.mock import patch
from rebuild import environment as e,auto_feedback,recall
from rebuild.chat import Chat,make_app
from rebuild.test_feedback import Capture

class RealEnvironmentTests(unittest.TestCase):
 def setUp(self):
  with e._lock:e._cache.clear()
  self.now=1797062400.
  self.cn={"HTTP_X_SYNORA_ENV_AUTO":"1","HTTP_X_SYNORA_COUNTRY":"CN","HTTP_X_SYNORA_CITY":"Guangzhou","HTTP_CF_CONNECTING_IP":"192.0.2.123","HTTP_CF_IPLATITUDE":"23.123456"}
  self.auto={"mode":"auto","city":"","country":""}
 def response(self,kind,params):
  if kind=="geo":
   return {"results":[{"name":"Guangzhou","country_code":"CN","feature_code":"PPLA","latitude":23.123456,"longitude":113.123456}]}
  return {"current":{"time":self.now,"temperature_2m":13.4,"relative_humidity_2m":81,"weather_code":61,"is_day":1,"wind_speed_10m":5.1}}
 def test_disabled_overseas_untrusted_and_cache(self):
  with patch.object(e,"fetch",side_effect=self.response) as f:
   for pref,headers,trust in [({"mode":"off"},self.cn,True),(self.auto,{**self.cn,"HTTP_X_SYNORA_COUNTRY":"JP"},True),(self.auto,{**self.cn,"HTTP_X_SYNORA_ENV_AUTO":"0"},True),(self.auto,{"HTTP_CF_IPCOUNTRY":"CN","HTTP_CF_IPCITY":"Guangzhou"},True),(self.auto,self.cn,False),(self.auto,{},True)]:
    self.assertFalse(e.available(e.sample("a",self.now,pref=pref,headers=headers,trust=trust)))
   f.assert_not_called()
   a=e.sample("a",self.now,pref=self.auto,headers=self.cn,trust=True)
   b=e.sample("b",self.now+10,pref=self.auto,headers=self.cn,trust=True)
   self.assertTrue(e.available(a));self.assertEqual(a["blocks"],b["blocks"]);self.assertEqual(f.call_count,2)
   self.assertEqual(f.call_args_list[1].args[1]["latitude"],23.1)
   for forbidden in ("Guangzhou","192.0.2.123","23.123456","113.123456","光照","声音"):
    self.assertNotIn(forbidden,json.dumps(a,ensure_ascii=False))
   self.assertEqual(recall.cues(a["blocks"]),set())
 def test_manual_precedence_and_failure(self):
  with patch.object(e,"fetch",side_effect=TimeoutError) as f:
   p=e.sample("a",self.now,pref={"mode":"manual","city":"Tokyo","country":"JP"},headers=self.cn,trust=True)
   self.assertFalse(e.available(p));self.assertEqual(f.call_args.args[1]["name"],"Tokyo")
   e.sample("a",self.now+1,pref={"mode":"manual","city":"Tokyo","country":"JP"},headers=self.cn,trust=True)
   self.assertEqual(f.call_count,1)
 def test_dominant_city_and_same_named_settlement(self):
  city={"name":"Guangzhou","country_code":"CN","feature_code":"PPLA","population":14000000,"latitude":23.13,"longitude":113.26}
  village={"name":"Guangzhou","country_code":"CN","feature_code":"PPL","latitude":33.1,"longitude":113.1}
  with patch.object(e,"fetch",return_value={"results":[city,village]}):
   self.assertEqual(e.geocode("Guangzhou","CN"),(23.1,113.3))
  with patch.object(e,"fetch",return_value={"results":[city,{**village,"population":2000000}]}):
   self.assertIsNone(e.geocode("Guangzhou","CN"))
 def test_ambiguous_and_stale_rejected(self):
  with patch.object(e,"fetch",return_value={"results":[{"name":"Guangzhou","country_code":"CN","feature_code":"PPLA","latitude":23.1,"longitude":113.1},{"name":"Guangzhou","country_code":"CN","feature_code":"PPL","latitude":33.1,"longitude":113.1}]}):
   self.assertIsNone(e.geocode("Guangzhou","CN"))
  d=self.response("weather",{});d["current"]["time"]=self.now-10000
  with patch.object(e,"fetch",return_value=d):
   with self.assertRaises(ValueError):e.read_weather((23.1,113.1),self.now)
 def test_owner_settings_and_no_persistent_environment_snapshot(self):
  with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_TRUST_CF_CITY":"1"}),patch.object(e,"fetch",side_effect=self.response),patch("rebuild.chat.time.time",return_value=self.now):
   ds=Capture("DeepSeek","answer");q=Capture("Qwen",'{"note":"无新增","chat_context":""}')
   chat=Chat(root,[ds,q],independent_environment=True,automatic_feedback=False)
   app=make_app(chat,lambda _:None,"https://example.test",verified_principal=lambda env:(env["owner"],False) if env.get("owner") else None)
   def call(path,data=None,who="friend"):
    raw=json.dumps(data).encode() if data is not None else b""
    status=[]
    env={**self.cn,"PATH_INFO":path,"REQUEST_METHOD":"POST" if data is not None else "GET","owner":who,
       "HTTP_ORIGIN":"https://example.test","CONTENT_TYPE":"application/json","CONTENT_LENGTH":str(len(raw)),"wsgi.input":io.BytesIO(raw)}
    result=json.loads(b"".join(app(env,lambda s,h:status.append(s))))
    return status[0],result
   self.assertTrue(call("/api/environment",who=None)[0].startswith("401"))
   self.assertEqual(call("/api/environment")[1]["mode"],"auto")
   self.assertTrue(call("/api/environment",{"mode":"manual","city":"23.1234","country":"CN"})[0].startswith("400"))
   self.assertEqual(call("/api/environment",who="other")[1]["mode"],"auto")
   with chat.store.transaction(write=False) as db:
    self.assertEqual(db.execute("SELECT COUNT(*) FROM rebuild_environment_preferences").fetchone()[0],0)
   self.assertTrue(e.available(call("/api/state/live")[1]))
   sid=chat.create("friend");tid=uuid.uuid4().hex
   result=call("/api/send",{"session":sid,"id":tid,"provider":"DeepSeek","text":"晚安"})
   self.assertEqual(result[1]["state"],"done")
   with chat.store.transaction(write=False) as db:
    row=db.execute("SELECT t.event,e.payload FROM rebuild_turns t JOIN events e ON e.seq=t.event WHERE t.id=?",(tid,)).fetchone()
    event=row["event"];payload=json.loads(row["payload"])
    self.assertEqual(payload["environment_engine"],e.VERSION);self.assertTrue(payload["environment_update"])
    self.assertNotIn("state_snapshot",payload)
    self.assertNotIn("Guangzhou",row["payload"]);self.assertNotIn("13.4",row["payload"])
   self.assertTrue(e.available(chat.environment_context.at("friend",event)))
   self.assertIsNone(chat.environment_context.at("other",event))
   chat.reflect("friend",sid,tid,"Qwen")
   raw=json.loads(q.requests[-1][-1]["content"])
   self.assertIn("configured_state_at_observation",raw)
   self.assertIn("13.4",json.dumps(raw["configured_state_at_observation"]))
   self.assertIn(e.GUIDE,q.requests[-1][0]["content"])
   self.assertNotIn("Guangzhou",json.dumps(q.requests[-1],ensure_ascii=False))
   self.assertTrue(call("/api/environment",{"mode":"off","city":"","country":""})[0].startswith("200"))
   self.assertIsNone(chat.environment_context.at("friend",event))
   self.assertFalse(e.available(call("/api/state/live")[1]))
   self.assertTrue(call("/api/state",{"blocks":[],"revision":0})[0].startswith("403"))
 def test_chat_ui_and_existing_account_privacy(self):
  with tempfile.TemporaryDirectory() as root,patch.dict(os.environ,{"SYNORA_TRUST_CF_CITY":"1"}):
   chat=Chat(root,[],independent_environment=True,automatic_feedback=False)
   app=make_app(chat,lambda _:None,"https://example.test",verified_principal=lambda env:(env["owner"],env.get("admin",False)) if env.get("owner") else None)
   def get(path,owner=None,admin=False):
    status=[]
    data=b"".join(app({"PATH_INFO":path,"REQUEST_METHOD":"GET","owner":owner,"admin":admin},lambda s,h:status.append(s))).decode()
    return status[0],data
   self.assertTrue(get("/account")[0].startswith("401"))
   for admin in (False,True):
    status,html=get("/","friend",admin)
    self.assertTrue(status.startswith("200"))
    self.assertNotIn('id="environment-open"',html)
    self.assertNotIn('id="environment-dialog"',html)
    self.assertIn('data-environment-auto="true"',html)
    self.assertNotIn('id="environment-privacy-notice"',html)
    self.assertIn('id="web-privacy-row"',html)
    self.assertIn('id="privacy-notice-link" href="/account"',html)
    self.assertEqual(html.count('id="web-allowed"'),1)
    self.assertIn('> 允许联网</label>',html)
    self.assertNotIn('必要搜索词将发送至外部服务',html)
    account=get("/account","friend",admin)[1]
    self.assertIn('id="environment-privacy"',account)
    self.assertIn('必要搜索词将发送至外部服务',account)
    self.assertIn('默认自动，可在此关闭',account)
    self.assertIn('Open-Meteo',account)
   chat.environment_preferences("friend",self.auto)
   self.assertIn('data-environment-auto="true"',get("/","friend")[1])
   self.assertIn('data-environment-auto="true"',get("/","other")[1])
   chat.environment_preferences("friend",{"mode":"off","city":"","country":""})
   self.assertNotIn('data-environment-auto="true"',get("/","friend")[1])
   self.assertIn('id="privacy-notice-link"',get("/","friend")[1])
   self.assertIn('data-environment-auto="true"',get("/","other")[1])
   with patch.dict(os.environ,{"SYNORA_TRUST_CF_CITY":"0"}):
    self.assertNotIn('data-environment-auto="true"',get("/","other")[1])
    self.assertIn('id="privacy-notice-link"',get("/","other")[1])
 def test_local_forecast_and_explicit_city_precedence(self):
  today=datetime.fromtimestamp(self.now,ZoneInfo("Asia/Shanghai")).date()
  def response(kind,params):
   if kind=="geo":return self.response(kind,params)
   self.assertEqual((params["latitude"],params["longitude"]),(23.1,113.1))
   self.assertEqual(params["forecast_days"],3)
   return {"timezone":"Asia/Shanghai","daily":{"time":[(today+timedelta(days=i)).isoformat() for i in range(3)],
       "weather_code":[0,61,3],"temperature_2m_min":[10,11,12],
       "temperature_2m_max":[19,18,17],"precipitation_probability_max":[0,80,10]}}
  forwarded=[]
  async def original(args):
   forwarded.append(args);return {"source":"weather","status":"selected"}
  with patch.object(e,"fetch",side_effect=response) as f,patch.object(e.time,"time",return_value=self.now):
   for loc in [None,e.location({"mode":"off"},self.cn,trust=True),e.location(self.auto,{**self.cn,"HTTP_X_SYNORA_COUNTRY":"JP"},trust=True),e.location(self.auto,self.cn,trust=False)]:
    _,tool=e.scoped_weather_tool(("weather",original),lambda:loc)
    self.assertEqual(asyncio.run(tool({"source":"weather","query":"本地"}))["status"],"no_results")
   f.assert_not_called()
   _,tool=e.scoped_weather_tool(("weather",original),lambda:e.location(self.auto,self.cn,trust=True))
   result=asyncio.run(tool({"source":"weather","query":"本地"}))
   self.assertEqual(result["status"],"selected")
   self.assertIn((today+timedelta(days=1)).isoformat(),result["results"][0]["excerpt"])
   self.assertNotIn("Guangzhou",json.dumps(result))
   self.assertEqual(f.call_count,2)
   asyncio.run(tool({"source":"weather","query":"Tokyo,JP"}))
   self.assertEqual(forwarded,[{"source":"weather","query":"Tokyo,JP"}])
   self.assertEqual(f.call_count,2)
 def test_weather_change(self):
  a={"state_snapshot":[{"source":e.SOURCE,"properties":{"室外温度(℃)":10,"天气":"晴朗","时段":"白天"}}]}
  b={"state_snapshot":[{"source":e.SOURCE,"properties":{"室外温度(℃)":14,"天气":"晴朗","时段":"白天"}}]}
  self.assertTrue(auto_feedback.significant_change(a,b))
  self.assertFalse(auto_feedback.significant_change(a,a))
