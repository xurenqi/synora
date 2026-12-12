import asyncio,json,unittest
from unittest.mock import Mock,patch
from types import SimpleNamespace
from rebuild import cognition as c
from rebuild import layers
from synora.runtime import Reply

A={"source":"ma:aaaaaaaaaaaa:user","quote":"海边录音项目改用 FLAC"}
B={"source":"ma:bbbbbbbbbbbb:user","quote":"图纸归档项目改用 PDF"}
MSG=[{"role":"system","content":"规则"},{"role":"user","content":"之前那个改了吗？","_source":"current_user"}]
def valid(x):
    return {"source":"ma_historical_dialogue","ref":x["source"][3:],"role":"user","quote":x["quote"],"status":"historical_dialogue_not_verified_fact"},"selected"
def packet(**kw):
    return {"context":"","need":"","evidence":[],**kw}
class ActiveClarification(unittest.TestCase):
    def test_strict_packet_and_no_mixed_requests(self):
        self.assertEqual(c.preflight_packet(packet(clarification=[A,B]))["clarification"],[A,B])
        for bad in ([A,A],[A], [A,B,A], [A,{**B,"quote":A["quote"]}], [A,{**B,"label":"invented"}], [A,{**B,"source":"other"}]):
            self.assertNotIn("clarification",c.preflight_packet(packet(clarification=bad)))
        for kw in ({"need":"查找时间"},{"evidence":[A]},{"context":"已有依据"},{"time_lookup":{}},{"lookups":[{"time_lookup":{}}]}):
            self.assertNotIn("clarification",c.preflight_packet(packet(clarification=[A,B],**kw)))
    def test_alias_restore(self):
        original=[{},{"content":json.dumps({"known_context":{"ma_candidates":[A,B]}})}]
        sent=[{},{"content":json.dumps({"known_context":{"ma_candidates":[{**A,"source":"ma:1"},{**B,"source":"ma:2"}]}})}]
        r=Reply(json.dumps(packet(clarification=[{**A,"source":"ma:1"},{**B,"source":"ma:2"}])),{})
        self.assertEqual(c.preflight_packet(c.preflight_object(c._restore_preflight_sources(original,sent,r).text))["clarification"],[A,B])
    def test_all_or_none(self):
        rt=SimpleNamespace(store=object())
        with patch("rebuild.ma_advisor.select_evidence",side_effect=[valid(A),valid(B)]) as sel,patch.object(c,"_diagnostic"):
            result=c._attach_clarification(rt,"owner",1,MSG,{"ma_candidates":[A,B]},("req",{}),[A,B],{})
            self.assertEqual(sel.call_count,2)
            self.assertNotIn("evidence",result)
            self.assertEqual(len(result["clarification_candidates"]),2)
            wire=c._dialogue_wire(c._context_messages(MSG,result))
            self.assertEqual(wire[-1]["content"],MSG[-1]["content"])
            self.assertIn("待区分",wire[-2]["content"])
            self.assertIn(A["quote"],wire[-2]["content"])
        for second in ((None,"source_changed"),({**valid(B)[0],"role":"assistant"},"selected")):
            with patch("rebuild.ma_advisor.select_evidence",side_effect=[valid(A),second]),patch.object(c,"_diagnostic"):
                self.assertEqual(c._attach_clarification(rt,"owner",1,MSG,{"ma_candidates":[A,B]},("req",{}),[A,B],{}),{})
        with patch("rebuild.ma_advisor.select_evidence") as sel,patch.object(c,"_diagnostic"):
            self.assertEqual(c._attach_clarification(rt,"owner",1,MSG,{"ma_candidates":[A,{**B,"supersedes":A["source"]}]},("req",{}),[A,B],{}),{})
            sel.assert_not_called()
    def test_prompt_scope(self):
        self.assertIn("必要的主动消歧不是日常反问",layers.COGNITION_PROTOCOL)
        self.assertIn("已有足够依据就回答",layers.COGNITION_PROTOCOL)
        self.assertIn("不编造选项",c.CLARIFICATION_INSTRUCTION)
        self.assertIn("结合上一轮原问题",layers.COGNITION_PROTOCOL)
    def test_b_route_two_calls_and_actual_user_last(self):
        class Runtime:
            store=object()
            providers={"DS":object(),"Qwen":object()}
            def __init__(self):self.sent=[]
            async def respond(self,provider,messages,**kw):
                self.sent.append((provider,messages))
                return Reply("你说的是海边录音，还是图纸归档？",{})
        async def selector(*a,**kw):
            return Reply(json.dumps(packet(clarification=[A,B]),ensure_ascii=False),{})
        async def batch(*a,**kw):return {"lookup":""}
        rt=Runtime()
        with patch.object(c,"_respond",side_effect=selector) as q,patch.object(c,"model_runtime",return_value=rt),patch.object(c,"_preflight_batch",side_effect=batch),patch.object(c,"_attach_ma",side_effect=lambda *a:a[-1]),patch("rebuild.ma_advisor.select_evidence",side_effect=[valid(A),valid(B)]),patch.object(c,"_diagnostic"):
            answer,needed=asyncio.run(c.dispatch(rt,"owner",1,"DS",MSG,MSG[-1]["content"],{},{"kind":"preflight"},selector="Qwen",prompts=None,known_context={"ma_candidates":[A,B]},ma_trial=("req",{})))
        self.assertEqual(q.call_count,1)
        self.assertEqual(len(rt.sent),1)
        self.assertIn(A["quote"],rt.sent[0][1][-2]["content"])
        self.assertIn(B["quote"],rt.sent[0][1][-2]["content"])
        self.assertEqual(rt.sent[0][1][-1]["content"],MSG[-1]["content"])
        self.assertEqual(answer,"你说的是海边录音，还是图纸归档？")
        self.assertFalse(needed)
if __name__=="__main__":unittest.main()
