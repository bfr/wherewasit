import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
from werkzeug.datastructures import MultiDict
import app as module


def offer(service, kind='FLATRATE', audio=('EN',), subs=('FI',)):
    return NS(package=NS(name=service, short_name='', technical_name='', icon=''),
              monetization_type=kind, audio_languages=list(audio), subtitle_languages=list(subs),
              price_string='', presentation_type='')


class FiltersTest(unittest.TestCase):
    def setUp(self):
        self.app = module.app
        self.app.config.update(TESTING=True, SECRET_KEY='test-session-secret')
        self.client = self.app.test_client()
        self.offers = {'FI': [offer('Netflix'), offer('Rental', 'RENT'),
                              offer('Split languages', audio=('EN',), subs=('DE',)),
                              offer('Split languages', audio=('DE',), subs=('FI',))],
                       'US': [offer('Disney+', subs=('EN',))]}
        self.fetch = patch.object(module, 'fetch_offers', return_value=self.offers).start()
        patch.object(module, '_provider_data_for_country', return_value={'Netflix':'','Disney+':''}).start()
        patch.object(module, 'APP_PASSWORD', '').start()
        self.addCleanup(patch.stopall)

    def context(self, pairs=(), preferences=None):
        params = MultiDict([('selected_node_id','tm10'), *pairs])
        with self.app.test_request_context('/'):
            if preferences is not None: module.session['preferences'] = preferences
            context = {'language':'en','title_query':'Test'}
            module.apply_availability_request(context, params)
            return context

    def test_explicit_empty_watch_options_matches_nothing(self):
        c = self.context([('filters_applied','1')])
        self.assertEqual(c['availability'], {})
        self.assertEqual(c['total_country_count'], 0)
        self.assertIsNone(c['finland_summary'])

    def test_default_watch_options_include_every_type(self):
        c = self.context()
        self.assertIn('Rental', c['availability'])

    def test_subscription_and_language_filters_apply_to_same_offer(self):
        c = self.context([('filters_applied','1'),('monetizations','FLATRATE'),
                          ('audio_only','1'),('subtitles_only','1'),
                          ('audio_languages','EN'),('subtitle_languages','FI')])
        self.assertEqual(list(c['availability']), ['Netflix'])
        self.assertEqual(c['total_country_count'], 1)
        self.assertEqual([s['name'] for s in c['finland_summary']['services']], ['Netflix'])

    def test_saved_defaults_prioritize_without_excluding_other_languages(self):
        prefs = {'audio':['EN'],'subtitles':['FI'],'services':[], 'country':'FI'}
        c = self.context(preferences=prefs)
        self.assertIn('Disney+', c['availability'])
        self.assertIn('Split languages', c['availability'])
        ordered = list(c['availability'])
        self.assertLess(ordered.index('Netflix'), ordered.index('Split languages'))
        self.assertTrue(c['availability']['Netflix']['preferred_language_match'])
        self.assertFalse(c['availability']['Split languages']['preferred_language_match'])
        self.assertEqual(c['selected_audio_languages'], ['EN'])

    def test_show_everything_can_temporarily_override_defaults(self):
        c = self.context([('filters_applied','1'),('monetizations','FLATRATE')],
                         {'audio':['EN'],'subtitles':['FI'],'services':['Disney+']})
        self.assertEqual(next(iter(c['availability'])), 'Disney+')
        self.assertIn('Netflix', c['availability'])
        self.assertEqual(c['selected_subtitle_languages'], [])

    def test_multiple_languages_use_or(self):
        c = self.context([('filters_applied','1'),('monetizations','FLATRATE'),
                          ('subtitles_only','1'),
                          ('subtitle_languages','FI'),('subtitle_languages','EN')])
        self.assertIn('Netflix', c['availability'])
        self.assertIn('Disney+', c['availability'])

    def test_language_selection_without_restriction_only_prioritizes(self):
        c = self.context([('subtitle_languages','FI')])
        self.assertIn('Rental', c['availability'])
        self.assertIn('Disney+', c['availability'])

    def test_only_owned_without_subscriptions_matches_nothing(self):
        c = self.context([('filters_applied','1'),('monetizations','FLATRATE'),('only_owned','1')])
        self.assertEqual(c['availability'], {})

    def test_owned_services_prioritized_without_hiding_alternatives(self):
        c = self.context(preferences={'services':['Disney+']})
        self.assertEqual(next(iter(c['availability'])), 'Disney+')
        self.assertIn('Netflix', c['availability'])

    def test_only_owned_intersects_temporary_service_selection(self):
        c = self.context([('filters_applied','1'),('monetizations','FLATRATE'),
                          ('only_owned','1'),('services_only','1'),('services','Netflix')], {'services':['Disney+']})
        self.assertEqual(c['availability'], {})

    def test_unknown_languages_do_not_confirm_a_match(self):
        self.offers['FI'].append(offer('Unknown', audio=(), subs=()))
        c = self.context([('subtitles_only','1'),('subtitle_languages','FI')])
        self.assertNotIn('Unknown', c['availability'])

    def test_unknown_language_metadata_remains_visible_without_restriction(self):
        self.offers['FI'].append(offer('Unknown', audio=(), subs=()))
        c = self.context(preferences={'audio':['EN'],'subtitles':['FI']})
        self.assertIn('Unknown', c['availability'])

    def test_subtitle_only_restriction_keeps_other_original_audio(self):
        self.offers['FI'].append(offer('Original Japanese', audio=('JA',), subs=('FI',)))
        c = self.context([('subtitle_languages','FI'),('audio_languages','EN'),('subtitles_only','1')])
        self.assertIn('Original Japanese', c['availability'])
        c = self.context([('subtitle_languages','FI'),('audio_languages','EN'),('subtitles_only','1'),('audio_only','1')])
        self.assertNotIn('Original Japanese', c['availability'])

    def test_strict_languages_with_no_selection_gives_empty_results(self):
        c = self.context([('audio_only','1')])
        self.assertEqual(c['availability'], {})

    def test_temporary_service_preferences_do_not_hide_alternatives(self):
        c = self.context([('services','Disney+')])
        self.assertEqual(next(iter(c['availability'])), 'Disney+')
        self.assertIn('Netflix', c['availability'])
        c = self.context([('services','Disney+'),('services_only','1')])
        self.assertEqual(list(c['availability']), ['Disney+'])

    def test_preferred_language_options_listed_first(self):
        c = self.context(preferences={'audio':['PL'],'subtitles':['DE']})
        self.assertEqual(c['audio_language_options'][0], 'PL')
        self.assertEqual(c['subtitle_language_options'][0], 'DE')

    def test_preferences_persist_in_session_and_not_changed_by_search(self):
        prefs = {'country':'FI','audio':['EN'],'subtitles':['FI','EN'],'services':['Netflix']}
        self.assertEqual(self.client.post('/preferences',json=prefs).status_code,200)
        r = self.client.get('/?action=availability&selected_node_id=tm10&filters_applied=1&monetizations=RENT')
        self.assertEqual(r.status_code,200)
        with self.client.session_transaction() as session:
            self.assertEqual(session['preferences'], prefs)
        html = self.client.get('/?action=availability&selected_node_id=tm10').get_data(as_text=True)
        self.assertIn('My service', html)
        self.assertIn('English', html)
        self.assertIn('Finnish', html)

    def test_invalid_preferences_rejected(self):
        self.assertEqual(self.client.post('/preferences',json={'country':'XX'}).status_code,400)
        self.assertEqual(self.client.post('/preferences',json={'country':'FI','audio':'EN'}).status_code,400)
        self.assertEqual(self.client.post('/preferences',json={'country':'FI'},headers={'Origin':'https://other.example'}).status_code,400)
        self.assertEqual(self.client.post('/preferences',data={'country':'FI'}).status_code,400)

    def test_logout_preserves_preferences(self):
        prefs = {'country':'FI','audio':['EN'],'subtitles':['FI'],'services':['Netflix']}
        self.client.post('/preferences',json=prefs)
        with self.client.session_transaction() as session:
            session['authenticated'] = True
        self.client.post('/logout')
        with self.client.session_transaction() as session:
            self.assertEqual(session['preferences'], prefs)
            self.assertNotIn('authenticated', session)

    def test_https_origin_works_behind_tls_terminating_proxy(self):
        response = self.client.post('/preferences', json={'country':'FI'},
                                    headers={'Origin':'https://localhost'})
        self.assertEqual(response.status_code, 200)

    def test_catalog_country_validation(self):
        self.assertEqual(self.client.get('/api/services?country=XX').status_code,400)
        self.assertEqual(self.client.get('/api/services?country=FI').json['services'], ['Disney+', 'Netflix'])


if __name__ == '__main__':
    unittest.main()
