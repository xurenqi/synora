import sqlite3
import unittest
from rebuild.ma_advisor import history, propose, decide

class BridgeTests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:'); self.db.row_factory=sqlite3.Row
        self.db.executescript('''CREATE TABLE rebuild_sessions(id TEXT,owner TEXT);
          CREATE TABLE rebuild_session_options(session TEXT,deleted_at REAL);
          CREATE TABLE rebuild_turns(id TEXT,session TEXT,prompt TEXT,answer TEXT,state TEXT,created REAL,event INTEGER);
          INSERT INTO rebuild_sessions VALUES('a','alice'),('b','bob'),('c','alice'),('d','alice');
          INSERT INTO rebuild_session_options VALUES('c',1);
          INSERT INTO rebuild_turns VALUES('t1','a','旧唱机','蜡烛','done',1,1),('t2','a','门票','舞会','done',2,2),('t3','b','其他用户','其他','done',3,3),('t4','c','已删除','已删除','done',4,4),('t5','d','未完成',NULL,'pending',5,5),('t6','d','新会话','新的回答','done',6,6);''')
        self.route={'kind':'direct','route':'A'}
    def tearDown(self):self.db.close()
    def run_fake(self,packet):
        self.assertNotIn('t3:user',[r['id'] for r in packet['events']]); return {'candidates':[{'ref':ref,'score':.5,'gain':.1} for ref in ['t3:user','t4:user','t5:user','t2:ai','t1:ai','t1:ai','t6:ai']]}
    def proposal(self,**kw):return propose(self.db,'alice','req','旧唱机',self.route,before=10,runner=self.run_fake,**kw)
    def test_source_filter(self):self.assertEqual([r['id'] for r in history(self.db,'alice','req',before=10)],['t1:user','t1:ai','t2:user','t2:ai','t6:user','t6:ai'])
    def test_session_boundaries(self):self.assertEqual([r['parent'] for r in history(self.db,'alice','req',before=10)],['','t1:user','t1:ai','t2:user','','t6:user'])
    def test_route_preserved(self):self.assertEqual(self.proposal()['route'],'A');self.assertEqual(self.route,{'kind':'direct','route':'A'})
    def test_visible_and_duplicate(self):self.assertEqual([r['ref'] for r in self.proposal(visible=['t2'])['candidates']],['t1:ai','t6:ai'])
    def test_no_auto_injection(self):self.assertTrue(all('body' not in r for r in self.proposal()['candidates']))
    def test_explicit_accept(self):self.assertEqual(decide(self.db,'alice','req',self.proposal(),'t1:ai')['body'],'蜡烛')
    def test_reject(self):self.assertEqual(decide(self.db,'alice','req',self.proposal())['status'],'rejected')
    def test_owner_scope(self):
        with self.assertRaises(PermissionError):decide(self.db,'bob','req',self.proposal(),'t1:ai')
    def test_request_scope(self):
        with self.assertRaises(PermissionError):decide(self.db,'alice','other',self.proposal(),'t1:ai')
    def test_invalid_ref(self):self.assertEqual(decide(self.db,'alice','req',self.proposal(),'t3:user')['status'],'invalid_ref')
    def test_deleted_after_proposal(self):
        p=self.proposal();self.db.execute("INSERT INTO rebuild_session_options VALUES('a',11)");self.assertEqual(decide(self.db,'alice','req',p,'t1:ai')['status'],'source_changed')
    def test_changed_after_proposal(self):
        p=self.proposal();self.db.execute("UPDATE rebuild_turns SET answer='new' WHERE id='t1'");self.assertEqual(decide(self.db,'alice','req',p,'t1:ai')['status'],'source_changed')
    def test_direct_tool_no_worker(self):self.assertEqual(propose(self.db,'alice','req','x',{'kind':'direct_tool'},before=10,runner=lambda _:self.fail())['reason'],'route_ineligible')
    def test_worker_failure(self):
        def fail(_):raise OSError('unavailable')
        self.assertEqual(propose(self.db,'alice','req','x',self.route,before=10,runner=fail)['reason'],'worker_unavailable')
    def test_empty_history(self):self.assertEqual(propose(self.db,'none','req','x',self.route,before=10,runner=lambda _:self.fail())['reason'],'empty_history')

if __name__=='__main__':unittest.main()
