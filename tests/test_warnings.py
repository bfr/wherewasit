import os
import time
import unittest
from unittest.mock import patch, MagicMock
import app as module
import people


def stat(topic, name, yes, no, levels=None, counts=None):
    return {'topicId': topic, 'topicName': name, 'yesSum': yes, 'noSum': no,
            'severity': {'levels': levels, 'counts': counts} if levels else None}


ITEM = {'id': 12006, 'topicItemStats': [
    stat(153, 'a dog dies', 4, 59),
    stat(188, "there's blood/gore", 46, 0, ['Minor', 'Depicted', 'Excessive'], [0, 1, 5]),
    stat(197, 'there is sexual content', 2, 29),
    stat(279, 'there are nude scenes', 11, 1),
    stat(161, 'there are jump scares', 10, 9),
    stat(155, 'there are spiders', 47, 9),
    stat(156, 'someone vomits', 78, 0),
    stat(157, 'a clown appears', 1, 1),  # Too few votes to say.
]}
TOPICS = [{'id': 155, 'name': 'there are spiders', 'question': 'Are there spiders', 'category': 'Animal', 'keywords': 'arachnid'},
          {'id': 157, 'name': 'a clown appears', 'question': 'Is there a clown', 'category': 'Phobia', 'keywords': ''}]


def fake_dtdd(path, params=None):
    if path == '/items':
        return [{'id': 12006, 'imdbId': params['imdb']}] if params['imdb'] == 'tt0133093' else []
    return ITEM


class WarningsTest(unittest.TestCase):
    def setUp(self):
        module.app.config.update(TESTING=True, SECRET_KEY='test-session-secret')
        self.client = module.app.test_client()
        people._CACHE.clear(); people._DTDD_PAUSE['until'] = 0
        patch.object(module, 'APP_PASSWORD', '').start()
        patch.dict(os.environ, {'DTDD_API_KEY': 'test-key'}).start()
        self.ids = patch.object(people, '_title_ids', return_value={'countries': [], 'imdb_id': 'tt0133093'}).start()
        self.dtdd = patch.object(people, '_dtdd', side_effect=fake_dtdd).start()
        patch.object(people, 'warning_topics', return_value=TOPICS).start()
        self.addCleanup(patch.stopall); self.addCleanup(people._CACHE.clear)

    def test_verdicts_need_votes_and_pick_the_common_severity(self):
        self.assertIsNone(people._verdict(stat(1, 'x', 1, 1)))
        self.assertEqual(people._verdict(stat(1, 'x', 46, 0, ['Minor', 'Depicted', 'Excessive'], [0, 1, 5]))['level'], 'Excessive')
        self.assertEqual(people._verdict(stat(1, 'x', 10, 9))['answer'], 'Mixed')
        self.assertEqual(people._verdict(stat(1, 'x', 4, 59, ['a'], [3]))['level'], '')  # No level on a "No".

    def test_groups_picks_and_others(self):
        w = people.content_warnings('tm10', [155, 157])
        groups = {g['label']: g['answer'] for g in w['groups']}
        self.assertEqual(groups, {'Sex & nudity': 'Yes', 'Violence': 'Yes', 'Jump scares': 'Mixed', 'Does the dog die': 'No'})
        self.assertEqual([(m['question'], m['answer']) for m in w['mine']], [('Are there spiders', 'Yes'), ('Is there a clown', '')])
        self.assertEqual([o['name'] for o in w['others']], ['someone vomits'])  # Picks are not repeated.
        self.assertEqual(w['url'], 'https://www.doesthedogdie.com/media/12006')
        people.content_warnings('tm10', [])
        self.assertEqual(self.dtdd.call_count, 2)  # Votes are cached; picks are applied per request.

    def test_off_without_key_and_unlisted_titles(self):
        with patch.dict(os.environ, {'DTDD_API_KEY': ''}):
            self.assertIsNone(people.content_warnings('tm10'))
            self.assertNotIn('content-warnings', self.credits_html())
        self.ids.return_value = {'countries': [], 'imdb_id': 'tt9999999'}
        self.assertEqual(people.content_warnings('tm10'), {'found': False})
        self.assertIn('no entry for this title', self.client.get('/api/warnings/tm10').get_data(as_text=True))

    def credits_html(self):
        credits = {'cast': [], 'directors': [], 'writers': [], 'writers_status': 'ok', 'is_series': False, 'imdb_id': ''}
        with patch.object(people, 'title_credits', return_value=credits):
            return self.client.get('/api/credits/tm10').get_data(as_text=True)

    def test_toggle_waits_behind_its_own_tap_and_page_credits_the_source(self):
        html = self.credits_html()
        self.assertIn('class="more-cast content-warnings"', html); self.assertIn('data-warnings-pending="tm10"', html)
        self.client.post('/preferences', json={'country': 'FI', 'audio': [], 'subtitles': [], 'services': [], 'warnings': [155]})
        page = self.client.get('/api/warnings/tm10').get_data(as_text=True)
        self.assertIn('Your warnings', page); self.assertIn('Are there spiders', page)
        self.assertIn('Powered by DoesTheDogDie.com', page); self.assertIn('href="https://www.doesthedogdie.com/media/12006"', page)
        self.assertEqual(self.client.get('/api/warnings/bad').status_code, 400)

    def test_failures_are_quiet_503(self):
        self.dtdd.side_effect = people.httpx.ConnectError('down')
        self.assertEqual(self.client.get('/api/warnings/tm10').status_code, 503)

    def test_preferences_keep_valid_topic_ids_only(self):
        ok = self.client.post('/preferences', json={'country': 'FI', 'warnings': [155, 155, 157]})
        self.assertEqual(ok.get_json()['preferences']['warnings'], [155, 157])
        for bad in (['155'], [True], [0], list(range(1, 102)), 'x'):
            self.assertEqual(self.client.post('/preferences', json={'country': 'FI', 'warnings': bad}).status_code, 400, bad)
        self.assertNotIn('warnings', self.client.post('/preferences', json={'country': 'FI'}).get_json()['preferences'])

    def test_picker_lists_topics(self):
        self.assertEqual(self.client.get('/api/warning-topics').get_json()['topics'], TOPICS)
        page = self.client.get('/').get_data(as_text=True)
        self.assertIn('id="warning-search"', page)


class QuotaTest(unittest.TestCase):
    def setUp(self):
        people._DTDD_PAUSE['until'] = 0
        patch.dict(os.environ, {'DTDD_API_KEY': 'test-key'}).start()
        self.get = patch.object(people.httpx, 'get').start()
        self.addCleanup(patch.stopall); self.addCleanup(lambda: people._DTDD_PAUSE.update(until=0))

    def reply(self, status=200, remaining='4000', retry=None):
        response = MagicMock(status_code=status, headers={'X-RateLimit-Remaining-Month': remaining, **({'Retry-After': retry} if retry else {})})
        response.json.return_value = []
        response.raise_for_status.side_effect = None if status == 200 else people.httpx.HTTPStatusError('x', request=None, response=None)
        return response

    def test_key_header_and_low_quota_pause(self):
        self.get.return_value = self.reply(remaining='50')
        self.assertEqual(people._dtdd('/items', {'imdb': 'tt0133093'}), [])
        self.assertEqual(self.get.call_args.kwargs['headers']['X-API-KEY'], 'test-key')
        with self.assertRaises(ValueError): people._dtdd('/items')  # Paused: no request sent.
        self.assertEqual(self.get.call_count, 1)

    def test_rate_limited_pauses_at_least_a_minute(self):
        self.get.return_value = self.reply(status=429, retry='5')
        with self.assertRaises(people.httpx.HTTPStatusError): people._dtdd('/items')
        self.assertGreater(people._DTDD_PAUSE['until'], time.time() + 55)


if __name__ == '__main__':
    unittest.main()
