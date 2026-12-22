"""Bounded, cached public metadata lookups for credits and filmographies."""
from collections import OrderedDict
from threading import Lock
import re
import time
import unicodedata
from html import unescape
from urllib.parse import quote, unquote, urlsplit
import os
import httpx
import store

JW_URL = 'https://apis.justwatch.com/graphql'
WIKI_URL = 'https://query.wikidata.org/sparql'
_CACHE = OrderedDict()
_LOCK = Lock()
ROLES = {'ACTOR': 'Actor', 'DIRECTOR': 'Director', 'WRITER': 'Writer'}
TITLE_FIELDS = '''id objectType content(country:$country,language:en) {
 title originalReleaseYear shortDescription posterUrl(profile:S718,format:JPG)
 externalIds { imdbId } scoring { imdbScore }
 ... on MovieOrShowContent { credits { name personId role characterName } }
}'''


class MetadataUnavailable(Exception):
    pass


def _cached(key, load, ttl=86400):
    with _LOCK:
        hit = _CACHE.get(key)
        if hit and hit[0] > time.time():
            _CACHE.move_to_end(key)
            if hit[1] is None: raise MetadataUnavailable('Metadata temporarily unavailable')
            return hit[1]
    stored = store.load(key)  # Survives restarts; None when off, missing or expired.
    if stored is not None:
        with _LOCK:
            _CACHE[key] = (time.time() + min(ttl, 3600), stored)  # Re-check the database hourly.
            _CACHE.move_to_end(key)
            while len(_CACHE) > 256: _CACHE.popitem(last=False)
        return stored
    try:
        result = load()
    except (httpx.HTTPError, ValueError, TypeError, KeyError) as error:
        with _LOCK:
            _CACHE[key] = (time.time() + 60, None)  # Retry soon: most failures are brief.
            while len(_CACHE) > 256: _CACHE.popitem(last=False)
        raise MetadataUnavailable('Metadata temporarily unavailable') from error
    with _LOCK:
        _CACHE[key] = (time.time() + ttl, result)
        _CACHE.move_to_end(key)
        while len(_CACHE) > 256: _CACHE.popitem(last=False)
    store.save(key, result, ttl)
    return result


def _graphql(query, variables):
    response = httpx.post(JW_URL, json={'query':query,'variables':variables},timeout=8)
    response.raise_for_status()
    data = response.json()
    if data.get('errors') or not isinstance(data.get('data'),dict):
        raise ValueError('Provider returned an error')
    return data['data']


def _sparql(query, timeout=6):
    """Run a Wikidata query, retrying once after a brief failure (rate limit, timeout, server error)."""
    for attempt in (1, 2):
        try:
            response = httpx.get(WIKI_URL, params={'format':'json','query':query},
                                 headers={'User-Agent':'Missaseoli/1.0 (https://missaseoli.bfr.fi)'},timeout=timeout)
            if attempt == 1 and (response.status_code == 429 or response.status_code >= 500):
                try: wait = float(response.headers.get('Retry-After', 1))
                except ValueError: wait = 1
                time.sleep(min(max(wait, 0.5), 2))
                continue
            response.raise_for_status()
            return response.json()['results']['bindings']
        except httpx.TimeoutException:
            if attempt == 2: raise
            time.sleep(0.5)


def _value(binding, key):
    return binding.get(key,{}).get('value','')


def _name_key(name):
    return ' '.join(unicodedata.normalize('NFKC', name).casefold().split())


def _photo_credits(files):
    """Only use Commons photos with available author and license attribution."""
    if not files: return {}
    response = httpx.get('https://commons.wikimedia.org/w/api.php', params={
        'action':'query', 'format':'json', 'prop':'imageinfo', 'iiprop':'extmetadata|url',
        'iiurlwidth':320, 'titles':'|'.join('File:'+name for name in files[:40])},
        headers={'User-Agent':'Missaseoli/1.0 (https://missaseoli.bfr.fi)'}, timeout=8)
    response.raise_for_status()
    result = {}
    for page in response.json().get('query',{}).get('pages',{}).values():
        info = next(iter(page.get('imageinfo',[])),{})
        meta = info.get('extmetadata',{})
        plain = lambda key: unescape(re.sub(r'<[^>]*>', '', meta.get(key,{}).get('value',''))).strip()[:500]
        author, license_name = plain('Artist'), plain('LicenseShortName')
        url = info.get('thumburl','')
        license_url = meta.get('LicenseUrl',{}).get('value','')
        if not author or not license_name or not url.startswith(('https://upload.wikimedia.org/', 'https://thumb.wikimedia.org/')):
            continue
        if not license_url.startswith('https://'): license_url = ''
        filename = page.get('title','').removeprefix('File:')
        result[filename] = {'photo':url, 'photo_author':author, 'photo_license':license_name,
                            'photo_license_url':license_url,
                            'photo_source':'https://commons.wikimedia.org/wiki/File:'+quote(filename)}
    return result


GENERIC_ROLES = {'additional voices', 'additional voice', 'various', 'various characters', 'uncredited', 'extra'}


def _best_role(roles, title):
    """One character name: the one named like the title (SpongeBob in "SpongeBob SquarePants"), else the first."""
    names = sorted({r.strip()[:80] for r in roles if r and r.strip() and not re.fullmatch(r'Q[0-9]+', r.strip())
                    and r.strip().casefold() not in GENERIC_ROLES})
    if not names: return ''
    title_words = set(re.findall(r'\w+', title.casefold()))
    return max(names, key=lambda n: (n.casefold() == title.casefold(), len(set(re.findall(r'\w+', n.casefold())) & title_words), -len(n)))


def _known_roles(pairs):
    """Characters each actor played in their known-for title, from one small Wikidata query.

    pairs: {(person entity, IMDb ID of the known-for title): title}. Returns {(entity, imdb): role}.
    """
    if not pairs: return {}
    values = ' '.join(f'(wd:{entity} "{imdb}")' for entity, imdb in pairs)
    rows = _sparql('''SELECT ?person ?knownImdb ?roleLabel ?roleText WHERE {
      VALUES (?person ?knownImdb) { %s }
      ?known wdt:P345 ?knownImdb; p:P161|p:P725 ?statement. ?statement ps:P161|ps:P725 ?person.
      OPTIONAL { ?statement pq:P453 ?roleItem. ?roleItem rdfs:label ?roleLabel. FILTER(LANG(?roleLabel) IN ("en","mul")) }
      OPTIONAL { ?statement pq:P4633 ?roleText. }
    } LIMIT 500''' % values, timeout=15)
    found = {}
    for row in rows:
        key = (_value(row, 'person').rsplit('/', 1)[-1], _value(row, 'knownImdb'))
        if key in pairs:
            found.setdefault(key, []).extend(r for r in (_value(row, 'roleLabel'), _value(row, 'roleText')) if r)
    return {key: role for key, roles in found.items() if (role := _best_role(roles, pairs[key]))}


def cast_details(node_id):
    credits = title_credits(node_id)
    imdb_id = credits.get('imdb_id') or ''
    if not re.fullmatch(r'tt[0-9]{7,12}', imdb_id): return []
    def load():
        # Anchor identities to the exact selected title, not a global name search.
        # Animated titles list their cast as voice actors (P725), not cast members (P161).
        identities = _sparql('''SELECT DISTINCT ?person WHERE {
          ?work wdt:P345 "%s"; wdt:P161|wdt:P725 ?person.
        } LIMIT 80''' % imdb_id, timeout=15)
        ids = sorted({_value(row,'person').rsplit('/',1)[-1] for row in identities
                      if re.fullmatch(r'Q[0-9]{1,12}',_value(row,'person').rsplit('/',1)[-1])})
        if not ids: return {}
        # Explicit VALUES avoids a slow optional-join plan for the film lookup.
        query = '''SELECT ?person ?personLabel ?image ?knownLabel ?knownImdb ?popularity WHERE {
          VALUES ?person { %s }
          ?person rdfs:label ?personLabel. FILTER(LANG(?personLabel) IN ("en","mul"))
          OPTIONAL { ?person wdt:P18 ?image. }
          OPTIONAL { ?person wdt:P800 ?known. ?known rdfs:label ?knownLabel.
            FILTER NOT EXISTS { ?known wdt:P345 "%s". }
            ?known wdt:P345 ?knownImdb.
            FILTER(LANG(?knownLabel) IN ("en","mul"))
            OPTIONAL { ?known wikibase:sitelinks ?popularity. }
          }
        } LIMIT 1000''' % (' '.join('wd:'+entity for entity in ids), imdb_id)
        # Photos load after the page, so a slow first (uncached) Wikidata run can take longer.
        rows = _sparql(query, timeout=15)
        candidates = {}
        for row in rows:
            entity = _value(row,'person').rsplit('/',1)[-1]
            if not re.fullmatch(r'Q[0-9]{1,12}',entity): continue
            person = candidates.setdefault(entity, {'names':set(),'file':'','works':{}})
            person['names'].add(_name_key(_value(row,'personLabel')))
            image = urlsplit(_value(row,'image'))
            if image.hostname == 'commons.wikimedia.org' and image.path.startswith('/wiki/Special:FilePath/'):
                filename = unquote(image.path.split('/wiki/Special:FilePath/',1)[1])
                if not person['file']: person['file'] = filename
            work = _value(row,'knownLabel')[:200]
            work_imdb = _value(row,'knownImdb')
            if work and re.fullmatch(r'tt[0-9]{7,12}',work_imdb) and work_imdb != imdb_id and not re.fullmatch(r'Q[0-9]+',work):
                try: popularity = int(_value(row,'popularity') or 0)
                except ValueError: popularity = 0
                person['works'][work_imdb] = {'title':work,'popularity':popularity}
        missing = [entity for entity,p in candidates.items() if not p['works']]
        if missing:
            fallback_query = '''SELECT ?person ?knownLabel ?knownImdb ?popularity WHERE {
              VALUES ?person { %s }
              ?known wdt:P161|wdt:P725 ?person; wikibase:sitelinks ?popularity; rdfs:label ?knownLabel.
              FILTER NOT EXISTS { ?known wdt:P345 "%s". }
              ?known wdt:P345 ?knownImdb.
              FILTER(LANG(?knownLabel) IN ("en","mul"))
            } LIMIT 2000''' % (' '.join('wd:'+entity for entity in missing), imdb_id)
            try:
                fallback = _cached(('cast-known-fallback',imdb_id),lambda:_sparql(fallback_query, timeout=15))
            except MetadataUnavailable:
                fallback = []
            for row in fallback:
                person = candidates.get(_value(row,'person').rsplit('/',1)[-1])
                work = _value(row,'knownLabel')[:200]
                work_imdb = _value(row,'knownImdb')
                if person is not None and work and re.fullmatch(r'tt[0-9]{7,12}',work_imdb) and work_imdb != imdb_id:
                    try: popularity = int(_value(row,'popularity') or 0)
                    except ValueError: continue
                    person['works'][work_imdb] = {'title':work,'popularity':popularity}
        return candidates
    candidates = _cached(('cast-details',imdb_id),load)
    matches = []
    for actor in credits['cast'][:40]:
        found = [(entity, p) for entity, p in candidates.items() if _name_key(actor['name']) in p['names']]
        if len(found) == 1:
            entity, person = found[0]
            works = person['works']
            known_id = sorted(works,key=lambda key:(-works[key]['popularity'],works[key]['title'],key))[0] if works else ''
            known = works[known_id]['title'] if known_id else ''
            matches.append({'id':actor['id'], 'entity':entity, 'known_for':known, 'known_for_imdb':known_id, 'file':person['file']})
    # Characters in the known-for titles: optional, so a failure only drops the "as …" line.
    pairs = {(m['entity'], m['known_for_imdb']): m['known_for'] for m in matches if m['known_for_imdb']}
    try:
        roles = _cached(('cast-roles', imdb_id), lambda: _known_roles(pairs)) if pairs else {}
    except MetadataUnavailable:
        roles = {}
    for m in matches:
        m['known_role'] = roles.get((m['entity'], m['known_for_imdb']), '')
    files = sorted({p['file'] for p in matches if p['file']})
    try:
        photos = _cached(('cast-photos',imdb_id),lambda:_photo_credits(files)) if files else {}
    except MetadataUnavailable:
        photos = {}
    return [dict(id=p['id'],known_for=p['known_for'],known_for_imdb=p['known_for_imdb'],known_role=p['known_role'],**photos.get(p['file'],{})) for p in matches]


def _person(credit, role):
    person_id = str(credit.get('personId',''))
    name = str(credit.get('name') or '').strip()
    if not re.fullmatch(r'[0-9]{1,12}',person_id) or not name:
        return None
    return {'id':person_id,'name':name[:200], 'role':role,'source':'justwatch',
            'character':str(credit.get('characterName') or '')[:200]}


def _writers(imdb_id):
    query = '''SELECT DISTINCT ?person ?personLabel WHERE {
      ?work wdt:P345 "%s"; wdt:P58 ?person.
      SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
    } LIMIT 20''' % imdb_id
    rows = _cached(('writers',imdb_id),lambda:_sparql(query))
    people = {}
    for row in rows:
        person_id = _value(row,'person').rsplit('/',1)[-1]
        name = _value(row,'personLabel')
        if re.fullmatch(r'Q[0-9]{1,12}',person_id) and name and name != person_id:
            people[person_id] = {'id':person_id,'name':name[:200],'role':'WRITER','source':'wikidata','character':''}
    return list(people.values())


def title_credits(node_id):
    if not re.fullmatch(r'(?:tm|ts)[0-9]{1,12}',node_id): raise ValueError('Invalid title')
    def load():
        query = '''query Credits($id:ID!,$country:Country!) {
          node(id:$id) { ... on MovieOrShow { %s } }
        }''' % TITLE_FIELDS
        node = _graphql(query,{'id':node_id,'country':'US'})['node']
        if not node or node.get('id') != node_id: raise ValueError('Title identity mismatch')
        content = node.get('content') or {}
        groups = {'ACTOR':{},'DIRECTOR':{},'WRITER':{}}
        for credit in content.get('credits') or []:
            role = credit.get('role')
            if role in groups:
                person = _person(credit,role)
                if person:
                    key = person['id']
                    if key not in groups[role]: groups[role][key] = person
        return {'title':content.get('title',''), 'is_series':node.get('objectType')=='SHOW',
                'cast':list(groups['ACTOR'].values()),'directors':list(groups['DIRECTOR'].values()),
                'writers':list(groups['WRITER'].values()),'imdb_id':(content.get('externalIds') or {}).get('imdbId')}
    # Keep optional writer-service failures out of the cast/director cache.
    result = dict(_cached(('credits',node_id),load))
    result['writers_status'] = 'reported' if result['writers'] else 'not_reported'
    imdb_id = result.get('imdb_id') or ''
    if not result['writers'] and isinstance(imdb_id,str) and re.fullmatch(r'tt[0-9]{7,12}',imdb_id):
        try:
            result['writers'] = _writers(imdb_id)
            result['writers_status'] = 'reported' if result['writers'] else 'not_reported'
        except MetadataUnavailable:
            result['writers_status'] = 'unavailable'
    return result


def _title_card(node, credits):
    content = node.get('content') or {}
    node_id = node.get('id','')
    if not re.fullmatch(r'(?:tm|ts)[0-9]{1,12}',node_id): return None
    poster = content.get('posterUrl') or ''
    if poster.startswith('/poster/'):
        poster = 'https://images.justwatch.com'+poster
    elif not poster.startswith('https://images.justwatch.com/'):
        poster = ''
    return {'node_id':node_id,'title':content.get('title') or 'Untitled',
            'year':content.get('originalReleaseYear') or '', 'type':node.get('objectType',''),
            'description':content.get('shortDescription') or '', 'poster':poster,
            'roles':list(dict.fromkeys(ROLES.get(c.get('role'),c.get('role','')) for c in credits)),
            'character':next((c.get('characterName') for c in credits if c.get('characterName')),''),
            'imdb_id':(content.get('externalIds') or {}).get('imdbId','')}


# Wikidata properties for a person's credits: writer, cast or voice, director.
WIKIDATA_ROLES = {'WRITER': 'wdt:P58', 'ACTOR': 'wdt:P161|wdt:P725', 'DIRECTOR': 'wdt:P57'}
WIKI_API = 'https://www.wikidata.org/w/api.php'
# Occupations: actor, film actor, television actor, voice actor, film director.
PEOPLE_OCCUPATIONS = ('Q33999', 'Q10800557', 'Q10798782', 'Q2405480', 'Q2526255')


def _wikidata_people(text):
    """Actors and directors on Wikidata whose name matches, best known first (by Wikipedia editions)."""
    headers = {'User-Agent': 'Missaseoli/1.0 (https://missaseoli.bfr.fi)'}
    words = ' '.join(re.findall(r'[\w\'-]+', text))[:80]
    if not words: return []
    found = httpx.get(WIKI_API, headers=headers, timeout=6, params={
        'action': 'query', 'list': 'search', 'format': 'json', 'srlimit': 12, 'srprop': '',
        'srsearch': f'{words}* haswbstatement:' + '|'.join(f'P106={q}' for q in PEOPLE_OCCUPATIONS)})
    found.raise_for_status()
    ids = [r['title'] for r in found.json().get('query', {}).get('search', []) if re.fullmatch(r'Q[0-9]{1,12}', r.get('title', ''))]
    if not ids: return []
    entities = httpx.get(WIKI_API, headers=headers, timeout=6, params={
        'action': 'wbgetentities', 'ids': '|'.join(ids), 'props': 'labels|descriptions|sitelinks|claims', 'languages': 'en', 'format': 'json'})
    entities.raise_for_status()
    people = []
    typed = [w.casefold() for w in re.findall(r"[\w'-]+", text)]
    for entity_id, e in entities.json().get('entities', {}).items():
        name = ((e.get('labels') or {}).get('en') or {}).get('value')
        if not name: continue
        # The search also matches other text (a film they made): keep names that start with what was typed.
        name_words = [w.casefold() for w in re.findall(r"[\w'-]+", name)]
        if not all(any(n.startswith(w) for n in name_words) for w in typed): continue
        occupations = {(c.get('mainsnak', {}).get('datavalue', {}).get('value') or {}).get('id') for c in (e.get('claims') or {}).get('P106', [])}
        role = 'ACTOR' if occupations & set(PEOPLE_OCCUPATIONS[:4]) else 'DIRECTOR'
        people.append({'id': entity_id, 'name': name[:200], 'source': 'wikidata', 'role': role,
                       'description': ((e.get('descriptions') or {}).get('en') or {}).get('value', '')[:80],
                       'fame': len(e.get('sitelinks') or {})})
    return sorted(people, key=lambda p: -p['fame'])


def search_people(text):
    """People for the search suggestions: actors and directors in titles seen here first (JustWatch pages
    with posters), then anyone else from Wikidata. Wikidata trouble only drops its part."""
    text = ' '.join(text.split())[:80]
    if len(text) < 2: return []
    people = [{**p, 'source': 'justwatch', 'description': f"{p['titles']} title{'s' if p['titles'] != 1 else ''} seen here"}
              for p in store.search_people(text)]
    try:
        wiki = _cached(('people-search', text.casefold()), lambda: _wikidata_people(text), ttl=3600)
    except MetadataUnavailable:
        wiki = []
    known = {p['name'].casefold() for p in people}
    people += [p for p in wiki if p['name'].casefold() not in known]
    return people[:6]


def person_titles(person_id, source, role, page=0, exclude=''):
    if role not in ROLES or not 0 <= page <= 20: raise ValueError('Invalid filmography request')
    if source == 'justwatch':
        if not re.fullmatch(r'[0-9]{1,12}',person_id): raise ValueError('Invalid person')
        def load():
            query = '''query Filmography($country:Country!,$person:ID!,$offset:Int!) {
              popularTitles(country:$country,first:18,offset:$offset,filter:{personId:$person}) {
                pageInfo { hasNextPage } edges { node { %s } }
              }
            }''' % TITLE_FIELDS
            data = _graphql(query,{'country':'US','person':'tp'+person_id,'offset':page*18})['popularTitles']
            results = [];name = ''
            for edge in data.get('edges',[]):
                node = edge.get('node') or {}
                credits = [c for c in (node.get('content') or {}).get('credits') or []
                           if str(c.get('personId'))==person_id]
                if not credits: continue
                name = name or credits[0].get('name','')
                matching = [c for c in credits if c.get('role')==role]
                if not matching: continue
                card = _title_card(node,matching)
                if card: results.append(card)
            return {'name':name,'titles':results,'has_next':data.get('pageInfo',{}).get('hasNextPage',False)}
    elif source == 'wikidata' and role in WIKIDATA_ROLES:
        if not re.fullmatch(r'Q[0-9]{1,12}',person_id): raise ValueError('Invalid person')
        def load():
            query = '''SELECT ?work ?workLabel ?kind ?imdbId ?released WHERE {
              { SELECT ?work ?kind (SAMPLE(?imdb) AS ?imdbId) (MIN(?date) AS ?released) WHERE {
                  VALUES ?kind { wd:Q11424 wd:Q5398426 }
                  ?work %s wd:%s; wdt:P345 ?imdb; wdt:P31/wdt:P279* ?kind.
                  OPTIONAL { ?work wdt:P577 ?date. }
                } GROUP BY ?work ?kind ORDER BY DESC(?released) ?work LIMIT 13 OFFSET %d
              }
              SERVICE wikibase:label { bd:serviceParam wikibase:language "en". }
            } ORDER BY DESC(?released) ?work''' % (WIKIDATA_ROLES[role],person_id,page*12)
            rows = _sparql(query, timeout=15)
            titles = [];seen = set()
            for row in rows[:12]:
                imdb_id = _value(row,'imdbId')
                # No English name on Wikidata: the label is just the entity ID, so leave the title out.
                if not re.fullmatch(r'tt[0-9]{7,12}',imdb_id) or imdb_id in seen or re.fullmatch(r'Q[0-9]+',_value(row,'workLabel')): continue
                seen.add(imdb_id)
                titles.append({'imdb_id':imdb_id,'node_id':'','title':_value(row,'workLabel'),
                               'year':_value(row,'released')[:4],
                               'type':'MOVIE' if _value(row,'kind').endswith('/Q11424') else 'SHOW',
                               'poster':'','description':'','roles':[ROLES[role]],'character':''})
            return {'name':'','titles':titles,'has_next':len(rows)>12}
    else:
        raise ValueError('Invalid person source')
    result = dict(_cached(('person',source,person_id,role,page),load))
    # Leave out the title the person was opened from (nothing to leave out when opened from search).
    result['titles'] = list({t['node_id'] or t['imdb_id']:t for t in result['titles']
                             if not exclude or (t['node_id']!=exclude and t['imdb_id']!=exclude)}.values())
    return result


# Production countries with one clear film language. Bilingual or multilingual
# countries (Canada, Switzerland, Belgium, India, …) are left out on purpose.
COUNTRY_LANGUAGES = {
    'US': 'EN', 'GB': 'EN', 'IE': 'EN', 'AU': 'EN', 'NZ': 'EN',
    'JP': 'JA', 'KR': 'KO', 'CN': 'ZH', 'TW': 'ZH', 'TH': 'TH', 'ID': 'ID', 'VN': 'VI', 'PH': 'TL',
    'FR': 'FR', 'DE': 'DE', 'AT': 'DE', 'IT': 'IT', 'ES': 'ES', 'PT': 'PT', 'NL': 'NL',
    'SE': 'SV', 'NO': 'NO', 'DK': 'DA', 'IS': 'IS', 'EE': 'ET', 'LV': 'LV', 'LT': 'LT',
    'PL': 'PL', 'CZ': 'CS', 'SK': 'SK', 'HU': 'HU', 'RO': 'RO', 'BG': 'BG', 'GR': 'EL',
    'TR': 'TR', 'RU': 'RU', 'UA': 'UK', 'IL': 'HE', 'IR': 'FA',
    'MX': 'ES', 'AR': 'ES', 'CL': 'ES', 'CO': 'ES', 'PE': 'ES', 'BR': 'PT',
}
SIMILAR_QUERY = '''query Similar($id:ID!) { node(id:$id) { ... on MovieOrShow {
  similarTitlesV2(country:US, first:12) { edges { node { id objectType
    content(country:US,language:en) { title originalReleaseYear shortDescription posterUrl } } } } } } }'''


def similar_titles(node_id):
    """Titles JustWatch lists as similar, as title cards (cached)."""
    if not re.fullmatch(r'(?:tm|ts)[0-9]{1,12}', node_id or ''): raise ValueError('Invalid title')
    def load():
        node = (_graphql(SIMILAR_QUERY, {'id': node_id}).get('node') or {})
        edges = (node.get('similarTitlesV2') or {}).get('edges') or []
        cards = [_title_card(edge.get('node') or {}, []) for edge in edges]
        cards = [card for card in cards if card and card['node_id'] != node_id]
        store.save_titles([{**card, 'kind': card.get('type')} for card in cards])
        return cards
    return _cached(('similar', node_id), load)


# Best-known awards first; the rest keep Wikidata's order.
MAJOR_AWARDS = ('Academy Award', 'Primetime Emmy Award for Outstanding', 'Golden Globe', 'BAFTA', 'Palme d', 'Golden Lion',
                'Golden Bear', 'Peabody', 'Annie Award', 'Screen Actors Guild', 'Saturn Award')


def _award_rank(name):
    return next((i for i, prefix in enumerate(MAJOR_AWARDS) if name.startswith(prefix)), len(MAJOR_AWARDS))


def title_facts(node_id):
    """Quick facts from Wikidata: awards, nominations, where it is set and filmed, what it is based on (cached)."""
    if not re.fullmatch(r'(?:tm|ts)[0-9]{1,12}', node_id or ''): raise ValueError('Invalid title')
    imdb_id = _title_ids(node_id)['imdb_id']
    if not re.fullmatch(r'tt[0-9]{7,12}', imdb_id): return {}
    def load():
        rows = _sparql('''SELECT ?p ?vLabel WHERE {
          ?work wdt:P345 "%s".
          VALUES ?p { wdt:P166 wdt:P1411 wdt:P840 wdt:P915 wdt:P144 }
          ?work ?p ?v.
          SERVICE wikibase:label { bd:serviceParam wikibase:language "en,mul". }
        } LIMIT 300''' % imdb_id, timeout=15)
        found = {}
        for row in rows:
            prop, label = _value(row, 'p').rsplit('/', 1)[-1], _value(row, 'vLabel').strip()[:120]
            if label and not re.fullmatch(r'Q[0-9]+', label) and label not in found.setdefault(prop, []):
                found[prop].append(label)
        won = found.get('P166', [])
        return {'awards': sorted(won, key=_award_rank)[:3], 'award_count': len(won),
                # Nominations Wikidata lists include the ones that were won.
                'nomination_count': len(set(found.get('P1411', [])) | set(won)),
                'set_in': found.get('P840', [])[:3], 'filmed_in': found.get('P915', [])[:3],
                'based_on': found.get('P144', [])[:2]}
    return _cached(('facts', imdb_id), load)


DTDD_URL = 'https://www.doesthedogdie.com/api/v3'
# DoesTheDogDie topic IDs grouped like a parents guide. IDs are stable across titles.
WARNING_GROUPS = (
    ('Sex & nudity', (197, 279)),        # sexual content, nude scenes
    ('Violence', (188, 232, 311)),       # blood/gore, gun violence, someone dies
    ('Language', (290,)),                # obscene language/gestures
    ('Drugs & alcohol', (193, 225)),     # drug use, alcohol abuse
    ('Jump scares', (161,)),
    ('Does the dog die', (153,)),
)


_DTDD_PAUSE = {'until': 0.0}  # Set when the quota runs low or the API says slow down.
DTDD_MONTHLY_RESERVE = 100


def _dtdd(path, params=None):
    """One DoesTheDogDie request. Stops asking for a while near the monthly quota or after a 429."""
    if time.time() < _DTDD_PAUSE['until']: raise ValueError('DoesTheDogDie paused to respect its rate limits')
    key = os.environ.get('DTDD_API_KEY', '').strip()
    response = httpx.get(f'{DTDD_URL}{path}', params=params, timeout=8,
                         headers={'X-API-KEY': key, 'Accept': 'application/json'})
    if response.status_code == 429:
        try: wait = float(response.headers.get('Retry-After', 60))
        except ValueError: wait = 60
        _DTDD_PAUSE['until'] = time.time() + min(max(wait, 60), 86400)
    try:
        if int(response.headers.get('X-RateLimit-Remaining-Month', DTDD_MONTHLY_RESERVE + 1)) <= DTDD_MONTHLY_RESERVE:
            _DTDD_PAUSE['until'] = time.time() + 6 * 3600  # Keep a reserve; cached titles still show.
    except ValueError:
        pass
    response.raise_for_status()
    return response.json()


def _verdict(stat):
    """Yes / No / Mixed from community votes, with the most-voted severity level when there is one."""
    yes, no = stat.get('yesSum') or 0, stat.get('noSum') or 0
    if not isinstance(yes, int) or not isinstance(no, int) or yes + no < 3: return None
    share = yes / (yes + no)
    answer = 'Yes' if share >= 0.6 else 'No' if share <= 0.4 else 'Mixed'
    severity = stat.get('severity') or {}
    levels, counts = severity.get('levels') or [], severity.get('counts') or []
    level = ''
    if answer != 'No' and len(levels) == len(counts) and counts and max(counts) > 0:
        level = str(levels[counts.index(max(counts))])[:30]
    return {'name': str(stat.get('topicName') or '')[:120], 'answer': answer, 'yes': yes, 'no': no, 'level': level}


def warnings_enabled():
    return bool(os.environ.get('DTDD_API_KEY', '').strip())


def warning_topics():
    """Every DoesTheDogDie topic for the preferences picker: id, name, question, category, search keywords (cached a week)."""
    if not warnings_enabled(): return []
    def load():
        categories = {c.get('id'): str(c.get('name') or '')[:60] for c in _dtdd('/topiccategories') or [] if isinstance(c, dict)}
        topics = []
        for t in _dtdd('/topics') or []:
            if not isinstance(t, dict) or not isinstance(t.get('id'), int) or not t.get('name'): continue
            topics.append({'id': t['id'], 'name': str(t['name'])[:120], 'question': str(t.get('doesName') or t['name'])[:120],
                           'category': categories.get(t.get('topicCategoryId'), 'Other'), 'keywords': str(t.get('keywords') or '')[:300]})
        return sorted(topics, key=lambda t: (t['category'].casefold(), t['name'].casefold()))
    return _cached(('warning-topics',), load, ttl=7 * 86400)


def content_warnings(node_id, chosen=()):
    """Community content warnings from DoesTheDogDie, matched by IMDb ID. None when off or the title has no IMDb ID.

    node_id is a JustWatch ID (tm…/ts…) or an IMDb ID (tt…, as Wikidata filmographies list them).
    The votes are cached a week; the person's chosen topics (IDs) are listed first, answered or not.
    """
    if not re.fullmatch(r'(?:tm|ts)[0-9]{1,12}|tt[0-9]{7,12}', node_id or ''): raise ValueError('Invalid title')
    if not warnings_enabled(): return None
    imdb_id = node_id if node_id.startswith('tt') else _title_ids(node_id)['imdb_id']
    if not re.fullmatch(r'tt[0-9]{7,12}', imdb_id): return None
    def load():
        items = [i for i in _dtdd('/items', {'imdb': imdb_id}) or [] if isinstance(i, dict) and i.get('imdbId') == imdb_id]
        if not items or not isinstance(items[0].get('id'), int): return {'found': False}
        item = _dtdd(f"/items/{items[0]['id']}")
        verdicts = {s['topicId']: v for s in item.get('topicItemStats') or []
                    if isinstance(s, dict) and isinstance(s.get('topicId'), int) and (v := _verdict(s))}
        return {'found': True, 'verdicts': verdicts, 'url': f"https://www.doesthedogdie.com/media/{items[0]['id']}"}
    raw = _cached(('warnings', imdb_id), load, ttl=7 * 86400)
    if not raw['found']: return {'found': False}
    verdicts = raw['verdicts']
    try:
        questions = {t['id']: t['question'] for t in warning_topics()}
    except MetadataUnavailable:
        questions = {}
    mine = [{'question': questions.get(i) or (verdicts[i]['name'] if i in verdicts else ''), **verdicts.get(i, {'answer': ''})}
            for i in chosen if i in verdicts or i in questions]
    groups = []
    for label, ids in WARNING_GROUPS:
        topics = [verdicts[i] for i in ids if i in verdicts]
        if topics:
            rank = {'Yes': 2, 'Mixed': 1, 'No': 0}
            groups.append({'label': label, 'answer': max((t['answer'] for t in topics), key=rank.get), 'topics': topics})
    skip = {i for _, ids in WARNING_GROUPS for i in ids} | set(chosen)
    others = sorted((v for i, v in verdicts.items() if i not in skip and v['answer'] == 'Yes'), key=lambda v: -v['yes'])
    return {'found': True, 'mine': mine, 'groups': groups, 'others': others[:20], 'other_count': len(others), 'url': raw['url']}


def warning_badges(node_ids, chosen):
    """Your picked warnings for a few listed titles: {node_id: [{'name', 'answer'}]}. Failures are left out."""
    badges = {}
    for node_id in list(dict.fromkeys(node_ids))[:5]:
        try:
            found = content_warnings(node_id, chosen)
        except (MetadataUnavailable, ValueError):
            continue
        if found and found.get('found'):
            badges[node_id] = [{'name': m.get('name') or m['question'], 'answer': m['answer']} for m in found['mine'] if m['answer']]
    return badges


def warning_check(node_ids, chosen, answer, limit=8):
    """Each listed title against the chosen warnings: {node_id: {'status': 'pass'|'fail'|'unknown', 'hits': [...]}}.

    answer 'No' (not in it): fail if any chosen warning is voted Yes, pass if all are voted No.
    answer 'Yes' (in it): fail if any is voted No, pass if all are voted Yes. Otherwise unknown:
    mixed or too few votes, which does not mean the content is absent.
    """
    other = 'Yes' if answer == 'No' else 'No'
    results = {}
    for node_id in list(dict.fromkeys(node_ids))[:limit]:
        try:
            found = content_warnings(node_id, chosen)
        except (MetadataUnavailable, ValueError):
            continue
        if not found or not found.get('found'):
            results[node_id] = {'status': 'unknown', 'hits': [], 'note': 'not on DoesTheDogDie'}
            continue
        answers = [(m.get('name') or m['question'], m['answer']) for m in found['mine']]
        hits = [name for name, a in answers if a == other]
        if hits: status = 'fail'
        # Pass only when every chosen warning has a clear answer: no votes is not a "no".
        elif len(answers) == len(set(chosen)) and all(a == answer for _, a in answers): status = 'pass'
        else: status = 'unknown'
        results[node_id] = {'status': status, 'hits': hits,
                            'note': '' if status != 'unknown' else 'mixed or too few votes'}
    return results


ORIGIN_QUERY = '''query Origin($id:ID!) { node(id:$id) {
  ... on Movie { content(country:US,language:en) { productionCountries externalIds { imdbId } } }
  ... on Show { content(country:US,language:en) { productionCountries externalIds { imdbId } } }
} }'''


def _title_ids(node_id):
    """Production countries and IMDb ID of a title (cached)."""
    def load_title():
        content = (_graphql(ORIGIN_QUERY, {'id': node_id}).get('node') or {}).get('content') or {}
        return {'countries': [c.upper() for c in content.get('productionCountries') or [] if isinstance(c, str) and len(c) == 2],
                'imdb_id': (content.get('externalIds') or {}).get('imdbId') or ''}
    return _cached(('origin-title', node_id), load_title)


TVMAZE_URL = 'https://api.tvmaze.com'


def _episode(raw):
    if not isinstance(raw, dict) or not re.fullmatch(r'\d{4}-\d{2}-\d{2}', raw.get('airdate') or ''):
        return None
    number = raw.get('number')
    return {'season': raw.get('season') if isinstance(raw.get('season'), int) else None,
            'number': number if isinstance(number, int) else None,
            'name': str(raw.get('name') or '')[:200], 'date': raw['airdate']}


def episode_dates(node_id):
    """Last and next episode of a series from TVmaze, found by IMDb ID (cached 6 hours).

    Returns None when TVmaze does not know the show.
    """
    if not re.fullmatch(r'ts[0-9]{1,12}', node_id or ''): raise ValueError('Invalid series')
    imdb_id = _title_ids(node_id)['imdb_id']
    if not re.fullmatch(r'tt[0-9]{7,12}', imdb_id):
        return None
    def load():
        # TVmaze answers the lookup with a redirect to the show.
        found = httpx.get(f'{TVMAZE_URL}/lookup/shows', params={'imdb': imdb_id}, timeout=8, follow_redirects=True)
        if found.status_code == 404:
            return {'found': False}
        found.raise_for_status()
        show_id = found.json().get('id')
        if not isinstance(show_id, int): return {'found': False}
        show = httpx.get(f'{TVMAZE_URL}/shows/{show_id}', params={'embed[]': ['previousepisode', 'nextepisode']}, timeout=8)
        show.raise_for_status()
        data = show.json(); embedded = data.get('_embedded') or {}
        return {'found': True, 'status': str(data.get('status') or ''),
                'previous': _episode(embedded.get('previousepisode')), 'next': _episode(embedded.get('nextepisode'))}
    result = _cached(('episodes', imdb_id), load, ttl=6 * 3600)
    return result if result.get('found') else None


def original_language(node_id):
    """Original language of a title: Wikidata first, else a guess from where it was made.

    Returns {'languages': [...], 'source': 'wikidata' | 'country' | '', 'countries': [...]}.
    """
    if not re.fullmatch(r'(?:tm|ts)[0-9]{1,12}', node_id or ''): raise ValueError('Invalid title')
    title = _title_ids(node_id)
    imdb_id = title['imdb_id']
    if re.fullmatch(r'tt[0-9]{7,12}', imdb_id):
        query = f'SELECT DISTINCT ?code WHERE {{ ?work wdt:P345 "{imdb_id}"; wdt:P364/wdt:P218 ?code }}'
        try:
            rows = _cached(('origin-wikidata', imdb_id), lambda: _sparql(query))
        except MetadataUnavailable:
            rows = []
        languages = sorted({_value(r, 'code').upper() for r in rows if re.fullmatch(r'[a-z]{2}', _value(r, 'code'))})
        if languages:
            return {'languages': languages, 'source': 'wikidata', 'countries': title['countries']}
    guessed = sorted({COUNTRY_LANGUAGES[c] for c in title['countries'] if c in COUNTRY_LANGUAGES})
    return {'languages': guessed, 'source': 'country' if guessed else '', 'countries': title['countries']}
