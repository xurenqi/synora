"""Real Node worker + existing ACE B/C routes + deterministic stub providers."""
import json
import shutil
import tempfile
import unittest
import uuid

from rebuild import ace, cognitive_prompts as cp, ma_advisor, observe
from rebuild.chat import Chat
from synora.runtime import Reply

def tid(): return uuid.uuid4().hex

CUE="旧唱机转盘吱呀响"
MEM="奶奶拿蜡烛擦皮带"

class Dialogue:
    name="dialogue-model"
    model="test"
    def __init__(self): self.requests=[]; self.seed=[]
    async def complete(self,messages):
        self.requests.append(messages)
        if self.seed: return Reply(self.seed.pop(0),{})
        text="\n".join(m["content"] for m in messages if "【本轮补充资料，并非网友发言】" in m["content"])
        return Reply("记得："+MEM if MEM in text else "我不知道。",{})

class Selector:
    name="cognition-model"
    model="test"
    def __init__(self): self.requests=[]; self.choice="accept"; self.before_return=None; self.route="B"
    async def complete(self,messages):
        self.requests.append(messages)
        data=json.loads(messages[1]["content"])
        candidates=data["known_context"].get("ma_candidates",[])
        ev=[]
        if self.choice in ("accept","complement"):
            found=next((x for x in candidates if x["quote"]==MEM),None)
            if found: ev=[{"source":found["source"],"quote":MEM}]
        elif self.choice=="fabricate":
            if candidates: ev=[{"source":candidates[0]["source"],"quote":"未曾出现的虚构证据"}]
        elif self.choice=="unknown":
            ev=[{"source":"ma:unknown:ai","quote":MEM}]
        if self.before_return: self.before_return()
        packet={"context":"","need":"","evidence":ev}
        if self.choice=="complement": packet["time_lookup"]={}
        if self.route=="C":
            packet.update(decision="revise" if ev else "pass",reply="" if ev else data["my_draft"])
        return Reply(json.dumps(packet,ensure_ascii=False),{})

@unittest.skipUnless(shutil.which("node") and ma_advisor.WORKER.is_file(),"requires Node checkout")
class MAConsumptionTests(unittest.TestCase):
    def setUp(self):
        self.seed_fixture()
    def seed_fixture(self):
        root=tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.ds=Dialogue();self.q=Selector()
        self.chat=Chat(root.name,[self.ds,self.q],independent_environment=True)
        self.owner="alice"
        self.old=self.chat.create(self.owner)
        cp.set_role(self.chat.store,self.owner,self.q.name,self.chat.runtime.providers)
        ace.save_settings(self.chat.store,self.owner,"manual","A",False)
        self.ds.seed=[MEM,"这是她的纪念物"]
        for text in (CUE,"唱片套里发现舞会门票"):
            self.assertEqual(self.chat.send(self.owner,self.old,tid(),self.ds.name,text)["state"],"done")
    def run_turn(self,route="B",enabled=True):
        self.chat.ma_consume=enabled
        self.q.route=route
        ace.save_settings(self.chat.store,self.owner,"manual",route,False)
        session=self.chat.create(self.owner);request=tid()
        start=(len(self.ds.requests),len(self.q.requests))
        result=self.chat.send(self.owner,session,request,self.ds.name,CUE)
        self.assertEqual(result["state"],"done")
        snap=observe.snapshot(self.chat,self.owner,session,request)
        self.assertEqual(snap["ace_dispatch"]["route"],route)
        return result["answer"],(len(self.ds.requests)-start[0],len(self.q.requests)-start[1])
    def test_b_paired_consume_without_extra_calls(self):
        self.assertEqual(self.run_turn(enabled=False),("我不知道。",(1,1)))
        # Independent matched history: the baseline question/reply must not
        # enter the treatment arm's candidate pool.
        self.seed_fixture()
        self.assertEqual(self.run_turn(),("记得："+MEM,(1,1)))
        final=self.ds.requests[-1]
        self.assertEqual(final[-1]["content"],CUE)
        self.assertIn("ma_historical_dialogue",final[-2]["content"])
        self.assertIn("historical_dialogue_not_verified_fact",final[-2]["content"])
    def test_b_complementary_lookup_and_primary_quote(self):
        self.q.choice="complement"
        self.assertEqual(self.run_turn(),("记得："+MEM,(1,1)))
        final=self.ds.requests[-1]
        self.assertIn("server_clock",final[-2]["content"])
        self.assertIn(MEM,final[-2]["content"])
        self.assertIn("ma_historical_dialogue",final[-2]["content"])
    def test_b_reject(self):
        self.q.choice="reject"
        self.assertEqual(self.run_turn(),("我不知道。",(1,1)))
    def test_b_fabricated_quote(self):
        self.q.choice="fabricate"
        self.assertEqual(self.run_turn(),("我不知道。",(1,1)))
    def test_b_unknown_reference(self):
        self.q.choice="unknown"
        self.assertEqual(self.run_turn(),("我不知道。",(1,1)))
    def test_b_deleted_after_preview(self):
        self.q.before_return=lambda:self.chat.update_session(self.owner,self.old,"delete")
        self.assertEqual(self.run_turn(),("我不知道。",(1,1)))
    def test_a_never_injects(self):
        self.assertEqual(self.run_turn("A"),("我不知道。",(1,0)))
    def test_c_existing_revision_path(self):
        self.assertEqual(self.run_turn("C"),("记得："+MEM,(2,1)))
    def test_c_pass_has_no_extra_call(self):
        self.q.choice="reject"
        self.assertEqual(self.run_turn("C"),("我不知道。",(1,1)))

if __name__=="__main__":unittest.main()
