"""Round trips through a real Postgres. Set TEST_DATABASE_URL to run (skipped otherwise)."""
import os
import time
import unittest
from unittest.mock import patch
import store
import people

URL = os.environ.get('TEST_DATABASE_URL', '')


@unittest.skipUnless(URL, 'TEST_DATABASE_URL not set')
class StoreTest(unittest.TestCase):
    def setUp(self):
        patch.dict(os.environ, {'DATABASE_URL': URL}).start()
        store._PAUSE['until'] = 0
        if store._POOL['pool'] is None: store._pool()
        with store._pool().connection() as conn:
            conn.execute('TRUNCATE msno.cache, msno.titles')
        people._CACHE.clear()
        self.addCleanup(patch.stopall); self.addCleanup(people._CACHE.clear)

    def round_trip(self, key, value):
        store.save(key, value, 3600); store.flush()
        return store.load(key)

    def test_awkward_types_survive(self):
        verdicts = {'found': True, 'url': 'u', 'verdicts': {153: {'name': 'a dog dies', 'answer': 'No', 'yes': 4, 'no': 59, 'level': ''}}}
        self.assertEqual(self.round_trip(('warnings', 'tt0133093'), verdicts), verdicts)  # Int keys come back as ints.
        cast = {'Q43416': {'names': {'keanu reeves'}, 'file': 'K.jpg', 'works': {'tt0111257': {'title': 'Speed', 'popularity': 9}}}}
        self.assertEqual(self.round_trip(('cast-details', 'tt0133093'), cast), cast)  # Sets too.
        roles = {('Q43416', 'tt0111257'): 'Jack Traven'}
        self.assertEqual(self.round_trip(('cast-roles', 'tt0133093'), roles), roles)  # And tuple keys.

    def test_unknown_kinds_and_lossy_values_stay_in_memory(self):
        self.assertIsNone(self.round_trip(('suggest', 'x'), [1]))
        self.assertIsNone(self.round_trip(('facts', 'tt1'), {'when': {1, 2}}))  # A set would not read back.

    def test_expired_rows_are_refetched(self):
        store.save(('facts', 'tt1'), {'a': 1}, 0.01); store.flush(); time.sleep(0.05)
        self.assertIsNone(store.load(('facts', 'tt1')))

    def test_cached_survives_a_restart_and_failures_are_not_stored(self):
        calls = []
        def load(): calls.append(1); return [{'node_id': 'tm11', 'title': 'Reloaded'}]
        self.assertEqual(people._cached(('similar', 'tm10'), load), [{'node_id': 'tm11', 'title': 'Reloaded'}]); store.flush()
        people._CACHE.clear()  # As after a restart.
        self.assertEqual(people._cached(('similar', 'tm10'), load), [{'node_id': 'tm11', 'title': 'Reloaded'}])
        self.assertEqual(len(calls), 1)
        def broken(): raise ValueError('down')
        with self.assertRaises(people.MetadataUnavailable): people._cached(('similar', 'tm99'), broken)
        store.flush(); self.assertIsNone(store.load(('similar', 'tm99')))

    def test_titles_are_searchable(self):
        store.save_titles([{'node_id': 'tm10', 'imdb_id': 'tt0133093', 'title': 'The Matrix', 'year': 1999, 'kind': 'MOVIE'},
                           {'node_id': 'tm11', 'title': '100% Wolf', 'year': '', 'kind': 'MOVIE'}]); store.flush()
        self.assertEqual([t['title'] for t in store.search_titles('matr')], ['The Matrix'])
        self.assertEqual([t['title'] for t in store.search_titles('100%')], ['100% Wolf'])  # % is literal.
        self.assertEqual(store.search_titles('0_'), [])  # So is _.

    def test_checked_titles_search_cached_warnings_only(self):
        def verdicts(answer): return {'found': True, 'url': 'u', 'verdicts': {153: {'name': 'a dog dies', 'answer': answer, 'yes': 1, 'no': 9, 'level': ''}}}
        store.save_titles([{'node_id': 'tm10', 'imdb_id': 'tt0133093', 'title': 'The Matrix', 'year': 1999, 'kind': 'MOVIE'},
                           {'node_id': 'tm20', 'imdb_id': 'tt0111257', 'title': 'Speed', 'year': 1994, 'kind': 'MOVIE'},
                           {'node_id': 'tm30', 'imdb_id': 'tt0000003', 'title': 'Old Yeller', 'year': 1957, 'kind': 'MOVIE'}])
        store.save(('warnings', 'tt0133093'), verdicts('No'), 3600)
        store.save(('warnings', 'tt0111257'), verdicts('No'), 3600)
        store.save(('warnings', 'tt0000003'), verdicts('Yes'), 0.01)  # Expired: not listed.
        store.save(('similar', 'tm10'), [], 3600); store.flush(); time.sleep(0.05)
        titles, total = store.checked_titles([153], 'No')
        self.assertEqual([t['title'] for t in titles], ['Speed', 'The Matrix']); self.assertEqual(total, 2)
        self.assertEqual(titles[0]['votes'], [{'name': 'a dog dies', 'yes': 1, 'no': 9}])
        self.assertEqual(store.checked_titles([153], 'Yes'), ([], 2))
        self.assertEqual(store.checked_titles([153, 999], 'No'), ([], 2))  # All chosen must match.
        self.assertEqual(store.checked_titles([], 'No'), ([], 0))

    def test_people_from_cached_credits(self):
        keanu = {'id': '3036', 'name': 'Keanu Reeves', 'role': 'ACTOR', 'source': 'justwatch', 'character': 'Neo'}
        for node in ('tm10', 'tm11'):
            store.save(('credits', node), {'title': 'x', 'is_series': False, 'cast': [keanu], 'directors': [
                {'id': '1', 'name': 'Lana Wachowski', 'role': 'DIRECTOR', 'source': 'justwatch', 'character': ''}], 'writers': [], 'imdb_id': None}, 3600)
        store.flush()
        self.assertEqual(store.search_people('keanu'), [{'id': '3036', 'name': 'Keanu Reeves', 'role': 'ACTOR', 'titles': 2}])
        self.assertEqual(store.search_people('wachow')[0]['role'], 'DIRECTOR')
        self.assertEqual(store.search_people('%'), [])

    def test_down_database_falls_back_quickly(self):
        store.close()
        with patch.dict(os.environ, {'DATABASE_URL': 'postgresql://x:y@127.0.0.1:1/none'}):
            started = time.time()
            self.assertIsNone(store.load(('facts', 'tt1')))
            self.assertLess(time.time() - started, 5)
            self.assertGreater(store._PAUSE['until'], time.time())  # Then pauses: no more waiting.
            self.assertIsNone(store.load(('facts', 'tt1')))
        store.close(); store._PAUSE['until'] = 0


if __name__ == '__main__':
    unittest.main()
