"""Exercise the scoped joint deletion and same-cut retry on real SQLite."""
import json
import tempfile
import unittest
from unittest.mock import patch
from rebuild import ace, ace_memory_tasks as mt
from rebuild.chat import Chat
from rebuild.test_ace_dispatch import Recorder, tid


class JointMemoryTests(unittest.TestCase):
    def setUp(self):
        root = tempfile.TemporaryDirectory()
        self.addCleanup(root.cleanup)
        self.ds = Recorder('DeepSeek', [], [])
        self.chat = Chat(root.name, [self.ds], independent_environment=True)
        self.owner = 'owner'
        self.session = self.chat.create(self.owner)
        ace.save_settings(self.chat.store, self.owner, 'manual', 'A', False)

    def submit(self, text, joint=True):
        turn = tid()
        self.ds.outputs.append('答复。\n' + text)
        self.chat.send(self.owner, self.session, turn, self.ds.name, '普通消息')
        with self.chat.store.transaction() as db:
            event = db.execute('SELECT event FROM rebuild_turns WHERE id=?', (turn,)).fetchone()[0]
            payload = json.loads(db.execute('SELECT payload FROM events WHERE seq=?', (event,)).fetchone()[0])
            payload['ma_joint_context'] = joint
            db.execute('UPDATE events SET payload=? WHERE seq=?', (json.dumps(payload), event))
            # Re-exercise actual capture with the intended persisted mode flag.
            db.execute('DELETE FROM rebuild_ace_memory_tasks WHERE turn=?', (turn,))
            mt.capture(db, self.chat.store, self.owner, self.session, turn, event, 'DeepSeek', False)
            return dict(db.execute('SELECT * FROM rebuild_ace_memory_tasks WHERE turn=?', (turn,)).fetchone())

    def roll(self, cut):
        with self.chat.store.transaction() as db:
            mt.roll(db, self.chat.store, self.owner, self.session, cut)

    def test_delete_version_and_scope(self):
        item = self.submit('<ADD TEMP>临时事项</ADD>')
        self.roll(1)
        self.assertEqual(self.submit('<DELETE TEMP '+item['id']+'/>', joint=False)['state'], 'rejected')
        self.assertEqual(self.submit('<DELETE L1 '+item['id']+'/>')['state'], 'rejected')
        self.assertEqual(self.submit('<DELETE TEMP '+item['id']+'/>')['state'], 'pending')
        self.roll(4)
        with self.chat.store.transaction(write=False) as db:
            self.assertEqual(mt.records(db, self.owner), [])
            versions = db.execute('SELECT revision,active FROM rebuild_ace_memory_records WHERE id=? ORDER BY revision', (item['id'],)).fetchall()
            self.assertEqual([tuple(r) for r in versions], [(1,1),(2,0)])
            self.assertEqual(db.execute('SELECT count(*) FROM rebuild_turns').fetchone()[0], 4)

    def test_same_cut_retries_and_deduplicates(self):
        item = self.submit('<ADD TEMP>临时事项</ADD>')
        with patch.object(mt, '_apply', side_effect=RuntimeError('transient')):
            self.roll(1)
        with self.chat.store.transaction(write=False) as db:
            self.assertEqual(mt.records(db, self.owner), [])
            self.assertEqual(db.execute('SELECT reason FROM rebuild_ace_memory_tasks WHERE id=?', (item['id'],)).fetchone()[0], 'retry')
        self.roll(1)
        self.roll(1)
        with self.chat.store.transaction(write=False) as db:
            self.assertEqual(len(mt.records(db, self.owner)), 1)
            self.assertEqual(db.execute('SELECT count(*) FROM rebuild_ace_memory_records WHERE id=?', (item['id'],)).fetchone()[0], 1)

    def test_protocol_and_owner(self):
        self.assertIn('DELETE 暂不可用', mt.protocol())
        self.assertIn('<DELETE TEMP', mt.protocol(True))
        item = self.submit('<ADD TEMP>临时事项</ADD>')
        with self.chat.store.transaction(write=False) as db:
            self.assertFalse(mt._delete_allowed(db, 'other', item['event'], 'TEMP'))
            self.assertTrue(mt._delete_allowed(db, self.owner, item['event'], 'TEMP'))

if __name__ == '__main__':
    unittest.main()
