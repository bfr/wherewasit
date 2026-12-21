import unittest
from datetime import date
from unittest.mock import patch
import httpx
import app as module
import people


def response(status=200, data=None):
    return httpx.Response(status, json=data if data is not None else {}, request=httpx.Request('GET', 'https://api.tvmaze.com/x'))


def episode(season, number, airdate, name='Episode'):
    return {'season': season, 'number': number, 'airdate': airdate, 'name': name}


class EpisodesTest(unittest.TestCase):
    def setUp(self):
        module.app.config.update(TESTING=True, SECRET_KEY='test-session-secret')
        self.client = module.app.test_client()
        people._CACHE.clear()
        patch.object(module, 'APP_PASSWORD', '').start()
        self.ids = patch.object(people, '_title_ids', return_value={'countries': ['US'], 'imdb_id': 'tt11280740'}).start()
        self.addCleanup(patch.stopall); self.addCleanup(people._CACHE.clear)

    def tvmaze(self, show):
        def get(url, params=None, timeout=None, follow_redirects=False):
            return response(data={'id': 44933}) if url.endswith('/lookup/shows') else response(data=show)
        return patch.object(people.httpx, 'get', side_effect=get)

    def test_last_and_next_episode(self):
        show = {'status': 'Running', '_embedded': {'previousepisode': episode(2, 10, '2025-03-21'),
                                                  'nextepisode': episode(3, 1, '2027-01-15', '<b>New</b>')}}
        with self.tvmaze(show) as get:
            result = people.episode_dates('ts1')
            people.episode_dates('ts1')
        self.assertEqual(result['previous'], {'season': 2, 'number': 10, 'name': 'Episode', 'date': '2025-03-21'})
        self.assertEqual(result['next']['date'], '2027-01-15')
        self.assertEqual(get.call_count, 2)  # Lookup and show, then cached.
        self.assertEqual(get.call_args_list[0].kwargs['params'], {'imdb': 'tt11280740'})
        self.assertTrue(get.call_args_list[0].kwargs['follow_redirects'])  # The lookup redirects.

    def test_page_text_counts_days_to_next(self):
        show = {'status': 'Running', '_embedded': {'previousepisode': episode(2, 10, '2025-03-21'),
                                                  'nextepisode': episode(3, 1, '2027-01-15')}}
        with self.tvmaze(show), patch.object(module, 'date', wraps=date) as fake:
            fake.today.return_value = date(2026, 12, 22)
            html = self.client.get('/api/episodes/ts1').get_data(as_text=True)
        self.assertIn('Next S3 E1 · 15 Jan 2027 · in 24 days', html)
        self.assertIn('Last S2 E10 · 21 Mar 2025', html)

    def test_running_without_next_and_ended_with_special(self):
        with self.tvmaze({'status': 'Running', '_embedded': {'previousepisode': episode(2, 10, '2026-03-21')}}), \
             patch.object(module, 'date', wraps=date) as fake:
            fake.today.return_value = date(2026, 12, 22)
            html = self.client.get('/api/episodes/ts1').get_data(as_text=True)
        self.assertIn('Next episode not announced', html); self.assertIn('Last S2 E10 · 21 Mar<', html)  # Same year: no year.
        people._CACHE.clear()
        with self.tvmaze({'status': 'Ended', '_embedded': {'previousepisode': episode(5, None, '2019-10-11')}}):
            html = self.client.get('/api/episodes/ts1').get_data(as_text=True)
        self.assertIn('Ended', html); self.assertIn('Last S5 special · 11 Oct 2019', html)

    def test_unknown_show_or_missing_imdb_shows_nothing(self):
        with patch.object(people.httpx, 'get', return_value=response(404)):
            self.assertIsNone(people.episode_dates('ts1'))
            html = self.client.get('/api/episodes/ts1').get_data(as_text=True)
        self.assertNotIn('Next', html); self.assertNotIn('Last', html)
        self.ids.return_value = {'countries': [], 'imdb_id': ''}
        people._CACHE.clear()
        with patch.object(people.httpx, 'get') as get:
            self.assertIsNone(people.episode_dates('ts2'))
        get.assert_not_called()

    def test_errors_and_films(self):
        with patch.object(people.httpx, 'get', side_effect=httpx.ConnectError('down')):
            self.assertEqual(self.client.get('/api/episodes/ts1').status_code, 503)
        self.assertEqual(self.client.get('/api/episodes/tm10').status_code, 400)  # Films have no episodes.

    def test_only_series_pages_ask_for_episodes(self):
        with patch.object(module, 'fetch_offers', return_value={}), patch.object(module, '_original_language', return_value=None):
            show = self.client.get('/?action=availability&selected_node_id=ts1&selected_title=X&selected_object_type=SHOW').get_data(as_text=True)
            film = self.client.get('/?action=availability&selected_node_id=tm1&selected_title=X&selected_object_type=MOVIE').get_data(as_text=True)
        self.assertIn('data-episodes-pending="ts1"', show); self.assertNotIn('data-episodes-pending', film)


if __name__ == '__main__':
    unittest.main()
