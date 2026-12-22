import unittest
from unittest.mock import patch, MagicMock
import app as module
import people
import store


def reply(data):
    r = MagicMock(); r.json.return_value = data; r.raise_for_status.return_value = None; return r


SEARCH = {'query': {'search': [{'title': 'Q141981232'}, {'title': 'Q43416'}, {'title': 'Q299282'}]}}
ENTITIES = {'entities': {
    'Q141981232': {'labels': {'en': {'value': 'Keanu Azman'}}, 'descriptions': {'en': {'value': 'radio presenter'}}, 'sitelinks': {'a': 1},
                   'claims': {'P106': [{'mainsnak': {'datavalue': {'value': {'id': 'Q33999'}}}}]}},
    'Q43416': {'labels': {'en': {'value': 'Keanu Reeves'}}, 'descriptions': {'en': {'value': 'Canadian actor'}},
               'sitelinks': {str(i): 1 for i in range(90)}, 'claims': {'P106': [{'mainsnak': {'datavalue': {'value': {'id': 'Q10800557'}}}}]}},
    'Q299282': {'labels': {'en': {'value': 'Keanu Director'}}, 'descriptions': {}, 'sitelinks': {'a': 1, 'b': 1},
                'claims': {'P106': [{'mainsnak': {'datavalue': {'value': {'id': 'Q2526255'}}}}]}},
}}


class PeopleSearchTest(unittest.TestCase):
    def setUp(self):
        module.app.config.update(TESTING=True, SECRET_KEY='test-session-secret')
        self.client = module.app.test_client()
        people._CACHE.clear()
        patch.object(module, 'APP_PASSWORD', '').start()
        self.get = patch.object(people.httpx, 'get', side_effect=lambda url, params=None, **k: reply(SEARCH if params.get('list') else ENTITIES)).start()
        self.db = patch.object(store, 'search_people', return_value=[]).start()
        self.addCleanup(patch.stopall); self.addCleanup(people._CACHE.clear)

    def test_wikidata_people_best_known_first_with_roles(self):
        found = people.search_people('keanu')
        self.assertEqual([p['name'] for p in found], ['Keanu Reeves', 'Keanu Director', 'Keanu Azman'])
        ENTITIES['entities']['Q141981232']['labels']['en']['value'] = 'Carl Rinsch'; people._CACHE.clear()
        self.assertNotIn('Carl Rinsch', [p['name'] for p in people.search_people('keanu')])  # Matched other text only.
        ENTITIES['entities']['Q141981232']['labels']['en']['value'] = 'Keanu Azman'
        self.assertEqual(found[1]['role'], 'DIRECTOR'); self.assertEqual(found[0]['role'], 'ACTOR')
        query = self.get.call_args_list[0].kwargs['params']['srsearch']
        self.assertTrue(query.startswith('keanu* haswbstatement:P106=Q33999|'))

    def test_people_seen_here_come_first_without_duplicates(self):
        self.db.return_value = [{'id': '3036', 'name': 'Keanu Reeves', 'role': 'ACTOR', 'titles': 3}]
        found = people.search_people('keanu')
        self.assertEqual((found[0]['source'], found[0]['id'], found[0]['description']), ('justwatch', '3036', '3 titles seen here'))
        self.assertEqual([p['name'] for p in found].count('Keanu Reeves'), 1)

    def test_wikidata_trouble_keeps_people_seen_here(self):
        self.get.side_effect = people.httpx.ConnectError('down')
        self.db.return_value = [{'id': '3036', 'name': 'Keanu Reeves', 'role': 'ACTOR', 'titles': 1}]
        self.assertEqual([p['name'] for p in people.search_people('keanu')], ['Keanu Reeves'])
        self.assertEqual(people.search_people('k'), [])  # Too short.

    def test_endpoint_links_to_person_pages(self):
        data = self.client.get('/api/suggest-people?q=keanu').get_json()['people']
        self.assertEqual(data[0]['name'], 'Keanu Reeves')
        self.assertIn('/people/wikidata/Q43416?', data[0]['url']); self.assertIn('role=ACTOR', data[0]['url'])
        self.assertEqual(set(data[0]), {'name', 'role', 'description', 'url'})

    def test_wikidata_filmography_for_actors_uses_cast_and_voice(self):
        with patch.object(people, '_sparql', return_value=[]) as sparql:
            people.person_titles('Q43416', 'wikidata', 'ACTOR')
        self.assertIn('wdt:P161|wdt:P725 wd:Q43416', sparql.call_args.args[0])
        with self.assertRaises(ValueError): people.person_titles('Q43416', 'wikidata', 'PRODUCER')
        row = {'imdbId': {'value': 'tt0111257'}, 'workLabel': {'value': 'Speed'}, 'released': {'value': '1994'}, 'kind': {'value': 'x/Q11424'}}
        people._CACHE.clear()
        unnamed = {**row, 'imdbId': {'value': 'tt7654321'}, 'workLabel': {'value': 'Q113641997'}}
        with patch.object(people, '_sparql', return_value=[row, unnamed]):
            self.assertEqual([t['title'] for t in people.person_titles('Q43416', 'wikidata', 'ACTOR')['titles']], ['Speed'])  # Opened from search.
            self.assertEqual(people.person_titles('Q43416', 'wikidata', 'ACTOR', exclude='tt0111257')['titles'], [])


if __name__ == '__main__':
    unittest.main()
