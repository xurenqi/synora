import sqlite3, unittest

# Research-only ledger. No production database access.
SCHEMA = """CREATE TABLE IF NOT EXISTS feedback(
 owner TEXT NOT NULL, turn TEXT NOT NULL, module TEXT NOT NULL,
 target TEXT NOT NULL, source TEXT NOT NULL, receipt TEXT NOT NULL,
 revision INTEGER NOT NULL, label INTEGER NOT NULL,
 PRIMARY KEY(owner,turn,module,target,source,revision),
 UNIQUE(owner,receipt,module,target)
)"""

def append(db, *, owner, turn, module, target, source, receipt, revision, label):
    if module not in ('MA','ACE') or source not in ('teacher','manual'):
        raise ValueError('unsupported feedback')
    if not all(isinstance(x,str) and x for x in (owner,turn,target,receipt)):
        raise ValueError('missing scope')
    if type(label) is not int or label not in (-1,1) or type(revision) is not int or revision<1:
        raise ValueError('invalid label/revision')
    key=(owner,turn,module,target,source)
    with db:
        old=db.execute('SELECT revision,label,receipt FROM feedback WHERE owner=? AND turn=? AND module=? AND target=? AND source=? ORDER BY revision DESC LIMIT 1',key).fetchone()
        if old and revision<=old[0]:
            if (revision,label,receipt)==old:return False
            raise ValueError('stale or conflicting revision')
        if revision!=(old[0]+1 if old else 1):raise ValueError('revision gap')
        db.execute('INSERT INTO feedback VALUES(?,?,?,?,?,?,?,?)',(*key,receipt,revision,label))
    return True

def evidence(db,owner,module):
    return db.execute("""SELECT f.turn,f.target,f.source,f.label FROM feedback f
    WHERE f.owner=? AND f.module=? AND f.revision=(SELECT max(g.revision) FROM feedback g
    WHERE g.owner=f.owner AND g.turn=f.turn AND g.module=f.module AND g.target=f.target AND g.source=f.source)
    ORDER BY f.turn,f.target,f.source""",(owner,module)).fetchall()

class Tests(unittest.TestCase):
    def setUp(self):
        self.db=sqlite3.connect(':memory:')
        self.db.execute(SCHEMA)
        self.base=dict(owner='a',turn='t',module='MA',target='ref',source='teacher',receipt='r1',revision=1,label=1)
    def add(self,**kw):return append(self.db,**(self.base|kw))
    def test_replay(self):
        self.assertTrue(self.add());self.assertFalse(self.add())
        self.assertEqual(len(evidence(self.db,'a','MA')),1)
    def test_revision(self):
        self.add();self.add(receipt='r2',revision=2,label=-1)
        self.assertEqual(evidence(self.db,'a','MA'),[('t','ref','teacher',-1)])
    def test_manual_separate(self):
        self.add();self.add(source='manual',receipt='m1',label=-1)
        self.assertEqual(len(evidence(self.db,'a','MA')),2)
    def test_owner_module(self):
        self.add();self.add(owner='b');self.add(module='ACE')
        self.assertEqual(len(evidence(self.db,'a','MA')),1)
        self.assertEqual(len(evidence(self.db,'b','MA')),1)
        self.assertEqual(len(evidence(self.db,'a','ACE')),1)
    def test_conflict(self):
        self.add()
        with self.assertRaises(ValueError):self.add(label=-1)
    def test_gap(self):
        with self.assertRaises(ValueError):self.add(revision=2)
    def test_invalid(self):
        with self.assertRaises(ValueError):self.add(label=True)
    def test_duplicate_receipt(self):
        self.add()
        with self.assertRaises(sqlite3.IntegrityError):self.add(turn='other')
        self.assertEqual(len(evidence(self.db,'a','MA')),1)
if __name__=='__main__':unittest.main()
