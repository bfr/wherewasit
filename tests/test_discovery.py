import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
import httpx
import app as module
import people


def node(node_id, name, kind='MOVIE', poster='/poster/1/{profile}/x.{format}'):
    return {'id': node_id, 'objectType': kind, 'content': {
        'title': name, 'originalReleaseYear': 2003, 'shortDescription': 'About it', 'posterUrl': poster}}


class SimilarTest(unittest.TestCase):
    def setUp(self):
        module.app.config.update(TESTING=True, SECRET_KEY='test-session-secret')
        self.client = module.app.test_client()
        people._CACHE.clear()
        patch.object(module, 'APP_PASSWORD', '').start()
        self.addCleanup(patch.stopall); self.addCleanup(people._CACHE.clear)

    def similar(self, edges):
        return patch.object(people, '_graphql', return_value={'node': {'similarTitlesV2': {'edges': [{'node': n} for n in edges]}}})

    def test_similar_titles_become_cards_and_skip_bad_ids_and_itself(self):
        with self.similar([node('tm11', 'Reloaded'), node('tm10', 'Itself'), node('bad', 'Broken'),
                           node('ts5', 'A show', 'SHOW', 'https://evil.example/p.jpg')]) as graph:
            cards = people.similar_titles('tm10')
            people.similar_titles('tm10')
        self.assertEqual([c['node_id'] for c in cards], ['tm11', 'ts5'])
        self.assertEqual(cards[0]['poster'], 'https://images.justwatch.com/poster/1/{profile}/x.{format}')
        self.assertEqual(cards[1]['poster'], '')  # Only JustWatch images.
        self.assertEqual(graph.call_count, 1)  # Cached.
        with self.assertRaises(ValueError):
            people.similar_titles('x1')

    def test_similar_strip_links_to_availability_and_back(self):
        with self.similar([node('tm11', 'The Matrix Reloaded'), node('ts5', 'A <b> show', 'SHOW')]):
            html = self.client.get('/api/similar/tm10?back=/%3Faction%3Davailability%23detail').get_data(as_text=True)
        self.assertIn('More like this', html)
        self.assertIn('selected_node_id=tm11', html)
        self.assertIn('back=/?action%3Davailability%23detail', html)
        self.assertIn('/s166/x.webp', html)
        self.assertIn('A &lt;b&gt; show', html); self.assertIn('Series', html)

    def test_similar_handles_errors_and_outside_back_links(self):
        with patch.object(people, '_graphql', side_effect=httpx.ConnectError('down')):
            self.assertEqual(self.client.get('/api/similar/tm10').status_code, 503)
        self.assertEqual(self.client.get('/api/similar/nope').status_code, 400)
        with self.similar([node('tm11', 'Reloaded')]):
            html = self.client.get('/api/similar/tm12?back=https://evil.example/').get_data(as_text=True)
        self.assertNotIn('evil.example', html)

    def test_no_similar_titles_says_so(self):
        with self.similar([]):
            html = self.client.get('/api/similar/tm10').get_data(as_text=True)
        self.assertNotIn('More like this', html); self.assertIn('No similar titles found', html)

    def test_similar_titles_wait_behind_a_toggle_by_the_cast(self):
        credits = {'cast': [], 'directors': [], 'writers': [], 'writers_status': 'ok', 'is_series': False, 'imdb_id': ''}
        with patch.object(people, 'title_credits', return_value=credits):
            html = self.client.get('/api/credits/tm10').get_data(as_text=True)
        toggle = html[html.index('class="more-cast extras"'):]
        self.assertIn('Similar titles and other fun', toggle)
        self.assertIn('data-similar-pending="tm10"', toggle)
        with patch.object(module, 'fetch_offers', return_value={}), patch.object(module, '_original_language', return_value=None):
            page = self.client.get('/?action=availability&selected_node_id=tm10&selected_title=The+Matrix').get_data(as_text=True)
        self.assertNotIn('data-similar-pending', page)  # No strip at the bottom any more.


class SuggestTest(unittest.TestCase):
    def setUp(self):
        module.app.config.update(TESTING=True, SECRET_KEY='test-session-secret')
        self.client = module.app.test_client()
        module._SUGGESTIONS.clear()
        patch.object(module, 'APP_PASSWORD', '').start()
        self.addCleanup(patch.stopall); self.addCleanup(module._SUGGESTIONS.clear)

    def entry(self, entry_id, name, kind='MOVIE'):
        return NS(entry_id=entry_id, object_id=1, title=name, release_year=1999, object_type=kind,
                  poster='https://images.justwatch.com/poster/1/s718/x.jpg', short_description=' Text ', offers=[])

    def test_suggestions_are_short_and_cached(self):
        with patch.object(module, 'search', return_value=[self.entry('tm10', 'The Matrix'), self.entry('ts1', 'Matrix', 'SHOW')]) as search:
            first = self.client.get('/api/suggest?q=matr').get_json()['titles']
            self.client.get('/api/suggest?q=MATR')
        self.assertEqual(search.call_count, 1)
        self.assertEqual(search.call_args.kwargs['count'], 6)
        self.assertEqual(first[0], {'node_id': 'tm10', 'title': 'The Matrix', 'year': 1999, 'type': 'MOVIE',
                                    'poster': 'https://images.justwatch.com/poster/1/s718/x.jpg', 'description': 'Text'})
        self.assertEqual(first[1]['type'], 'SHOW')

    def test_one_letter_or_failure_gives_nothing(self):
        with patch.object(module, 'search') as search:
            self.assertEqual(self.client.get('/api/suggest?q=m').get_json()['titles'], [])
        search.assert_not_called()
        with patch.object(module, 'search', side_effect=module.JustWatchHttpError('down')):
            response = self.client.get('/api/suggest?q=matrix')
        self.assertEqual(response.status_code, 503); self.assertEqual(response.get_json()['titles'], [])

    def test_search_box_is_a_combobox(self):
        html = self.client.get('/').get_data(as_text=True)
        self.assertIn('role="combobox"', html); self.assertIn('id="suggestions"', html)


if __name__ == '__main__':
    unittest.main()
