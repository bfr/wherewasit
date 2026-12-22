"""Optional Postgres cache (e.g. Supabase) behind the in-memory caches.

Public title data only: credits, photos, similar titles, facts, episodes, ratings and
content warnings. No sessions, preferences or anything about visitors.

Everything is optional: without DATABASE_URL, or while the database is unreachable,
lookups go to the live sources as before. Every row expires; DoesTheDogDie rows within
a week (their terms ask for a refresh at least every 30 days).
"""
import atexit
import json
import os
from concurrent.futures import ThreadPoolExecutor
import random
import threading
import time

SCHEMA = 'msno'  # Not "public": Supabase publishes public tables through its REST API.
_POOL = {'pool': None}
_LOCK = threading.Lock()
_PAUSE = {'until': 0.0}  # Back off after a failure, so a paused database never slows pages.
_WRITER = ThreadPoolExecutor(max_workers=1, thread_name_prefix='msno-store')  # Writes never delay a page.
_PENDING = []


def _later(work, *args):
    if enabled():
        _PENDING.append(_WRITER.submit(work, *args))
        del _PENDING[:-50]


def flush():
    """Wait for queued writes (tests)."""
    for future in list(_PENDING):
        future.result()
    _PENDING.clear()


def enabled():
    return bool(os.environ.get('DATABASE_URL', '').strip())


def _pool():
    """A small pool, opened on first use. Tables are created if missing."""
    with _LOCK:
        if _POOL['pool'] is None:
            from psycopg_pool import ConnectionPool
            pool = ConnectionPool(
                os.environ['DATABASE_URL'].strip(), min_size=0, max_size=3, timeout=3, open=True,
                # Supabase's transaction pooler does not keep prepared statements between transactions.
                kwargs={'connect_timeout': 3, 'prepare_threshold': None, 'autocommit': True})
            try:
                _create_tables(pool)
            except Exception:
                pool.close()
                raise
            _POOL['pool'] = pool
        return _POOL['pool']


def close():
    with _LOCK:
        if _POOL['pool'] is not None:
            _POOL['pool'].close(timeout=2)
            _POOL['pool'] = None


atexit.register(close)


def _create_tables(pool):
    with pool.connection() as conn:
        conn.execute(f'''
          CREATE SCHEMA IF NOT EXISTS {SCHEMA};
          CREATE TABLE IF NOT EXISTS {SCHEMA}.cache (
            kind text NOT NULL, key text NOT NULL, value jsonb NOT NULL,
            expires_at timestamptz NOT NULL, updated_at timestamptz NOT NULL DEFAULT now(),
            PRIMARY KEY (kind, key));
          CREATE INDEX IF NOT EXISTS cache_expires ON {SCHEMA}.cache (expires_at);
          CREATE TABLE IF NOT EXISTS {SCHEMA}.titles (
            node_id text PRIMARY KEY, imdb_id text, title text NOT NULL, year int, kind text,
            poster text, description text, updated_at timestamptz NOT NULL DEFAULT now());
          CREATE INDEX IF NOT EXISTS titles_title ON {SCHEMA}.titles (lower(title));
          CREATE INDEX IF NOT EXISTS titles_imdb ON {SCHEMA}.titles (imdb_id);''')


def _run(work):
    """Run work(conn); None when off, paused or failing (then pause a minute)."""
    if not enabled() or time.time() < _PAUSE['until']:
        return None
    try:
        with _pool().connection() as conn, conn.transaction():
            conn.execute("SET LOCAL statement_timeout = '3s'")  # Per transaction: works through poolers.
            return work(conn)
    except Exception:  # Any database trouble: fall back to the live sources.
        _PAUSE['until'] = time.time() + 60
        return None


def get(kind, key):
    """The stored value, or None when missing, expired or unavailable."""
    row = _run(lambda conn: conn.execute(
        f'SELECT value FROM {SCHEMA}.cache WHERE kind = %s AND key = %s AND expires_at > now()',
        (kind, key)).fetchone())
    return row[0] if row else None


def put(kind, key, value, ttl):
    from psycopg.types.json import Jsonb
    def work(conn):
        conn.execute(f'''INSERT INTO {SCHEMA}.cache (kind, key, value, expires_at)
          VALUES (%s, %s, %s, now() + make_interval(secs => %s))
          ON CONFLICT (kind, key) DO UPDATE SET value = EXCLUDED.value, expires_at = EXCLUDED.expires_at, updated_at = now()''',
                     (kind, key, Jsonb(value), float(ttl)))
        if random.random() < 0.02:  # Now and then, drop expired rows so nothing outlives its refresh date.
            conn.execute(f'DELETE FROM {SCHEMA}.cache WHERE expires_at < now()')
        return True
    return _run(work)


def save_titles(rows):
    """Remember titles seen in JustWatch results (no extra requests), in the background."""
    _later(_save_titles, list(rows))


def _save_titles(rows):
    rows = [r for r in rows if r.get('node_id') and r.get('title')]
    if not rows:
        return None
    def work(conn):
        with conn.cursor() as cur:
            cur.executemany(f'''INSERT INTO {SCHEMA}.titles (node_id, imdb_id, title, year, kind, poster, description)
              VALUES (%s, %s, %s, %s, %s, %s, %s)
              ON CONFLICT (node_id) DO UPDATE SET imdb_id = COALESCE(EXCLUDED.imdb_id, {SCHEMA}.titles.imdb_id),
                title = EXCLUDED.title, year = COALESCE(EXCLUDED.year, {SCHEMA}.titles.year), kind = EXCLUDED.kind,
                poster = COALESCE(EXCLUDED.poster, {SCHEMA}.titles.poster),
                description = COALESCE(EXCLUDED.description, {SCHEMA}.titles.description), updated_at = now()''',
                [(r['node_id'], r.get('imdb_id') or None, str(r['title'])[:300],
                  r['year'] if isinstance(r.get('year'), int) else None, r.get('kind') or None,
                  (r.get('poster') or None), (r.get('description') or '')[:1000] or None) for r in rows[:50]])
        return True
    return _run(work)


def search_titles(text, limit=8):
    """Titles seen before whose name contains text, newest first."""
    rows = _run(lambda conn: conn.execute(
        f'''SELECT node_id, title, year, kind, poster, description FROM {SCHEMA}.titles
            WHERE lower(title) LIKE %s ORDER BY (lower(title) = %s) DESC, updated_at DESC LIMIT %s''',
        ('%' + text.casefold().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%', text.casefold(), limit)).fetchall())
    return [dict(zip(('node_id', 'title', 'year', 'kind', 'poster', 'description'), r)) for r in rows or []]


def checked_titles(topic_ids, answer, limit=60):
    """Titles whose cached content warnings answer every one of topic_ids with answer (Yes, No or Mixed).

    Only titles checked here recently: their warnings are cached a week, never fetched ahead.
    Returns (titles, how many titles have cached warnings at all). Each title lists its votes per topic.
    """
    topics = [str(int(t)) for t in list(dict.fromkeys(topic_ids))[:10]]
    if not topics:
        return [], 0
    params = {'a': answer, 'n': limit}
    conditions = []
    for i, topic in enumerate(topics):
        params[f't{i}'] = topic
        conditions.append(f"c.value->'verdicts'->%(t{i})s->>'answer' = %(a)s")
    def work(conn):
        rows = conn.execute(f'''SELECT DISTINCT ON (t.node_id) t.node_id, t.title, t.year, t.kind, t.poster, c.value->'verdicts'
            FROM {SCHEMA}.cache c JOIN {SCHEMA}.titles t ON t.imdb_id = (c.key::jsonb->>0)
            WHERE c.kind = 'warnings' AND c.expires_at > now() AND {' AND '.join(conditions)}
            ORDER BY t.node_id LIMIT %(n)s''', params).fetchall()
        total = conn.execute(f'''SELECT count(*) FROM {SCHEMA}.cache WHERE kind = 'warnings' AND expires_at > now()
            AND (value->>'found')::boolean''').fetchone()[0]
        return rows, total
    found = _run(work)
    if not found:
        return [], 0
    rows, total = found
    titles = []
    for node_id, title, year, kind, poster, verdicts in rows:
        votes = [{'name': verdicts[t].get('name', ''), 'yes': verdicts[t].get('yes'), 'no': verdicts[t].get('no')} for t in topics]
        titles.append({'node_id': node_id, 'title': title, 'year': year, 'kind': kind, 'poster': poster, 'votes': votes})
    return sorted(titles, key=lambda t: t['title'].casefold()), total


def search_people(text, limit=4):
    """Actors and directors in cached credits whose name contains text, most titles first."""
    pattern = '%' + text.casefold().replace('\\', '\\\\').replace('%', '\\%').replace('_', '\\_') + '%'
    rows = _run(lambda conn: conn.execute(f'''
        SELECT p->>'id', max(p->>'name'), role, count(*) FROM (
          SELECT jsonb_array_elements(value->'cast') AS p, 'ACTOR' AS role FROM {SCHEMA}.cache WHERE kind = 'credits' AND expires_at > now()
          UNION ALL
          SELECT jsonb_array_elements(value->'directors'), 'DIRECTOR' FROM {SCHEMA}.cache WHERE kind = 'credits' AND expires_at > now()
        ) people WHERE lower(p->>'name') LIKE %s AND p->>'id' ~ '^[0-9]{{1,12}}$'
        GROUP BY p->>'id', role ORDER BY count(*) DESC, max(p->>'name') LIMIT %s''', (pattern, limit)).fetchall())
    return [{'id': r[0], 'name': r[1], 'role': r[2], 'titles': r[3]} for r in rows or []]


# ── Encoding cached values ──
# Some cached values use types JSON cannot keep (sets, tuple or int keys). Each kind that
# is stored says how to encode and decode; anything else stays in memory only.
def _plain(value):
    return value


def _cast_details_out(value):
    return {e: {**p, 'names': sorted(p['names'])} for e, p in value.items()}


def _cast_details_in(value):
    return {e: {**p, 'names': set(p['names'])} for e, p in value.items()}


CODECS = {
    'credits': (_plain, _plain), 'similar': (_plain, _plain), 'facts': (_plain, _plain),
    'origin-title': (_plain, _plain), 'origin-wikidata': (_plain, _plain), 'episodes': (_plain, _plain),
    'writers': (_plain, _plain), 'person': (_plain, _plain), 'cast-photos': (_plain, _plain),
    'cast-known-fallback': (_plain, _plain), 'warning-topics': (_plain, _plain), 'ratings': (_plain, _plain),
    'cast-details': (_cast_details_out, _cast_details_in),
    'cast-roles': (lambda v: {f'{e}|{i}': r for (e, i), r in v.items()},
                   lambda v: {tuple(k.split('|', 1)): r for k, r in v.items()}),
    'warnings': (lambda v: {**v, 'verdicts': {str(k): x for k, x in v.get('verdicts', {}).items()}},
                 lambda v: {**v, 'verdicts': {int(k): x for k, x in v.get('verdicts', {}).items()}}),
}


def cache_key(key):
    """('similar', 'tm10') -> ('similar', '["tm10"]'); None for kinds that are not stored."""
    if not isinstance(key, tuple) or not key or key[0] not in CODECS:
        return None
    return key[0], json.dumps(list(key[1:]), separators=(',', ':'))


def load(key):
    found = cache_key(key)
    if not found:
        return None
    value = get(*found)
    if value is None:
        return None
    try:
        return CODECS[found[0]][1](value)
    except Exception:
        return None


def save(key, value, ttl):
    """Store a value (in the background) only if it reads back identical; otherwise it stays in memory only."""
    _later(_save, key, value, ttl)


def _save(key, value, ttl):
    found = cache_key(key)
    if not found or not enabled():
        return None
    encode, decode = CODECS[found[0]]
    try:
        encoded = encode(value)
        if decode(json.loads(json.dumps(encoded))) != value:
            return None
    except Exception:
        return None
    return put(found[0], found[1], encoded, ttl)
