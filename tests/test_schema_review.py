import unittest
from synora.schema_review import review, schema_module

OLD = 'db.execute("CREATE TABLE example (id INTEGER)")'
NEW = 'db.execute("CREATE TABLE example (id INTEGER, value TEXT)")'
PATH = 'synora/store.py'


class SchemaReviewTests(unittest.TestCase):
    def test_change_requires_review(self):
        result = review({PATH: (OLD, NEW)})
        self.assertEqual(result['status'], 'review_required')
        self.assertFalse(result['release_authorized'])

    def test_exact_note_not_release_approval(self):
        changes = {PATH: (OLD, NEW)}
        digest = review(changes)['change_digest']
        note = {'change_digest': digest, 'assessment': 'migration_review_required', 'reason': 'Review migration on old copy'}
        report = review(changes, note)
        self.assertEqual(report['status'], 'review_recorded')
        self.assertFalse(report['release_authorized'])
        self.assertEqual(review({PATH: (OLD, NEW + '\nprint(1)')}, note)['status'], 'review_required')

    def test_new_and_deleted_schema_modules(self):
        for before, after in [(None, NEW), (OLD, None)]:
            self.assertEqual(review({PATH: (before, after)})['status'], 'review_required')

    def test_comments_and_ordinary_module(self):
        self.assertEqual(review({PATH: (OLD, OLD + '\n# comment')})['status'], 'no_detected_schema_source_change')
        self.assertEqual(review({'synora/a.py': ('x=1', 'x=2')})['status'], 'no_detected_schema_source_change')

    def test_conservative_whole_module_check(self):
        self.assertEqual(review({PATH: (OLD + '\nx=1', OLD + '\nx=2')})['status'], 'review_required')

    def test_more_ddl_forms(self):
        for sql in ('ALTER TABLE x ADD y', 'DROP INDEX idx', 'CREATE VIRTUAL TABLE x USING fts5(y)', 'CREATE UNIQUE INDEX idx ON x(y)', 'PRAGMA user_version=2'):
            self.assertIsNotNone(schema_module(repr(sql)))

    def test_incomplete_note(self):
        changes = {PATH: (OLD, NEW)}
        note = {'change_digest': review(changes)['change_digest'], 'assessment': 'migration_review_required', 'reason': ' '}
        self.assertEqual(review(changes, note)['status'], 'review_required')
