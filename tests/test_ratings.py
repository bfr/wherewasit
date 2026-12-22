import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
import app as module


def entry(node='tm10', imdb=8.7, tomatoes=83, imdb_id='tt0133093'):
    return NS(entry_id=node, object_id=int(node[2:]), title='The Matrix', release_year=1999,
              object_type='MOVIE', url='https://justwatch.com/us/movie/the-matrix',
              short_description='', poster='', imdb_id=imdb_id,
              scoring=NS(imdb_score=imdb, imdb_votes=2301590, tomatometer=tomatoes))


class RatingsTest(unittest.TestCase):
    def setUp(self):
        module.app.config.update(TESTING=True, SECRET_KEY='test-session-secret')
        self.client = module.app.test_client()
        module._RATINGS_CACHE.clear()
        patch.object(module, 'APP_PASSWORD', '').start()
        self.details = patch.object(module, 'details', return_value=entry()).start()
        self.addCleanup(patch.stopall)
        self.addCleanup(module._RATINGS_CACHE.clear)

    def test_selected_title_scores_and_links(self):
        response = self.client.get('/api/ratings/tm10')
        html = response.get_data(as_text=True)
        self.assertIn('8.7', html)
        self.assertIn('83%', html)
        self.assertIn('2,301,590 votes', html)
        self.assertIn('https://www.imdb.com/title/tt0133093/', html)
        self.assertNotIn('Ratings via', html)  # Sources are listed once, in the footer.
        self.assertIn('critics', html)
        self.assertEqual(response.headers['Cache-Control'], 'no-store')
        self.details.assert_called_once_with('tm10',country='US',language='en')

    def test_age_rating_and_parents_guide_link(self):
        data = entry(); data.age_certification = 'R'; self.details.return_value = data
        html = self.client.get('/api/ratings/tm10').get_data(as_text=True)
        self.assertIn('<strong>R</strong>', html); self.assertIn('<small>US</small>', html)
        self.assertIn('https://www.imdb.com/title/tt0133093/parentalguide/', html)
        module._RATINGS_CACHE.clear(); data.age_certification = '<b>R</b>'
        html = self.client.get('/api/ratings/tm10').get_data(as_text=True)
        self.assertNotIn('&lt;b&gt;', html); self.assertIn('Not rated', html)  # Anything odd is dropped.

    def test_series_uses_exact_node_identifier(self):
        self.details.return_value = entry('ts57850', imdb=8.1, tomatoes=84, imdb_id='tt2452242')
        html = self.client.get('/api/ratings/ts57850').get_data(as_text=True)
        self.assertIn('84%', html)
        self.assertIn('tt2452242', html)
        self.details.assert_called_once_with('ts57850',country='US',language='en')

    def test_wrong_title_identity_is_rejected(self):
        self.details.return_value = entry('tm11')
        html = self.client.get('/api/ratings/tm10').get_data(as_text=True)
        self.assertNotIn('8.7', html)
        self.assertIn('temporarily unavailable', html)

    def test_missing_ratings_are_not_shown_as_zero(self):
        self.details.return_value = entry(imdb=None, tomatoes=None)
        html = self.client.get('/api/ratings/tm10').get_data(as_text=True)
        self.assertEqual(html.count('Not available'), 2)
        self.assertNotIn('0%', html)
        self.assertNotIn('0.0', html)

    def test_genuine_zero_percent_critic_score_is_preserved(self):
        self.details.return_value = entry(imdb=0, tomatoes=0)
        html = self.client.get('/api/ratings/tm10').get_data(as_text=True)
        self.assertIn('<strong>0%</strong>', html)
        self.assertIn('Not available', html)

    def test_invalid_values_and_unsafe_links_are_ignored(self):
        data = entry(imdb=float('nan'), tomatoes=101, imdb_id='javascript:alert(1)')
        data.url = 'https://justwatch.com.evil.example/title'
        self.details.return_value = data
        html = self.client.get('/api/ratings/tm10').get_data(as_text=True)
        self.assertEqual(html.count('Not available'), 2)
        self.assertNotIn('href=', html)

    def test_repeated_ratings_requests_use_cache(self):
        self.client.get('/api/ratings/tm10')
        self.client.get('/api/ratings/tm10')
        self.assertEqual(self.details.call_count, 1)

    def test_expired_scores_are_refreshed(self):
        module._RATINGS_CACHE['tm10'] = (0, module._ratings_from_entry(entry(imdb=7)))
        html = self.client.get('/api/ratings/tm10').get_data(as_text=True)
        self.assertIn('8.7', html)
        self.assertEqual(self.details.call_count,1)

    def test_provider_failure_has_short_negative_cache(self):
        self.details.side_effect = module.JustWatchHttpError('timeout')
        for _ in range(2):
            response = self.client.get('/api/ratings/tm10')
            self.assertEqual(response.status_code, 200)
            self.assertIn('temporarily unavailable',response.get_data(as_text=True))
        self.assertEqual(self.details.call_count,1)

    def test_search_populates_scores_without_another_provider_request(self):
        rows = module.search_result_rows([entry()])
        self.assertEqual(rows[0]['entry_id'],'tm10')
        self.client.get('/api/ratings/tm10')
        self.details.assert_not_called()

    def test_availability_renders_before_cold_ratings_lookup(self):
        with patch.object(module,'fetch_offers',return_value={}), patch.object(module,'_provider_data_for_country',return_value={}),patch.object(module,'_original_language',return_value=None):
            response = self.client.get('/?action=availability&selected_node_id=tm10')
        self.assertEqual(response.status_code,200)
        self.assertIn('data-ratings-pending="tm10"',response.get_data(as_text=True))
        self.details.assert_not_called()

    def test_invalid_identifiers_do_not_trigger_provider(self):
        self.assertEqual(self.client.get('/api/ratings/invalid').status_code,400)
        self.details.assert_not_called()

    def test_cache_size_is_bounded(self):
        for i in range(260):
            module._cache_ratings('tm'+str(i),{})
        self.assertEqual(len(module._RATINGS_CACHE),256)
        self.assertNotIn('tm0',module._RATINGS_CACHE)


if __name__ == '__main__':
    unittest.main()
