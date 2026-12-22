import unittest
from types import SimpleNamespace as NS
from unittest.mock import patch
import httpx
import app as module
import people


def credit(person='3036', name='Keanu Reeves', role='ACTOR', character='Neo'):
    return {'personId':int(person),'name':name,'role':role,'characterName':character}


def title(node='tm10', name='The Matrix', credits=None):
    return {'id':node,'objectType':'SHOW' if node.startswith('ts') else 'MOVIE','content':{
        'title':name,'originalReleaseYear':1999,'shortDescription':'Example','posterUrl':'/poster/123/s718/example.jpg',
        'externalIds':{'imdbId':'tt0133093'},'credits':credits if credits is not None else [credit()]}}


class PeopleTest(unittest.TestCase):
    def setUp(self):
        module.app.config.update(TESTING=True,SECRET_KEY='test-session-secret')
        self.client=module.app.test_client()
        people._CACHE.clear();module._resolve_imdb.cache_clear()
        patch.object(module,'APP_PASSWORD','').start()
        self.graph=patch.object(people,'_graphql',return_value={'node':title(credits=[credit(),credit(),credit('5216','Lana Wachowski','DIRECTOR','')])}).start()
        self.wiki=patch.object(people,'_sparql',return_value=[{'person':{'value':'http://www.wikidata.org/entity/Q195719'},'personLabel':{'value':'the Wachowskis'}}]).start()
        self.addCleanup(patch.stopall);self.addCleanup(people._CACHE.clear);self.addCleanup(module._resolve_imdb.cache_clear)

    def test_credit_roles_are_separate_and_duplicates_removed(self):
        result=people.title_credits('tm10')
        self.assertEqual(len(result['cast']),1)
        self.assertEqual(result['cast'][0]['character'],'Neo')
        self.assertEqual(result['directors'][0]['name'],'Lana Wachowski')
        self.assertEqual(result['writers'][0]['id'],'Q195719')
        self.assertEqual(result['writers'][0]['source'],'wikidata')

    def test_writer_failure_does_not_remove_cast_or_directors(self):
        self.wiki.side_effect=httpx.ReadTimeout('timeout')
        result=people.title_credits('tm10')
        self.assertTrue(result['cast']);self.assertTrue(result['directors'])
        self.assertEqual(result['writers_status'],'unavailable')
        self.assertEqual(result['writers'],[])
        self.client.get('/api/credits/tm10')
        self.assertEqual(self.wiki.call_count,1)

    def test_missing_writer_is_not_inferred_from_director(self):
        self.wiki.return_value=[]
        result=people.title_credits('tm10')
        self.assertEqual(result['writers'],[])
        self.assertEqual(result['writers_status'],'not_reported')

    def test_cast_and_director_cache_reused(self):
        people.title_credits('tm10');people.title_credits('tm10')
        self.assertEqual(self.graph.call_count,1);self.assertEqual(self.wiki.call_count,1)

    def test_wrong_title_identity_rejected(self):
        self.graph.return_value={'node':title('tm11')}
        self.assertEqual(self.client.get('/api/credits/tm10').status_code,503)

    def test_filmography_filters_exact_person_and_role_and_excludes_origin(self):
        other=title('tm11','Other',credits=[credit('999','Keanu Reeves'),credit('3036',role='DIRECTOR')])
        match=title('tm12','Related',credits=[credit()])
        self.graph.return_value={'popularTitles':{'edges':[{'node':title()},{'node':other},{'node':match},{'node':match}], 'pageInfo':{'hasNextPage':True}}}
        data=people.person_titles('3036','justwatch','ACTOR',exclude='tm10')
        self.assertEqual([x['node_id'] for x in data['titles']],['tm12'])
        self.assertEqual(data['name'],'Keanu Reeves');self.assertTrue(data['has_next'])
        self.assertEqual(data['titles'][0]['poster'],'https://images.justwatch.com/poster/123/s718/example.jpg')

    def test_invalid_people_and_pages_rejected_without_provider(self):
        for path in ['/people/justwatch/evil','/people/justwatch/3036?role=BOGUS','/people/justwatch/3036?page=-1','/people/justwatch/3036?page=21','/people/unknown/3036']:
            self.assertEqual(self.client.get(path).status_code,400)
        self.graph.assert_not_called()

    def test_api_escapes_person_names_and_preserves_return_link(self):
        self.graph.return_value={'node':title(credits=[credit(name='<script>bad</script>')])}
        r=self.client.get('/api/credits/tm10?return_to=/?action=availability%26selected_node_id=tm10%26audio_only=1')
        html=r.get_data(as_text=True)
        self.assertNotIn('<script>bad</script>',html);self.assertIn('&lt;script&gt;',html)
        self.assertIn('audio_only',html);self.assertEqual(r.headers['Cache-Control'],'no-store')

    def test_external_return_urls_are_discarded(self):
        self.graph.return_value={'popularTitles':{'edges':[],'pageInfo':{'hasNextPage':False}}}
        r=self.client.get('/people/justwatch/3036?return_to=https://evil.example')
        self.assertNotIn('href="https://evil.example',r.get_data(as_text=True))

    def test_credits_load_after_availability(self):
        with patch.object(module,'fetch_offers',return_value={}),patch.object(module,'_provider_data_for_country',return_value={}),patch.object(module,'_original_language',return_value=None):
            r=self.client.get('/?action=availability&selected_node_id=tm10')
        self.assertEqual(r.status_code,200)
        self.assertIn('data-credits-pending="tm10"',r.get_data(as_text=True))
        self.graph.assert_not_called();self.wiki.assert_not_called()

    def test_exact_imdb_resolution_never_selects_another_remake(self):
        wrong=NS(imdb_id='tt1111111',object_type='MOVIE')
        right=NS(imdb_id='tt0133093',object_type='MOVIE',entry_id='tm10',title='The Matrix',short_description='',poster='',scoring=None,url='')
        with patch.object(module,'search',return_value=[wrong,right]):
            r=self.client.get('/resolve/tt0133093?title=The+Matrix&type=MOVIE&back=/people/justwatch/3036')
        self.assertEqual(r.status_code,302)
        self.assertIn('selected_node_id=tm10',r.location);self.assertIn('back=',r.location)

    def test_unmatched_imdb_resolution_has_no_fuzzy_fallback(self):
        with patch.object(module,'search',return_value=[NS(imdb_id='tt1111111',object_type='MOVIE')]):
            r=self.client.get('/resolve/tt0133093?title=The+Matrix&type=MOVIE')
        self.assertEqual(r.status_code,404)
        self.assertIn('No different title was selected',r.get_data(as_text=True))

    def test_known_for_link_resolves_exact_series_identity_and_keeps_back_link(self):
        wrong=NS(imdb_id='tt1111111',object_type='MOVIE')
        right=NS(imdb_id='tt0133093',object_type='SHOW',entry_id='ts10',title='Known show',short_description='',poster='',scoring=None,url='')
        with patch.object(module,'search',return_value=[wrong,right]):
            response=self.client.get('/resolve/tt0133093?title=Known+show&type=ANY&back=/?selected_node_id=tm10')
        self.assertEqual(response.status_code,302)
        self.assertIn('selected_node_id=ts10',response.location)
        self.assertIn('selected_object_type=SHOW',response.location)
        self.assertIn('back=',response.location)

    def test_best_role_prefers_the_title_character_and_skips_generic(self):
        self.assertEqual(people._best_role(['Harold SquarePants','SpongeBob SquarePants','Gary'],'SpongeBob SquarePants'),'SpongeBob SquarePants')
        self.assertEqual(people._best_role(['additional voices','Q123',''],'Tangled'),'')
        self.assertEqual(people._best_role(['Neo'],'The Matrix'),'Neo')

    def test_known_roles_match_pairs_and_ignore_others(self):
        self.wiki.return_value=[
            {'person':{'value':'http://www.wikidata.org/entity/Q43416'},'knownImdb':{'value':'tt0111257'},'roleLabel':{'value':'Jack Traven'}},
            {'person':{'value':'http://www.wikidata.org/entity/Q43416'},'knownImdb':{'value':'tt0111257'},'roleText':{'value':'additional voices'}},
            {'person':{'value':'http://www.wikidata.org/entity/Q1'},'knownImdb':{'value':'tt0000001'},'roleLabel':{'value':'Stranger'}}]
        roles=people._known_roles({('Q43416','tt0111257'):'Speed'})
        self.assertEqual(roles,{('Q43416','tt0111257'):'Jack Traven'})
        query=self.wiki.call_args.args[0]
        self.assertIn('(wd:Q43416 "tt0111257")',query); self.assertIn('pq:P453',query); self.assertIn('pq:P4633',query)
        self.assertEqual(people._known_roles({}),{})

    def test_animated_titles_find_voice_actors(self):
        self.wiki.return_value=[]
        people.cast_details('tm10')
        self.assertIn('wdt:P161|wdt:P725 ?person',self.wiki.call_args_list[-1].args[0])

    def test_wikidata_retries_once_after_a_brief_failure(self):
        patch.stopall(); patch.object(module,'APP_PASSWORD','').start()  # Use the real _sparql here.
        ok=httpx.Response(200,json={'results':{'bindings':[{'x':{'value':'1'}}]}},request=httpx.Request('GET',people.WIKI_URL))
        busy=httpx.Response(429,headers={'Retry-After':'30'},request=httpx.Request('GET',people.WIKI_URL))
        with patch.object(people.httpx,'get',side_effect=[busy,ok]) as get, patch.object(people.time,'sleep') as sleep:
            self.assertEqual(people._sparql('Q'),[{'x':{'value':'1'}}])
        self.assertEqual(get.call_count,2); sleep.assert_called_once_with(2)  # Waits at most 2 seconds.
        with patch.object(people.httpx,'get',side_effect=[httpx.ReadTimeout('slow'),ok]), patch.object(people.time,'sleep'):
            self.assertEqual(len(people._sparql('Q')),1)
        with patch.object(people.httpx,'get',side_effect=[busy,busy]), patch.object(people.time,'sleep'):
            with self.assertRaises(httpx.HTTPStatusError): people._sparql('Q')

    def test_face_and_name_both_open_the_actor_page(self):
        self.graph.return_value={'node':title(credits=[credit()])}
        html=self.client.get('/api/credits/tm10').get_data(as_text=True)
        card=html[html.index('data-actor-id="3036"'):]
        face=card[card.index('class="actor-face"'):]; name=card[card.index('class="person-link"'):]
        href=lambda part: part[part.index('href="')+6:part.index('"',part.index('href="')+6)]
        self.assertEqual(href(face),href(name)); self.assertIn('/people/justwatch/3036',href(face))
        self.assertIn('tabindex="-1"',face[:200])  # One stop for keyboard and screen readers: the name.

    def test_long_crew_lists_show_three_then_the_rest_on_demand(self):
        directors=[credit(str(9000+i),f'Director {i}','DIRECTOR','') for i in range(7)]
        self.graph.return_value={'node':title('ts1',credits=[credit()]+directors)}
        html=self.client.get('/api/credits/ts1').get_data(as_text=True)
        line=html[html.index('class="crew-line"'):html.index('</p>',html.index('class="crew-line"'))]
        self.assertIn('Director 2',line);self.assertNotIn('Director 3',line);self.assertIn('+4 more',line)
        self.assertIn('Full crew',html)
        full=html[html.index('class="crew-full"'):]
        self.assertIn('Director 6',full)

    def test_series_credits_labeled_with_episode_caveat(self):
        self.graph.return_value={'node':title('ts57850')}
        html=self.client.get('/api/credits/ts57850').get_data(as_text=True)
        self.assertIn('Series credits may vary by episode',html)


class CastDetailsTest(unittest.TestCase):
    def setUp(self):
        people._CACHE.clear()
        module.app.config.update(TESTING=True,SECRET_KEY='test-session-secret')
        patch.object(module,'APP_PASSWORD','').start()
        self.credits = patch.object(people,'title_credits',return_value={
            'imdb_id':'tt0133093','cast':[{'id':'3036','name':'Keanu Reeves'}]}).start()
        self.wiki = patch.object(people,'_sparql').start()
        self.roles = patch.object(people,'_known_roles',return_value={}).start()  # Roles have their own tests.
        self.original_photos = people._photo_credits
        self.photos = patch.object(people,'_photo_credits',return_value={
            'Keanu.jpg':{'photo':'https://thumb.wikimedia.org/example.jpg','photo_author':'Photographer',
                         'photo_license':'CC BY 4.0','photo_source':'https://commons.wikimedia.org/wiki/File:Keanu.jpg'}}).start()
        self.addCleanup(patch.stopall);self.addCleanup(people._CACHE.clear)

    def row(self, entity='Q43416', name='Keanu Reeves', work='Speed', popularity='60', image='http://commons.wikimedia.org/wiki/Special:FilePath/Keanu.jpg', imdb=None):
        if imdb is None:
            imdb={'Speed':'tt0111257','John Wick':'tt2911666','The Matrix':'tt0133093','Other':'tt1111111','Another':'tt2222222'}.get(work,'tt9999999')
        return {key:{'value':value} for key,value in dict(person='http://www.wikidata.org/entity/'+entity,
            personLabel=name,image=image,knownLabel=work,knownImdb=imdb,popularity=popularity).items()}

    def test_exact_film_identity_and_name_match_rank_notable_works_and_cache(self):
        self.wiki.side_effect=[[self.row()], [self.row(),self.row(work='John Wick',popularity='30')]]
        result=people.cast_details('tm10')
        self.assertEqual(result[0]['known_for'],'Speed')
        self.assertEqual(result[0]['known_for_imdb'],'tt0111257')
        self.assertIn('photo',result[0]);self.assertEqual(result[0]['id'],'3036')
        self.assertIn('tt0133093',self.wiki.call_args_list[0].args[0])
        self.assertIn('wd:Q43416',self.wiki.call_args_list[1].args[0])
        self.assertEqual(people.cast_details('tm10'),result)
        self.assertEqual(self.wiki.call_count,2);self.assertEqual(self.photos.call_count,1)

    def test_ambiguous_names_do_not_attach_someone_elses_photo(self):
        self.wiki.side_effect=[[self.row(),self.row(entity='Q999')], [self.row(),self.row(entity='Q999')]]
        self.assertEqual(people.cast_details('tm10'),[])
        self.photos.assert_not_called()

    def test_unknown_actor_does_not_match_by_partial_name(self):
        self.wiki.side_effect=[[self.row()], [self.row(name='Keanu Reeves Jr.')]]
        self.assertEqual(people.cast_details('tm10'),[])

    def test_missing_notable_work_uses_cast_film_with_most_wikipedia_languages(self):
        self.wiki.side_effect=[[self.row()], [self.row(work='')],
                              [self.row(work='Other',popularity='100'),self.row(work='Another',popularity='2')]]
        self.assertEqual(people.cast_details('tm10')[0]['known_for'],'Other')

    def test_known_role_follows_the_known_for_title(self):
        self.wiki.side_effect=[[self.row()], [self.row(work='Speed',popularity='100',imdb='tt0111257')]]
        self.roles.side_effect=lambda pairs: {key:'Jack Traven' for key in pairs}
        actor=people.cast_details('tm10')[0]
        self.assertEqual((actor['known_for'],actor['known_role']),('Speed','Jack Traven'))
        self.assertEqual(list(self.roles.call_args.args[0].values()),['Speed'])
        self.roles.side_effect=people.MetadataUnavailable('down'); people._CACHE.clear()
        self.wiki.side_effect=[[self.row()], [self.row(work='Speed',popularity='100',imdb='tt0111257')]]
        actor=people.cast_details('tm10')[0]
        self.assertEqual((actor['known_for'],actor['known_role']),('Speed',''))  # Roles failing never hides the rest.

    def test_current_title_excluded_from_notable_works_by_imdb_identity(self):
        self.wiki.side_effect=[[self.row()], [self.row(work='The Matrix',popularity='200',imdb='tt0133093'),self.row()]]
        self.assertEqual(people.cast_details('tm10')[0]['known_for'],'Speed')

    def test_current_title_only_notable_work_falls_back_to_another_cast_credit(self):
        self.wiki.side_effect=[[self.row()], [self.row(work='The Matrix',imdb='tt0133093')],
                              [self.row(work='The Matrix',popularity='200',imdb='tt0133093'),self.row(work='Other')]]
        self.assertEqual(people.cast_details('tm10')[0]['known_for'],'Other')

    def test_no_other_work_omits_label_and_preserves_portrait(self):
        current=self.row(work='The Matrix',imdb='tt0133093')
        self.wiki.side_effect=[[current], [current], [current]]
        result=people.cast_details('tm10')[0]
        self.assertEqual(result['known_for'],'')
        self.assertEqual(result['known_for_imdb'],'')
        self.assertIn('photo',result)

    def test_missing_photo_attribution_keeps_known_for_and_actor_link(self):
        self.wiki.side_effect=[[self.row()], [self.row()]]
        self.photos.side_effect=httpx.ReadTimeout('timeout')
        result=people.cast_details('tm10')
        self.assertEqual(result,[{'id':'3036','known_for':'Speed','known_for_imdb':'tt0111257','known_role':''}])

    def test_known_for_without_valid_imdb_uses_linkable_fallback(self):
        self.wiki.side_effect=[[self.row()], [self.row(imdb='invalid')], [self.row(work='John Wick')]]
        result=people.cast_details('tm10')[0]
        self.assertEqual(result['known_for'],'John Wick')
        self.assertEqual(result['known_for_imdb'],'tt2911666')

    def test_same_title_distinct_works_keep_the_correct_identity(self):
        self.wiki.side_effect=[[self.row()], [self.row(work='Speed',popularity='100',imdb='tt0111257'),
                                                 self.row(work='Speed',popularity='1',imdb='tt9999999')]]
        self.assertEqual(people.cast_details('tm10')[0]['known_for_imdb'],'tt0111257')

    def test_untrusted_image_hosts_are_not_requested(self):
        self.wiki.side_effect=[[self.row()], [self.row(image='https://evil.example/Keanu.jpg')]]
        self.assertNotIn('photo',people.cast_details('tm10')[0])
        self.photos.assert_not_called()

    def test_provider_failure_has_controlled_response_and_negative_cache(self):
        self.wiki.side_effect=httpx.ReadTimeout('timeout')
        client=module.app.test_client()
        self.assertEqual(client.get('/api/cast-details/tm10').status_code,503)
        self.assertEqual(client.get('/api/cast-details/tm10').status_code,503)
        self.assertEqual(self.wiki.call_count,1)

    def test_missing_imdb_id_skips_enrichment(self):
        self.credits.return_value={'imdb_id':'invalid','cast':[]}
        self.assertEqual(people.cast_details('tm10'),[]);self.wiki.assert_not_called()

    def test_commons_attribution_is_plain_text_and_thumbnail_host_is_validated(self):
        def image_info(url):
            return {'title':'File:Keanu.jpg','imageinfo':[{'thumburl':url,'extmetadata':{
                'Artist':{'value':'<a href="//example">Photo Author</a>'},
                'LicenseShortName':{'value':'CC BY 4.0'},'LicenseUrl':{'value':'https://creativecommons.org/licenses/by/4.0/'}}}]}
        response=NS(raise_for_status=lambda:None,json=lambda:{'query':{'pages':{'1':image_info('https://thumb.wikimedia.org/example.jpg')}}})
        with patch.object(people.httpx,'get',return_value=response):
            result=self.original_photos(['Keanu.jpg'])
            self.assertEqual(result['Keanu.jpg']['photo_author'],'Photo Author')
            self.assertEqual(result['Keanu.jpg']['photo_license'],'CC BY 4.0')
            response.json=lambda:{'query':{'pages':{'1':image_info('https://evil.example/face.jpg')}}}
            self.assertEqual(self.original_photos(['Keanu.jpg']),{})



class OriginalLanguageTest(unittest.TestCase):
    def setUp(self):
        self.graph = patch.object(people, '_graphql').start()
        self.wiki = patch.object(people, '_sparql').start()
        self.addCleanup(patch.stopall); self.addCleanup(people._CACHE.clear)

    def title(self, countries, imdb='tt0245429'):
        self.graph.return_value = {'node': {'content': {'productionCountries': countries, 'externalIds': {'imdbId': imdb}}}}

    def test_wikidata_original_language_wins(self):
        self.title(['US', 'JP']); self.wiki.return_value = [{'code': {'value': 'ja'}}]
        self.assertEqual(people.original_language('tm48297'), {'languages': ['JA'], 'source': 'wikidata', 'countries': ['US', 'JP']})
        self.assertIn('"tt0245429"', self.wiki.call_args.args[0])

    def test_english_speaking_countries_guess_english(self):
        self.title(['GB', 'IE']); self.wiki.return_value = []
        self.assertEqual(people.original_language('ts10'), {'languages': ['EN'], 'source': 'country', 'countries': ['GB', 'IE']})

    def test_multilingual_countries_are_not_guessed(self):
        self.title(['CA', 'CH']); self.wiki.return_value = []
        self.assertEqual(people.original_language('tm10')['languages'], [])

    def test_wikidata_failure_falls_back_to_country(self):
        self.title(['JP']); self.wiki.side_effect = people.httpx.ConnectError('down')
        self.assertEqual(people.original_language('tm10')['source'], 'country')

    def test_invalid_node_rejected_without_lookup(self):
        with self.assertRaises(ValueError): people.original_language('x"; DROP')
        self.graph.assert_not_called()

if __name__=='__main__': unittest.main()
