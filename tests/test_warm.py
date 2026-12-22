import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
import app as module
import people
import store


class Now:
    """Runs submitted work at once, in order."""
    def submit(self, fn, *args):
        fn(*args)


def entry(node):
    return NS(entry_id=node, object_id=int(node[2:]), title=f'Title {node}', release_year=2000, object_type='MOVIE',
              url='', short_description='', poster='', imdb_id='tt0133093',
              scoring=NS(imdb_score=7.0, imdb_votes=10, tomatometer=50))


class WarmTest(unittest.TestCase):
    def setUp(self):
        module._WARM_SEEN.clear(); module._warm_queued[0] = 0; module._RATINGS_CACHE.clear()
        patch.object(store, 'enabled', return_value=True).start()
        patch.object(store, 'load', return_value=None).start()
        self.saved = patch.object(store, 'save').start()
        self.titles = patch.object(store, 'save_titles').start()
        patch.object(module, '_WARMER', Now()).start()
        patch.object(module, 'WARM_PAUSE_SECONDS', 0).start()
        self.details = patch.object(module, 'details', side_effect=lambda n, **k: entry(n)).start()
        self.credits = patch.object(people, 'title_credits').start()
        self.facts = patch.object(people, 'title_facts').start()
        self.dtdd = patch.object(people, '_dtdd').start()
        self.cast = patch.object(people, 'cast_details').start()
        self.addCleanup(patch.stopall); self.addCleanup(module._WARM_SEEN.clear); self.addCleanup(module._RATINGS_CACHE.clear)

    def test_listed_titles_are_fetched_once_and_never_from_doesthedogdie(self):
        module.warm_titles(['tm1', 'tm2', 'tm1', 'bad', 'ts3'])
        self.assertEqual([c.args[0] for c in self.details.call_args_list], ['tm1', 'tm2', 'ts3'])
        self.assertEqual(self.credits.call_count, 3); self.assertEqual(self.facts.call_count, 3)
        self.dtdd.assert_not_called(); self.cast.assert_not_called()
        self.assertEqual(self.titles.call_count, 3)  # Each title remembered.
        module.warm_titles(['tm1', 'tm2'])  # Seen today: skipped.
        self.assertEqual(self.details.call_count, 3)
        self.assertEqual(module._warm_queued[0], 0)

    def test_caps_per_list_and_skips_known_ratings(self):
        module._cache_ratings('tm0', {'imdb': 1})
        module.warm_titles([f'tm{i}' for i in range(30)])
        self.assertEqual(self.credits.call_count, module.WARM_PER_LIST)
        self.assertNotIn('tm0', [c.args[0] for c in self.details.call_args_list])  # Already had ratings.

    def test_failures_stay_quiet_and_off_without_database(self):
        self.credits.side_effect = RuntimeError('boom')
        module.warm_titles(['tm5'])
        self.assertEqual(module._warm_queued[0], 0)
        with patch.object(store, 'enabled', return_value=False):
            module.warm_titles(['tm6'])
        self.assertNotIn('tm6', module._WARM_SEEN)


if __name__ == '__main__':
    unittest.main()
