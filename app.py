#!/usr/bin/env python3
from __future__ import annotations

from collections import defaultdict
from collections import OrderedDict
from datetime import date, timedelta
from functools import lru_cache
import math
import os
import re
from concurrent.futures import ThreadPoolExecutor
import hashlib
import hmac
import json
from threading import Lock
import time
from typing import Iterable
from urllib.parse import urlencode, urlsplit

from flask import Flask, jsonify, redirect, render_template, request, send_from_directory, session, url_for
from itsdangerous import BadSignature, URLSafeSerializer
from simplejustwatchapi import details, offers_for_countries, providers, search
from simplejustwatchapi.exceptions import JustWatchApiError, JustWatchHttpError
import people
import store

app = Flask(__name__)
DEFAULT_SEARCH_COUNTRY = "US"
DEFAULT_LANGUAGE = "en"
APP_PASSWORD = os.getenv("MSNO_PASSWORD", "").strip()
OFFERS_CACHE_TTL_SECONDS = int(os.getenv("MSNO_OFFERS_CACHE_TTL_SECONDS", "3600"))
app.secret_key = os.getenv("MSNO_SECRET_KEY", "msno-dev-secret-change-me")
app.config["SESSION_PERMANENT"] = True
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=365)
# Carries saved preferences into an installed app, which on iPhone has its own cookies.
_install_signer = URLSafeSerializer(app.secret_key, salt="msno-install-preferences")

_OFFERS_CACHE: dict[tuple[str, str, tuple[str, ...]], tuple[float, dict[str, list]]] = {}
_PROVIDER_CACHE: dict[str, tuple[float, dict[str, str]]] = {}
_RATINGS_CACHE: OrderedDict[str, tuple[float, dict]] = OrderedDict()
_RATINGS_LOCK = Lock()
_METADATA_POOL = ThreadPoolExecutor(max_workers=4)
ORIGIN_WAIT_SECONDS = 2.5
# Language-match tiers, best first. Each is decided from a single offer.
MATCH_FULL, MATCH_ORIGINAL, MATCH_PARTIAL, MATCH_LIKELY, MATCH_NONE = 4, 3, 2, 1, 0
RATINGS_CACHE_TTL_SECONDS = 86400
LANGUAGE_NAMES = dict(EN="English", FI="Finnish", SV="Swedish", NO="Norwegian", DA="Danish", DE="German", FR="French", ES="Spanish", IT="Italian", PT="Portuguese", NL="Dutch", ET="Estonian", LV="Latvian", LT="Lithuanian", PL="Polish", CS="Czech", SK="Slovak", HU="Hungarian", RO="Romanian", BG="Bulgarian", EL="Greek", TR="Turkish", RU="Russian", UK="Ukrainian", AR="Arabic", HE="Hebrew", HI="Hindi", JA="Japanese", KO="Korean", ZH="Chinese", TH="Thai", ID="Indonesian", MS="Malay", VI="Vietnamese", TA="Tamil", TE="Telugu")
# Names for codes seen in offers but not offered as choices in the preferences picker.
DISPLAY_LANGUAGE_NAMES = {**LANGUAGE_NAMES, **dict(CA="Catalan", HR="Croatian", IS="Icelandic", NB="Norwegian Bokmål", NN="Norwegian Nynorsk", SL="Slovenian", SR="Serbian", BS="Bosnian", MK="Macedonian", SQ="Albanian", EU="Basque", GL="Galician", CY="Welsh", GA="Irish", FA="Persian", UR="Urdu", BN="Bengali", ML="Malayalam", KN="Kannada", MR="Marathi", GU="Gujarati", PA="Punjabi", TL="Tagalog", FIL="Filipino", KM="Khmer", LO="Lao", MY="Burmese", KA="Georgian", HY="Armenian", AZ="Azerbaijani", KK="Kazakh", MN="Mongolian", AF="Afrikaans", SW="Swahili", ZU="Zulu", LA="Latin", BE="Belarusian", YUE="Cantonese", CMN="Mandarin")}

JUSTWATCH_COUNTRIES = {
    "AR", "AT", "AU", "BE", "BR", "BG", "CA", "CH", "CL", "CO", "CZ", "DE", "DK",
    "EC", "EE", "ES", "FI", "FR", "GB", "GR", "HU", "ID", "IE", "IN", "IT", "JP",
    "KR", "LT", "LU", "LV", "MX", "MY", "NL", "NO", "NZ", "PE", "PH", "PL", "PT",
    "RO", "RU", "SE", "SG", "SK", "TH", "TR", "US", "VE", "ZA",
}

COUNTRY_NAMES = {
    "AR": "Argentina", "AT": "Austria", "AU": "Australia", "BE": "Belgium",
    "BG": "Bulgaria", "BR": "Brazil", "CA": "Canada", "CH": "Switzerland",
    "CL": "Chile", "CO": "Colombia", "CZ": "Czech Republic", "DE": "Germany",
    "DK": "Denmark", "EC": "Ecuador", "EE": "Estonia", "ES": "Spain",
    "FI": "Finland", "FR": "France", "GB": "United Kingdom", "GR": "Greece",
    "HU": "Hungary", "ID": "Indonesia", "IE": "Ireland", "IN": "India",
    "IT": "Italy", "JP": "Japan", "KR": "South Korea", "LT": "Lithuania",
    "LU": "Luxembourg", "LV": "Latvia", "MX": "Mexico", "MY": "Malaysia",
    "NL": "Netherlands", "NO": "Norway", "NZ": "New Zealand", "PE": "Peru",
    "PH": "Philippines", "PL": "Poland", "PT": "Portugal", "RO": "Romania",
    "RU": "Russia", "SE": "Sweden", "SG": "Singapore", "SK": "Slovakia",
    "TH": "Thailand", "TR": "Turkey", "US": "United States", "VE": "Venezuela",
    "ZA": "South Africa",
}

# Display order — FI/Nordics first, then Europe, Americas, APAC.
COUNTRY_DISPLAY_ORDER = [
    "FI", "SE", "NO", "DK", "EE", "LV", "LT",
    "GB", "IE", "DE", "AT", "CH", "NL", "BE", "LU",
    "FR", "ES", "PT", "IT", "GR",
    "PL", "CZ", "SK", "HU", "RO", "BG", "TR", "RU",
    "US", "CA", "MX", "BR", "AR", "CL", "CO", "PE", "EC", "VE",
    "AU", "NZ", "JP", "KR", "IN", "ID", "MY", "PH", "SG", "TH", "ZA",
]
COUNTRY_ORDER_INDEX = {code: idx for idx, code in enumerate(COUNTRY_DISPLAY_ORDER)}

LANGUAGE_TO_FLAG_COUNTRY = {
    "EN": "US", "ES": "ES", "FI": "FI", "SV": "SE", "DA": "DK", "NO": "NO",
    "NL": "NL", "DE": "DE", "FR": "FR", "IT": "IT", "PT": "PT", "PL": "PL",
    "CS": "CZ", "SK": "SK", "HU": "HU", "RO": "RO", "TR": "TR", "ID": "ID",
    "TH": "TH", "MS": "MY", "JA": "JP", "KO": "KR", "ZH": "CN",
}


def country_sort_key(code: str) -> tuple[int, str]:
    upper = code.upper()
    return (COUNTRY_ORDER_INDEX.get(upper, 999), upper)


def country_flag(code: str) -> str:
    upper = (code or "").upper()
    if len(upper) != 2 or not upper.isalpha():
        return upper
    return "".join(chr(127397 + ord(ch)) for ch in upper)


def language_flag(language_code: str) -> str:
    lang = (language_code or "").strip().upper()
    if not lang:
        return ""
    country = LANGUAGE_TO_FLAG_COUNTRY.get(lang)
    if country:
        return country_flag(country)
    if len(lang) >= 2 and lang[:2].isalpha():
        return country_flag(lang[:2])
    return ""


def base_language(code: str) -> str:
    """'en-GB', 'en_US' and 'EN' are all English: regional variants count as the language."""
    return re.split(r"[-_]", (code or "").strip(), maxsplit=1)[0].upper()


def is_preferred_language(language_code: str) -> bool:
    lang = (language_code or "").strip().upper()
    return lang == "FI" or lang.startswith("EN")


def is_english_language(language_code: str) -> bool:
    lang = (language_code or "").strip().upper()
    return lang.startswith("EN")


def is_finnish_language(language_code: str) -> bool:
    return (language_code or "").strip().upper() == "FI"


def language_sort_key(language_code: str) -> tuple[int, str]:
    lang = (language_code or "").strip().upper()
    if lang == "FI":
        return (0, lang)
    if lang.startswith("EN"):
        return (1, lang)
    return (2, lang)


def monetization_label(value: str) -> str:
    key = (value or "").strip().upper()
    labels = {
        "FLATRATE": "Subscription",
        "ADS": "Free (Ads)",
        "FREE": "Free",
        "RENT": "Rent",
        "BUY": "Buy",
    }
    return labels.get(key, key.title() if key else value)


def extract_poster_url(poster) -> str:
    if not poster:
        return ""
    if isinstance(poster, str):
        return poster
    if isinstance(poster, dict):
        for key in ("url", "src", "poster_url"):
            value = poster.get(key)
            if isinstance(value, str) and value:
                return value
        return ""
    for attr in ("url", "src", "poster_url"):
        value = getattr(poster, attr, None)
        if isinstance(value, str) and value:
            return value
    return ""


def normalize_icon_url(url: str) -> str:
    value = (url or "").strip()
    if not value:
        return ""
    if value.startswith("//"):
        return f"https:{value}"
    return value


def svc_initials(name: str) -> str:
    """Two-letter mark used in service tiles."""
    cleaned = "".join(ch for ch in (name or "") if ch.isalpha() or ch == " ")
    words = cleaned.split()
    if not words:
        return "?"
    if len(words) == 1:
        return words[0][:2].upper()
    return (words[0][0] + words[1][0]).upper()


def country_highlight(audio_languages, subtitle_languages) -> str:
    """Class suffix added to per-country detail boxes."""
    audio = {(l or "").upper() for l in (audio_languages or [])}
    subs = {(l or "").upper() for l in (subtitle_languages or [])}
    if "FI" in subs:
        return "has-fi-subs"
    if "EN" in audio and "EN" in subs:
        return "has-en-pair"
    return ""


def country_detail_priority(audio_languages: list[str], subtitle_languages: list[str]) -> int:
    audio = {(l or "").upper() for l in (audio_languages or [])}
    subs = {(l or "").upper() for l in (subtitle_languages or [])}
    has_pref_audio = any(is_finnish_language(a) or is_english_language(a) for a in audio)
    has_fi_subs = any(is_finnish_language(s) for s in subs)
    has_en_subs = any(is_english_language(s) for s in subs)
    # 0: preferred audio + Finnish subtitles
    if has_pref_audio and has_fi_subs:
        return 0
    # 1: preferred audio + English subtitles only (no Finnish subs)
    if has_pref_audio and has_en_subs and not has_fi_subs:
        return 1
    # 2: everything else
    return 2


def resolve_node_id(entry) -> str:
    candidate = getattr(entry, "entry_id", None) or getattr(entry, "node_id", None)
    if candidate:
        return str(candidate)
    fallback = getattr(entry, "object_id", None)
    if fallback is None:
        raise ValueError("Could not determine entry node ID for selected result.")
    return str(fallback)


def _rating_number(value, maximum, allow_zero=True):
    if isinstance(value, bool) or value is None:
        return None
    try:
        value = float(value)
    except (ValueError, TypeError, OverflowError):
        return None
    if not math.isfinite(value) or value < 0 or value > maximum or (value == 0 and not allow_zero):
        return None
    return value


def _ratings_from_entry(entry) -> dict:
    scoring = getattr(entry, "scoring", None)
    imdb = _rating_number(getattr(scoring, "imdb_score", None), 10, allow_zero=False)
    tomatoes = _rating_number(getattr(scoring, "tomatometer", None), 100)
    votes = getattr(scoring, "imdb_votes", None)
    imdb_id = getattr(entry, "imdb_id", None) or ""
    imdb_ok = bool(re.fullmatch(r"tt[0-9]{7,12}", imdb_id))
    # Age rating as JustWatch reports it for the US ("R", "TV-14"); plain text only.
    age = str(getattr(entry, "age_certification", None) or "").strip()
    age = age if re.fullmatch(r"[A-Za-z0-9][A-Za-z0-9+\-. ]{0,11}", age) else None
    source_url = getattr(entry, "url", None) or ""
    try:
        source = urlsplit(source_url)
        if source.scheme != "https" or source.netloc.lower() not in {"justwatch.com", "www.justwatch.com"}:
            source_url = None
    except ValueError:
        source_url = None
    return {
        "imdb": imdb,
        "imdb_votes": votes if isinstance(votes, int) and not isinstance(votes, bool) and votes > 0 else None,
        "imdb_url": f"https://www.imdb.com/title/{imdb_id}/" if imdb_ok else None,
        "age": age, "age_country": DEFAULT_SEARCH_COUNTRY,
        # IMDb's parents guide: sex & nudity, violence, profanity, drugs and frightening scenes.
        "parents_url": f"https://www.imdb.com/title/{imdb_id}/parentalguide/" if imdb_ok else None,
        "tomatometer": int(tomatoes) if tomatoes is not None else None,
        "source_url": source_url,
        "checked": time.strftime("%d %b %Y", time.gmtime()),
        "temporary_failure": False,
    }


def _cache_ratings(node_id: str, ratings: dict, ttl=RATINGS_CACHE_TTL_SECONDS):
    if not ratings.get("temporary_failure"):
        store.save(("ratings", node_id), ratings, ttl)
    with _RATINGS_LOCK:
        _RATINGS_CACHE[node_id] = (time.time() + ttl, ratings)
        _RATINGS_CACHE.move_to_end(node_id)
        while len(_RATINGS_CACHE) > 256:
            _RATINGS_CACHE.popitem(last=False)


def _cached_ratings(node_id: str):
    with _RATINGS_LOCK:
        cached = _RATINGS_CACHE.get(node_id)
        if cached and time.time() < cached[0]:
            _RATINGS_CACHE.move_to_end(node_id)
            return cached[1]
        _RATINGS_CACHE.pop(node_id, None)
    stored = store.load(("ratings", node_id))  # Survives restarts.
    if stored is not None:
        with _RATINGS_LOCK:
            _RATINGS_CACHE[node_id] = (time.time() + 3600, stored)
    return stored


# ── Background warm-up ──
# Titles listed on a page (search results, similar titles, filmographies) are fetched
# in the background, gently, so opening one is quick. Only with the database on: otherwise
# the work is lost at the next restart. DoesTheDogDie is never fetched ahead (their terms,
# and the monthly quota), nor the heavy Wikidata cast lookup (their per-minute limits).
_WARMER = ThreadPoolExecutor(max_workers=1, thread_name_prefix="msno-warm")
_WARM_SEEN: OrderedDict[str, float] = OrderedDict()
_WARM_LOCK = Lock()
WARM_PER_LIST = 12
WARM_QUEUE_MAX = 60
WARM_PAUSE_SECONDS = 1.0
_warm_queued = [0]


def warm_titles(node_ids):
    if not store.enabled():
        return
    now = time.time()
    with _WARM_LOCK:
        fresh = []
        for node_id in node_ids:
            if (not isinstance(node_id, str) or not re.fullmatch(r"(?:tm|ts)[0-9]{1,12}", node_id)
                    or _WARM_SEEN.get(node_id, 0) > now - 86400 or node_id in fresh):
                continue
            fresh.append(node_id)
        fresh = fresh[:min(WARM_PER_LIST, WARM_QUEUE_MAX - _warm_queued[0])]
        for node_id in fresh:
            _WARM_SEEN[node_id] = now
            _WARM_SEEN.move_to_end(node_id)
        while len(_WARM_SEEN) > 2000:
            _WARM_SEEN.popitem(last=False)
        _warm_queued[0] += len(fresh)
    for node_id in fresh:
        _WARMER.submit(_warm_one, node_id)


def _warm_one(node_id):
    try:
        time.sleep(WARM_PAUSE_SECONDS)  # Gentle on the sources.
        if _cached_ratings(node_id) is None:
            try:
                entry = details(node_id, country=DEFAULT_SEARCH_COUNTRY, language=DEFAULT_LANGUAGE)
                if resolve_node_id(entry) == node_id:
                    _cache_ratings(node_id, _ratings_from_entry(entry))
                    store.save_titles([{"node_id": node_id, "imdb_id": getattr(entry, "imdb_id", None), "title": entry.title,
                                        "year": entry.release_year, "kind": entry.object_type,
                                        "poster": extract_poster_url(getattr(entry, "poster", None)),
                                        "description": (getattr(entry, "short_description", "") or "").strip()}])
            except (JustWatchApiError, JustWatchHttpError, ValueError, TypeError, AttributeError):
                pass
        for warm in (people.title_credits, people.title_facts):
            try:
                warm(node_id)
            except (people.MetadataUnavailable, ValueError):
                pass
    except Exception:  # Never let a background task fail loudly.
        pass
    finally:
        with _WARM_LOCK:
            _warm_queued[0] -= 1


def search_result_rows(entries):
    rows = []
    for i, entry in enumerate(entries, start=1):
        node_id = resolve_node_id(entry)
        _cache_ratings(node_id, _ratings_from_entry(entry))
        rows.append({
            "index": i, "title": entry.title, "year": entry.release_year or "?",
            "object_type": entry.object_type,
            "poster_url": extract_poster_url(getattr(entry, "poster", None)),
            "description": (getattr(entry, "short_description", "") or "").strip(),
            "entry_id": getattr(entry, "entry_id", ""), "object_id": getattr(entry, "object_id", ""),
        })
    store.save_titles([{"node_id": resolve_node_id(e), "imdb_id": getattr(e, "imdb_id", None), "title": e.title,
                        "year": e.release_year, "kind": e.object_type, "poster": r["poster_url"], "description": r["description"]}
                       for e, r in zip(entries, rows)])
    warm_titles([resolve_node_id(e) for e in entries])
    for row, e in zip(rows, entries):
        row["node_id"] = resolve_node_id(e)
    return rows


@app.route("/api/ratings/<node_id>")
def title_ratings(node_id):
    if not re.fullmatch(r"(?:tm|ts)[0-9]{1,12}", node_id):
        return jsonify(error="Invalid title."), 400
    ratings = _cached_ratings(node_id)
    if ratings is None:
        try:
            entry = details(node_id, country=DEFAULT_SEARCH_COUNTRY, language=DEFAULT_LANGUAGE)
            if resolve_node_id(entry) != node_id:
                raise ValueError("Title identity mismatch")
            ratings = _ratings_from_entry(entry)
            _cache_ratings(node_id, ratings)
        except (JustWatchApiError, JustWatchHttpError, ValueError, TypeError, AttributeError):
            ratings = {"imdb": None, "imdb_votes": None, "imdb_url": None, "tomatometer": None,
                       "source_url": None, "checked": None, "temporary_failure": True}
            _cache_ratings(node_id, ratings, ttl=300)
    response = app.make_response(render_template("ratings.html", ratings=ratings))
    response.headers["Cache-Control"] = "no-store"
    return response


def _local_return(value, fallback="/"):
    value = value or fallback
    try:
        parsed = urlsplit(value)
    except ValueError:
        return fallback
    return value if value.startswith("/") and not value.startswith("//") and not parsed.scheme and not parsed.netloc and "\\" not in value else fallback


@app.route("/api/credits/<node_id>")
def title_people(node_id):
    try:
        credits = people.title_credits(node_id)
    except ValueError:
        return jsonify(error="Invalid title."), 400
    except people.MetadataUnavailable:
        return jsonify(error="Cast and crew temporarily unavailable."), 503
    response = app.make_response(render_template("credits.html", credits=credits, node_id=node_id,
                        warnings_enabled=people.warnings_enabled(),
                        return_to=_local_return(request.args.get("return_to"))))
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/episodes/<node_id>")
def series_episodes(node_id):
    try:
        episodes = people.episode_dates(node_id)
    except ValueError:
        return jsonify(error="Invalid series."), 400
    except people.MetadataUnavailable:
        return jsonify(error="Episode dates temporarily unavailable."), 503
    today = date.today()
    days_to_next = (date.fromisoformat(episodes["next"]["date"]) - today).days if episodes and episodes.get("next") else None
    response = app.make_response(render_template("episodes.html", episodes=episodes, today=today, days_to_next=days_to_next))
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/similar/<node_id>")
def similar_titles(node_id):
    try:
        titles = people.similar_titles(node_id)
        warm_titles([t["node_id"] for t in titles])
    except ValueError:
        return jsonify(error="Invalid title."), 400
    except people.MetadataUnavailable:
        return jsonify(error="Similar titles temporarily unavailable."), 503
    response = app.make_response(render_template("similar.html", titles=titles,
                                 back=_local_return(request.args.get("back"))))
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/facts/<node_id>")
def title_facts(node_id):
    """Quick facts for the "other fun" section; empty when Wikidata has none."""
    try:
        facts = people.title_facts(node_id)
    except ValueError:
        return jsonify(error="Invalid title."), 400
    except people.MetadataUnavailable:
        return jsonify(error="Facts temporarily unavailable."), 503
    response = app.make_response(render_template("facts.html", facts=facts))
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/warnings/<node_id>")
def content_warnings(node_id):
    """Community content warnings (DoesTheDogDie), loaded when their toggle opens."""
    try:
        warnings = people.content_warnings(node_id, session.get("preferences", {}).get("warnings", []))
    except ValueError:
        return jsonify(error="Invalid title."), 400
    except people.MetadataUnavailable:
        return jsonify(error="Content warnings temporarily unavailable."), 503
    if warnings and warnings.get("found"):
        _remember_title(node_id)  # So "titles checked here" can name it.
    response = app.make_response(render_template("warnings.html", warnings=warnings))
    response.headers["Cache-Control"] = "no-store"
    return response


def _remember_title(node_id):
    try:
        credits = people.title_credits(node_id)  # Usually cached: the cast loaded with the page.
    except (people.MetadataUnavailable, ValueError):
        return
    if credits.get("title") and credits.get("imdb_id"):
        store.save_titles([{"node_id": node_id, "imdb_id": credits["imdb_id"], "title": credits["title"],
                            "kind": "SHOW" if credits.get("is_series") else "MOVIE"}])


@app.route("/api/warning-badges")
def warning_badges():
    """Your picked warnings for the first few search results."""
    chosen = session.get("preferences", {}).get("warnings", [])
    ids = [i for i in request.args.get("ids", "").split(",") if re.fullmatch(r"(?:tm|ts)[0-9]{1,12}", i)][:5]
    if not chosen or not people.warnings_enabled():
        return jsonify(badges={})
    response = jsonify(badges=people.warning_badges(ids, chosen))
    response.headers["Cache-Control"] = "no-store"
    return response


def _warning_search_args(args):
    """Chosen content-warning topic IDs (at most 10) and the answer wanted (No: not in it, Yes: in it)."""
    chosen = []
    for value in args.getlist("topic")[:10]:
        if value.isdigit() and 0 < int(value) < 100000 and int(value) not in chosen:
            chosen.append(int(value))
    answer = args.get("answer", "No")
    return chosen, (answer if answer in {"Yes", "No"} else "No")


@app.route("/checked")
def checked_titles():
    """Old link: the warning search is part of the main search now."""
    chosen, answer = _warning_search_args(request.args)
    return redirect(url_for("index", action="search", topic=chosen, answer=answer) if chosen else url_for("index"))


@app.route("/api/warning-check")
def warning_check():
    """Check listed titles against chosen warnings: pass, fail, or unknown (mixed or too few votes)."""
    chosen, answer = _warning_search_args(request.args)
    # JustWatch IDs, or IMDb IDs for Wikidata filmographies. 12 at most: 2 DoesTheDogDie requests per new title.
    ids = [i for i in request.args.get("ids", "").split(",") if re.fullmatch(r"(?:tm|ts)[0-9]{1,12}|tt[0-9]{7,12}", i)][:12]
    if not chosen or not people.warnings_enabled():
        return jsonify(results={})
    response = jsonify(results=people.warning_check(ids, chosen, answer, limit=12))
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/suggest-people")
def suggest_people():
    """People for the search box while typing; a separate request so titles never wait for it."""
    query = " ".join(request.args.get("q", "").split())[:80]
    people_found = people.search_people(query) if len(query) >= 2 else []
    for p in people_found:
        p["url"] = url_for("person_view", source=p["source"], person_id=p["id"], role=p["role"], name=p["name"], return_to="/")
    response = jsonify(people=[{k: p[k] for k in ("name", "role", "description", "url")} for p in people_found])
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/warning-topics")
def warning_topics():
    """All content-warning topics, for the searchable list in preferences."""
    try:
        topics = people.warning_topics()
    except people.MetadataUnavailable:
        return jsonify(topics=[], error="Content warning topics temporarily unavailable."), 503
    return jsonify(topics=topics)


_SUGGESTIONS: dict[str, tuple[float, list]] = {}


@app.route("/api/suggest")
def suggest_titles():
    """A few titles for the search box while typing."""
    query = " ".join(request.args.get("q", "").split())[:100]
    if len(query) < 2:
        return jsonify(titles=[])
    key = query.casefold()
    hit = _SUGGESTIONS.get(key)
    if hit and hit[0] > time.time():
        rows = hit[1]
    else:
        try:
            entries = search(title=query, country=DEFAULT_SEARCH_COUNTRY, language=DEFAULT_LANGUAGE, count=6)
        except (JustWatchApiError, JustWatchHttpError):
            # JustWatch down: suggest titles seen here before, if the database has any.
            seen = [{"node_id": t["node_id"], "title": t["title"], "year": t["year"] or "", "type": t["kind"],
                     "poster": t["poster"], "description": t["description"] or ""} for t in store.search_titles(query, 6)]
            return (jsonify(titles=seen), 200) if seen else (jsonify(titles=[]), 503)
        rows = []
        for entry in entries:
            try:
                node_id = resolve_node_id(entry)
            except ValueError:
                continue
            rows.append({"node_id": node_id, "title": entry.title, "year": entry.release_year or "",
                         "type": entry.object_type, "poster": extract_poster_url(getattr(entry, "poster", None)),
                         "description": (getattr(entry, "short_description", "") or "").strip()})
        store.save_titles([{**r, "kind": r["type"], "year": r["year"] or None} for r in rows])
        if len(_SUGGESTIONS) > 500:
            _SUGGESTIONS.clear()
        _SUGGESTIONS[key] = (time.time() + 600, rows)
    response = jsonify(titles=rows)
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/api/cast-details/<node_id>")
def actor_details(node_id):
    try:
        response = jsonify(actors=people.cast_details(node_id))
    except ValueError:
        return jsonify(error="Invalid title."), 400
    except people.MetadataUnavailable:
        return jsonify(error="Actor photos temporarily unavailable."), 503
    response.headers["Cache-Control"] = "no-store"
    return response


@app.route("/people/<source>/<person_id>")
def person_view(source, person_id):
    role = request.args.get("role", "ACTOR")
    return_to = _local_return(request.args.get("return_to"))
    origin = request.args.get("origin", "")
    excluded = request.args.get("exclude", origin)
    name = request.args.get("name", "This person")[:200]
    try:
        page = int(request.args.get("page", "0"))
        data = people.person_titles(person_id, source, role, page, exclude=excluded)
        name = data["name"] or name
        # Content warnings chosen in the search box carry over: the titles are filtered after the page loads.
        warning_topics, warning_answer = _warning_search_args(request.args) if people.warnings_enabled() else ([], "No")
        try:
            topic_names = {t["id"]: t["name"] for t in people.warning_topics()} if warning_topics else {}
        except people.MetadataUnavailable:
            topic_names = {}
        listed = [t for t in data["titles"] if t.get("node_id")]
        store.save_titles([{**t, "kind": t.get("type"), "year": int(t["year"]) if str(t.get("year")).isdigit() else None}
                           for t in listed])
        warm_titles([t["node_id"] for t in listed])
        return render_template("person.html", person_name=name, data=data, role=role, page=page,
                   source=source, person_id=person_id, origin=origin, exclude=excluded, return_to=return_to,
                   back_url=request.full_path.rstrip("?"), error=None, warning_topics=warning_topics,
                   warning_answer=warning_answer, warning_names=[topic_names.get(t, f"warning {t}") for t in warning_topics],
                   unfiltered_url=url_for("person_view", source=source, person_id=person_id, role=role, name=name,
                                          origin=origin, exclude=excluded, return_to=return_to, page=page))
    except ValueError:
        return render_template("person.html", person_name=name, data=None, error="This person link is not valid.", return_to=return_to), 400
    except people.MetadataUnavailable:
        return render_template("person.html", person_name=name, data=None,
                   error="Filmography is temporarily unavailable. Please try again later.",return_to=return_to), 503


@lru_cache(maxsize=256)
def _resolve_imdb(imdb_id, title, kind):
    for entry in search(title=title, country=DEFAULT_SEARCH_COUNTRY, language=DEFAULT_LANGUAGE, count=20):
        if entry.imdb_id == imdb_id and (entry.object_type == kind or kind == "ANY" and entry.object_type in {"MOVIE", "SHOW"}):
            return entry
    raise ValueError("Exact title not found")


@app.route("/resolve/<imdb_id>")
def resolve_related(imdb_id):
    title = request.args.get("title", "")[:200]
    kind = request.args.get("type", "MOVIE")
    back = _local_return(request.args.get("back"))
    if not re.fullmatch(r"tt[0-9]{7,12}", imdb_id) or not title or kind not in {"MOVIE", "SHOW", "ANY"}:
        return jsonify(error="Invalid related title."), 400
    try:
        entry = _resolve_imdb(imdb_id, title, kind)
        _cache_ratings(resolve_node_id(entry), _ratings_from_entry(entry))
        return redirect(url_for("index", action="availability", selected_node_id=resolve_node_id(entry),
                 selected_title=entry.title, selected_object_type=entry.object_type,
                 selected_description=entry.short_description, selected_poster_url=extract_poster_url(entry.poster), back=back))
    except (ValueError, JustWatchApiError, JustWatchHttpError):
        return render_template("person.html",person_name=title, data=None,return_to=back,
                   error="Could not find this exact title in the streaming catalog. No different title was selected."), 404


def fetch_offers(node_id: str, language: str, countries: Iterable[str]) -> dict[str, list]:
    countries_set = {code.upper() for code in countries}
    cache_key = (node_id, language, tuple(sorted(countries_set)))
    now = time.time()
    cached = _OFFERS_CACHE.get(cache_key)
    if cached and now - cached[0] < OFFERS_CACHE_TTL_SECONDS:
        return cached[1]
    # Use full offer set so audio/subtitle metadata is not lost to "best offer" pruning.
    result = offers_for_countries(node_id, countries_set, language=language, best_only=False)
    _OFFERS_CACHE[cache_key] = (now, result)
    return result


def _provider_data_for_country(country: str) -> dict[str, str]:
    code = (country or DEFAULT_SEARCH_COUNTRY).upper()
    cached = _PROVIDER_CACHE.get(code)
    if cached and time.time() - cached[0] < 3600:
        return cached[1]
    try:
        entries = providers(code)
    except (JustWatchApiError, JustWatchHttpError):
        return {}
    data: dict[str, str] = {}
    for item in entries:
        name = item.name or item.short_name or item.technical_name
        if name:
            icon_url = normalize_icon_url(getattr(item, "icon", "") or "")
            if name not in data:
                data[name] = icon_url
            elif not data[name] and icon_url:
                data[name] = icon_url
    if data:
        _PROVIDER_CACHE[code] = (time.time(), data)
    return data


@lru_cache(maxsize=1)
def global_market_service_catalog() -> dict[str, str]:
    data: dict[str, str] = {}
    for country in COUNTRY_DISPLAY_ORDER:
        country_data = _provider_data_for_country(country)
        for name, icon_url in country_data.items():
            if name not in data:
                data[name] = icon_url
            elif not data[name] and icon_url:
                data[name] = icon_url
    return data


@lru_cache(maxsize=1)
def global_market_services() -> list[str]:
    return sorted(global_market_service_catalog().keys(), key=str.lower)


def extract_service_icons_from_offers(offers_by_country: dict[str, list]) -> dict[str, str]:
    icons: dict[str, str] = {}
    for offers in offers_by_country.values():
        for offer in offers:
            package = getattr(offer, "package", None)
            if package is None:
                continue
            name = package.name or package.short_name or package.technical_name
            if not name:
                continue
            icon_url = normalize_icon_url(getattr(package, "icon", "") or "")
            if name not in icons:
                icons[name] = icon_url
            elif not icons[name] and icon_url:
                icons[name] = icon_url
    return icons


def build_service_options(
    available_services: set[str],
    market_service_names: set[str],
    selected_services: set[str],
    market_service_icons: dict[str, str],
    available_service_icons: dict[str, str],
) -> list[dict[str, object]]:
    all_names = available_services | market_service_names | selected_services
    ordered = sorted(all_names, key=lambda n: (0 if n in available_services else 1, n.lower()))
    out = []
    for name in ordered:
        icon_url = available_service_icons.get(name) or market_service_icons.get(name, "")
        out.append({"name": name, "available": name in available_services, "icon_url": icon_url})
    return out


def group_services(
    offers_by_country: dict[str, list],
    selected_monetization_types: set[str] | None = None,
    selected_services: set[str] | None = None,
    selected_audio_languages: set[str] | None = None,
    selected_subtitle_languages: set[str] | None = None,
    preferred_audio_languages: set[str] | None = None,
    preferred_subtitle_languages: set[str] | None = None,
    preferred_services: set[str] | None = None,
    original_languages: set[str] | None = None,
) -> dict[str, dict[str, object]]:
    """Group offers into services with per-country language detail.

    Each service entry includes:
      countries:           list[str]   — country codes available
      audio_languages:     list[str]
      subtitle_languages:  list[str]
      monetization_types:  list[str]   — which offer types this service exposes
      by_country:          list[{country, audio_languages, subtitle_languages,
                                 highlight}]
    """
    service_to_countries: dict[str, set[str]] = defaultdict(set)
    service_to_audio_languages: dict[str, set[str]] = defaultdict(set)
    service_to_subtitle_languages: dict[str, set[str]] = defaultdict(set)
    service_to_monetizations: dict[str, set[str]] = defaultdict(set)
    service_to_icons: dict[str, str] = {}
    service_offer_details: dict[str, dict[str, dict[str, set[str]]]] = defaultdict(
        lambda: defaultdict(lambda: {"prices": set(), "presentations": set()})
    )
    # Cheapest offer of each type per country; prices are never compared across currencies.
    service_country_offers: dict[str, dict[str, dict[str, tuple[float, str]]]] = defaultdict(lambda: defaultdict(dict))
    service_country_audio: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    service_country_subtitles: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    preference_scores: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    # The preferred languages of the single best-matching offer, per service and country.
    best_matches: dict[str, dict[str, tuple]] = defaultdict(dict)
    preferred_audio_languages = preferred_audio_languages or set()
    preferred_subtitle_languages = preferred_subtitle_languages or set()
    preferred_services = preferred_services or set()
    original_languages = original_languages or set()
    wanted = int(bool(preferred_audio_languages)) + int(bool(preferred_subtitle_languages))

    def audio_sort(lang):
        return (lang not in preferred_audio_languages, language_sort_key(lang))

    def subtitle_sort(lang):
        return (lang not in preferred_subtitle_languages, language_sort_key(lang))

    for country, offers in offers_by_country.items():
        for offer in offers:
            monetization_type = (offer.monetization_type or "").upper()
            if selected_monetization_types is not None and monetization_type not in selected_monetization_types:
                continue
            audio_languages = {base_language(lang) for lang in (offer.audio_languages or []) if lang}
            subtitle_languages = {base_language(lang) for lang in (offer.subtitle_languages or []) if lang}
            if selected_audio_languages and not (audio_languages & selected_audio_languages):
                continue
            if selected_subtitle_languages and not (subtitle_languages & selected_subtitle_languages):
                continue
            package = offer.package
            if package is None:
                continue
            name = package.name or package.short_name or package.technical_name
            if not name:
                continue
            if selected_services and name not in selected_services:
                continue
            icon_url = normalize_icon_url(getattr(package, "icon", "") or "")

            cu = country.upper()
            # Score a single offer, so separate offers cannot invent a language pair.
            matched_audio = audio_languages & preferred_audio_languages
            matched_subtitles = subtitle_languages & preferred_subtitle_languages
            original_audio = set()
            if audio_languages or subtitle_languages:
                score = int(bool(matched_audio)) + int(bool(matched_subtitles))
                if wanted and score == wanted:
                    tier = MATCH_FULL
                elif preferred_audio_languages and matched_subtitles and audio_languages & original_languages:
                    # Original audio with my subtitles, e.g. Japanese anime with Finnish subtitles.
                    original_audio = audio_languages & original_languages
                    tier = MATCH_ORIGINAL
                else:
                    tier = MATCH_PARTIAL if score else MATCH_NONE
            else:
                # Languages not reported. The original soundtrack is almost always included.
                original_audio = original_languages & preferred_audio_languages
                tier = MATCH_LIKELY if original_audio else MATCH_NONE
            preference_scores[name][cu] = max(preference_scores[name][cu], tier)
            match = (tier, len(matched_audio) + len(matched_subtitles) + len(original_audio), matched_audio, matched_subtitles, original_audio)
            if match[:2] > best_matches[name].get(cu, (-1, 0))[:2]:
                best_matches[name][cu] = match
            service_to_countries[name].add(cu)
            service_to_audio_languages[name].update(audio_languages)
            service_to_subtitle_languages[name].update(subtitle_languages)
            if monetization_type:
                service_to_monetizations[name].add(monetization_type)
            if name not in service_to_icons:
                service_to_icons[name] = icon_url
            elif not service_to_icons[name] and icon_url:
                service_to_icons[name] = icon_url
            if monetization_type:
                price_value = getattr(offer, "price_value", None)
                price = (math.inf if price_value is None else price_value, offer.price_string or "")
                local_offers = service_country_offers[name][cu]
                local_offers[monetization_type] = min(price, local_offers.get(monetization_type, price))
                if offer.price_string:
                    service_offer_details[name][monetization_type]["prices"].add(offer.price_string)
                if offer.presentation_type:
                    service_offer_details[name][monetization_type]["presentations"].add(
                        offer.presentation_type
                    )
            service_country_audio[name][cu].update(audio_languages)
            service_country_subtitles[name][cu].update(subtitle_languages)

    result: dict[str, dict[str, object]] = {}
    # Sort services: subscription first (FLATRATE), then free, then rent, then buy, then alpha
    rank = {"FLATRATE": 0, "FREE": 1, "ADS": 2, "RENT": 3, "BUY": 4}

    def svc_sort_key(item):
        name, _ = item
        mts = service_to_monetizations.get(name, set())
        mt_rank = min((rank.get(m, 5) for m in mts), default=5)
        in_fi = 0 if "FI" in service_to_countries.get(name, set()) else 1
        return (name not in preferred_services, -max(preference_scores[name].values(), default=0), in_fi, mt_rank, name.lower())

    for service, countries in sorted(service_to_countries.items(), key=svc_sort_key):
        by_country = []
        for country in sorted(countries, key=country_sort_key):
            audio = sorted(service_country_audio.get(service, {}).get(country, set()), key=audio_sort)
            subs = sorted(service_country_subtitles.get(service, {}).get(country, set()), key=subtitle_sort)
            by_country.append({
                "country": country,
                "audio_languages": audio,
                "subtitle_languages": subs,
                "highlight": country_highlight(audio, subs),
                **_language_match(best_matches[service].get(country), audio_sort, subtitle_sort),
                "offers": [
                    {"monetization_type": mt, "label": monetization_label(mt),
                     "price": price if mt in {"RENT", "BUY"} else "",
                     "price_value": value if mt in {"RENT", "BUY"} and value != math.inf else None}
                    for mt, (value, price) in sorted(service_country_offers[service][country].items(),
                                                 key=lambda item: rank.get(item[0], 5))
                ],
            })
        by_country.sort(
            key=lambda c: (
                -preference_scores[service][c["country"]],
                country_detail_priority(c["audio_languages"], c["subtitle_languages"]),
                country_sort_key(c["country"]),
            )
        )
        offer_types = []
        for mt in sorted(service_to_monetizations.get(service, set()), key=lambda m: rank.get(m, 5)):
            details = service_offer_details.get(service, {}).get(mt, {"prices": set(), "presentations": set()})
            offer_types.append(
                {
                    "monetization_type": mt,
                    "label": monetization_label(mt),
                    "prices": sorted(details["prices"]),
                    "presentations": sorted(details["presentations"]),
                }
            )
        best = max(best_matches[service].values(), key=lambda m: m[:2], default=None)
        result[service] = {
            **_language_match(best, audio_sort, subtitle_sort),
            "countries": sorted(countries, key=country_sort_key),
            "audio_languages": sorted(service_to_audio_languages.get(service, set()), key=audio_sort),
            "subtitle_languages": sorted(service_to_subtitle_languages.get(service, set()), key=subtitle_sort),
            "preferred_language_match": max(preference_scores[service].values(), default=0) == MATCH_FULL,
            "monetization_types": sorted(service_to_monetizations.get(service, set()), key=lambda m: rank.get(m, 5)),
            "offer_types": offer_types,
            "icon_url": service_to_icons.get(service, ""),
            "by_country": by_country,
        }
    return result


def collect_filter_options(
    offers_by_country: dict[str, list],
) -> tuple[list[str], list[str], list[str], list[str]]:
    service_names: set[str] = set()
    monetization_types: set[str] = set()
    audio_languages: set[str] = set()
    subtitle_languages: set[str] = set()
    for offers in offers_by_country.values():
        for offer in offers:
            monetization = (offer.monetization_type or "").upper()
            if monetization:
                monetization_types.add(monetization)
            for lang in offer.audio_languages or []:
                if lang:
                    audio_languages.add(base_language(lang))
            for lang in offer.subtitle_languages or []:
                if lang:
                    subtitle_languages.add(base_language(lang))
            package = offer.package
            if package is None:
                continue
            name = package.name or package.short_name or package.technical_name
            if name:
                service_names.add(name)
    return (
        sorted(service_names),
        sorted(monetization_types),
        sorted(audio_languages, key=language_sort_key),
        sorted(subtitle_languages, key=language_sort_key),
    )


def _language_match(match, audio_sort, subtitle_sort) -> dict:
    """My languages found together in one offer, with its MATCH_* tier."""
    tier, _, audio, subtitles, original = match or (MATCH_NONE, 0, set(), set(), set())
    return {"preference_score": tier,
            "matched_audio": sorted(audio, key=audio_sort),
            "matched_subtitles": sorted(subtitles, key=subtitle_sort),
            "original_audio": sorted(original, key=audio_sort)}


def summarize_finland(availability: dict[str, dict[str, object]], preferred_services: set[str] | None = None) -> dict | None:
    """Pull out a Finland-specific summary used by the hero feature card."""
    if not availability:
        return None
    fi_services = []
    for name, info in availability.items():
        fi = next((c for c in info["by_country"] if c["country"] == "FI"), None)
        if not fi:
            continue
        fi_services.append({
            "name": name,
            "icon_url": info.get("icon_url", ""),
            "audio_languages": fi["audio_languages"],
            "subtitle_languages": fi["subtitle_languages"],
            "monetization_types": [o["monetization_type"] for o in fi["offers"]],
            "offers": fi["offers"],
            "preference_score": fi["preference_score"],
            "matched_audio": fi["matched_audio"],
            "matched_subtitles": fi["matched_subtitles"],
            "original_audio": fi["original_audio"],
        })
    # Within Finland, rank by the languages offered in Finland, after preferred services.
    preferred_services = preferred_services or set()
    # Unknown languages could still match, so they rank above known non-matches.
    fi_services.sort(key=lambda s: (s["name"] not in preferred_services, -s["preference_score"],
                                    bool(s["audio_languages"] or s["subtitle_languages"])))
    if not fi_services:
        return {"services": [], "audio_languages": [], "subtitle_languages": [], "cheapest": None}
    # Cheapest rental, else purchase, for the one-line summary. Finnish prices share a currency.
    cheapest = None
    for kind in ("RENT", "BUY"):
        priced = [(o["price_value"], o["price"]) for s in fi_services for o in s["offers"]
                  if o["monetization_type"] == kind and o["price_value"] is not None and o["price"]]
        if priced:
            cheapest = {"label": monetization_label(kind), "price": min(priced)[1]}
            break
    audio = sorted({l for s in fi_services for l in s["audio_languages"]})
    subs = sorted({l for s in fi_services for l in s["subtitle_languages"]})
    return {
        "services": fi_services,
        "audio_languages": audio,
        "subtitle_languages": subs,
        "cheapest": cheapest,
    }


def apply_availability_request(context: dict, params) -> None:
    selected_node_id = params.get("selected_node_id", "").strip()
    selected_title = params.get("selected_title", "").strip()
    selected_object_type = params.get("selected_object_type", "").strip()
    selected_description = params.get("selected_description", "").strip()
    selected_poster_url = params.get("selected_poster_url", "").strip()
    if not selected_node_id:
        raise ValueError("No result selected.")

    preferences = session.get("preferences", {})
    explicit_filters = params.get("filters_applied") == "1" or any(
        key in params for key in ("monetizations", "audio_languages", "subtitle_languages", "services", "only_owned", "audio_only", "subtitles_only", "services_only")
    )
    explicit_watch_options = params.get("filters_applied") == "1" or "monetizations" in params
    requested_services = set(params.getlist("services")) if explicit_filters else set()
    services_only = params.get("services_only") == "1"
    selected_services = requested_services.copy() if services_only else set()
    owned_services = set(preferences.get("services", []))
    only_owned = explicit_filters and params.get("only_owned") == "1"
    if only_owned:
        selected_services = selected_services & owned_services if selected_services else owned_services
    selected_monetizations = {
        value.strip().upper()
        for value in params.getlist("monetizations")
        if value.strip()
    }
    selected_audio_languages = {
        value.strip().upper()
        for value in (params.getlist("audio_languages") if explicit_filters else preferences.get("audio", []))
        if value.strip()
    }
    selected_subtitle_languages = {
        value.strip().upper()
        for value in (params.getlist("subtitle_languages") if explicit_filters else preferences.get("subtitles", []))
        if value.strip()
    }
    audio_only = params.get("audio_only") == "1"
    subtitles_only = params.get("subtitles_only") == "1"

    origin_lookup = _METADATA_POOL.submit(_original_language, selected_node_id)
    offers_by_country = fetch_offers(
        node_id=selected_node_id,
        language=context["language"],
        countries=JUSTWATCH_COUNTRIES,
    )
    try:
        origin = origin_lookup.result(timeout=ORIGIN_WAIT_SECONDS)
    except TimeoutError:
        origin = None  # Keeps loading in the background and is cached for next time.
    (
        title_service_options,
        monetization_options,
        audio_language_options,
        subtitle_language_options,
    ) = collect_filter_options(offers_by_country)
    available_services = set(title_service_options)
    available_service_icons = extract_service_icons_from_offers(offers_by_country)
    market_service_icons = _provider_data_for_country(preferences.get("country", "FI"))
    market_service_names = set(market_service_icons.keys())
    service_options = build_service_options(
        available_services=available_services,
        market_service_names=market_service_names,
        selected_services=requested_services | owned_services,
        market_service_icons=market_service_icons,
        available_service_icons=available_service_icons,
    )

    if not explicit_watch_options:
        selected_monetizations = set(monetization_options)

    availability = group_services(
        offers_by_country,
        selected_monetization_types=selected_monetizations,
        selected_services=selected_services,
        selected_audio_languages=selected_audio_languages if audio_only else None,
        selected_subtitle_languages=selected_subtitle_languages if subtitles_only else None,
        preferred_audio_languages=selected_audio_languages,
        preferred_subtitle_languages=selected_subtitle_languages,
        preferred_services=requested_services or owned_services,
        original_languages=set(origin["languages"]) if origin else set(),
    )
    if (only_owned and not selected_services) or (services_only and not requested_services) or (audio_only and not selected_audio_languages) or (subtitles_only and not selected_subtitle_languages):
        availability = {}

    total_country_count = len({c for info in availability.values() for c in info["countries"]})

    context["selected_title"] = selected_title or context["title_query"]
    context["selected_object_type"] = selected_object_type or None
    context["selected_description"] = selected_description
    context["selected_poster_url"] = selected_poster_url
    context["selected_node_id"] = selected_node_id
    context["ratings"] = _cached_ratings(selected_node_id)
    context["service_options"] = service_options
    context["monetization_options"] = monetization_options
    context["audio_language_options"] = sorted(set(audio_language_options) | selected_audio_languages, key=lambda lang: (lang not in selected_audio_languages, language_sort_key(lang)))
    context["subtitle_language_options"] = sorted(set(subtitle_language_options) | selected_subtitle_languages, key=lambda lang: (lang not in selected_subtitle_languages, language_sort_key(lang)))
    context["selected_services"] = sorted(requested_services)
    context["only_owned"] = only_owned
    context["audio_only"] = audio_only
    context["subtitles_only"] = subtitles_only
    context["services_only"] = services_only
    context["selected_monetizations"] = sorted(selected_monetizations)
    context["selected_audio_languages"] = sorted(selected_audio_languages)
    context["selected_subtitle_languages"] = sorted(selected_subtitle_languages)
    context["availability"] = availability
    context["total_country_count"] = total_country_count
    context["origin"] = origin
    context["home_country"] = preferences.get("country", "FI")
    context["finland_summary"] = summarize_finland(availability, requested_services or owned_services)


def _original_language(node_id: str) -> dict | None:
    try:
        return people.original_language(node_id)
    except (people.MetadataUnavailable, ValueError):
        return None


@app.context_processor
def preference_context():
    return {"preferences": session.get("preferences", {}), "setup_done": "preferences" in session,
            "install_token": install_token(),
            "language_names": LANGUAGE_NAMES, "language_name": lambda code: DISPLAY_LANGUAGE_NAMES.get(code.upper(), code),
            "language_choices": sorted(LANGUAGE_NAMES.items(), key=lambda item: (item[0] not in {"FI", "EN", "SV"}, item[1])),
            "preference_countries": COUNTRY_NAMES, "warnings_enabled": people.warnings_enabled()}


@app.route("/preferences", methods=["POST"])
def save_preferences():
    # JSON requests must originate from this app; do not allow cross-site form posts.
    # Render terminates TLS before forwarding requests to Gunicorn.
    origin = urlsplit(request.headers.get("Origin", ""))
    if not request.is_json or (request.headers.get("Origin") and (origin.netloc != request.host or origin.scheme not in {"http", "https"})):
        return jsonify(error="Please save preferences from this app."), 400
    result, error = clean_preferences(request.get_json())
    if error:
        return jsonify(error=error), 400
    session.permanent = True
    session["preferences"] = result
    return jsonify(preferences=result, install_token=install_token())


def clean_preferences(data) -> tuple[dict | None, str | None]:
    """Validated preferences, or an error message."""
    if not isinstance(data, dict):
        return None, "Invalid preferences."
    country = data.get("country", "FI")
    if country not in JUSTWATCH_COUNTRIES:
        return None, "Choose a supported country."
    result = {"country": country}
    for key in ("audio", "subtitles", "services"):
        values = data.get(key, [])
        if not isinstance(values, list) or len(values) > 60 or any(not isinstance(v, str) or not v or len(v) > 120 for v in values):
            return None, "Invalid selection."
        if key != "services" and any(not v.isalpha() or not 2 <= len(v) <= 3 for v in values):
            return None, "Invalid language."
        result[key] = list(dict.fromkeys(v.upper() if key != "services" else v for v in values))
    if sum(len(v.encode("utf-8")) for key in ("audio", "subtitles", "services") for v in result[key]) > 2000:
        return None, "Too many preferences. Please select fewer services."
    # Content-warning topics (DoesTheDogDie IDs) to list first on every title.
    warnings = data.get("warnings", [])
    if not isinstance(warnings, list) or len(warnings) > 100 or any(
            not isinstance(v, int) or isinstance(v, bool) or not 0 < v < 100000 for v in warnings):
        return None, "Invalid content warnings."
    if warnings:  # Stored only when picked, so other preferences and old start links stay as they were.
        result["warnings"] = list(dict.fromkeys(warnings))
    return result, None


def _password_marker() -> str:
    """Changes when MSNO_PASSWORD changes, so old start links stop logging in.

    Keyed with the app secret: the token is readable, and must not reveal the password.
    """
    return hmac.new(app.secret_key.encode(), APP_PASSWORD.encode(), hashlib.sha256).hexdigest()[:16]


def install_token() -> str:
    """Signed start link for the installed app: saved preferences, and the login if logged in.

    This only keeps bots out; anyone with the link can open the app.
    """
    payload = {}
    if "preferences" in session:
        payload["p"] = session["preferences"]
    if APP_PASSWORD and is_authenticated():
        payload["a"] = _password_marker()
    return _install_signer.dumps(payload) if payload else ""


def read_install_token(token: str) -> tuple[dict | None, bool]:
    """The preferences and whether the link logs in; (None, False) when invalid."""
    try:
        payload = _install_signer.loads(token)
    except BadSignature:
        return None, False
    if not isinstance(payload, dict):
        return None, False
    preferences, error = clean_preferences(payload["p"]) if "p" in payload else (None, None)
    logs_in = bool(APP_PASSWORD) and hmac.compare_digest(str(payload.get("a", "")), _password_marker())
    return (None if error else preferences), logs_in


def preferences_from_install_token(token: str) -> dict | None:
    return read_install_token(token)[0]


@app.route("/api/services")
def service_catalog():
    country = request.args.get("country", "FI").upper()
    if country not in JUSTWATCH_COUNTRIES:
        return jsonify(error="Choose a supported country."), 400
    catalog = _provider_data_for_country(country)
    if not catalog:
        return jsonify(error="Service catalog unavailable. Try again or keep your saved services."), 502
    return jsonify(services=sorted(catalog, key=str.casefold))


def is_authenticated() -> bool:
    if not APP_PASSWORD:
        return True
    return session.get("authenticated") is True


@app.before_request
def auth_guard():
    if request.path.startswith("/static/"):
        return None
    if request.path in {"/login", "/sw.js", "/manifest.webmanifest", "/favicon.ico"}:
        return None
    if is_authenticated():
        return None
    if request.method == "GET" and "install" in request.args and read_install_token(request.args["install"])[1]:
        # An installed app's start link carries the login (a bot gate, not strong security).
        session.permanent = True
        session["authenticated"] = True
        return None
    # Keep the query, so an installed app's start link survives the password page.
    return redirect(url_for("login", next=request.full_path.rstrip("?") if request.method == "GET" else request.path))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    next_path = _local_return(request.values.get("next", "/"))
    if request.method == "POST":
        password = request.form.get("password", "")
        if not APP_PASSWORD:
            return redirect(next_path)
        if password == APP_PASSWORD:
            session.permanent = True
            session["authenticated"] = True
            return redirect(next_path or "/")
        error = "Incorrect password."
    return render_template("login.html", error=error, next_path=next_path)


@app.route("/logout", methods=["POST"])
def logout():
    session.pop("authenticated", None)
    return redirect(url_for("login"))


@app.route("/", methods=["GET", "POST"])
def index():
    if request.method == "GET" and "install" in request.args:
        # First launch of an installed app: adopt the preferences it was installed with,
        # unless this app already has its own. Then drop the token from the address.
        imported = preferences_from_install_token(request.args.get("install", ""))
        if imported and "preferences" not in session:
            session.permanent = True
            session["preferences"] = imported
        rest = [(k, v) for k, v in request.args.items(multi=True) if k != "install"]
        return redirect(url_for("index") + ("?" + urlencode(rest) if rest else ""))
    context = {
        "title_query": "",
        "search_country": DEFAULT_SEARCH_COUNTRY,
        "language": DEFAULT_LANGUAGE,
        "results": [],
        "selected_title": None,
        "selected_object_type": None,
        "selected_description": "",
        "selected_poster_url": "",
        "selected_node_id": None,
        "availability": None,
        "total_country_count": 0,
        "service_options": [],
        "monetization_options": [],
        "selected_services": [],
        "selected_monetizations": [],
        "audio_language_options": [],
        "subtitle_language_options": [],
        "selected_audio_languages": [],
        "selected_subtitle_languages": [],
        "finland_summary": None,
        "error": None,
    }

    if request.method == "POST":
        action = request.form.get("action", "search")
        context["title_query"] = request.form.get("title", "").strip()
        context["search_country"] = DEFAULT_SEARCH_COUNTRY
        context["language"] = DEFAULT_LANGUAGE

        try:
            if action == "search":
                if not context["title_query"]:
                    raise ValueError("Please enter a title.")

                entries = search(
                    title=context["title_query"],
                    country=context["search_country"],
                    language=context["language"],
                    count=8,
                    best_only=True,
                )
                if not entries:
                    raise ValueError("No results found.")

                context["results"] = search_result_rows(entries)

            elif action == "availability":
                apply_availability_request(context, request.form)

        except ValueError as exc:
            context["error"] = str(exc)
        except (JustWatchApiError, JustWatchHttpError) as exc:
            context["error"] = f"JustWatch API error: {exc}"
    else:
        context["title_query"] = request.args.get("title", "").strip()
        context["search_country"] = DEFAULT_SEARCH_COUNTRY
        context["language"] = DEFAULT_LANGUAGE
        action = request.args.get("action", "").strip()
        context["warning_topics"], context["warning_answer"] = _warning_search_args(request.args)
        try:
            if action == "search" and not context["title_query"] and context["warning_topics"]:
                # Warnings alone: titles whose warnings were checked here recently.
                if not (people.warnings_enabled() and store.enabled()):
                    raise ValueError("Searching by content warning alone needs the database. Add a title to filter its results.")
                found, total = store.checked_titles(context["warning_topics"], context["warning_answer"])
                context["checked_total"] = total
                context["results"] = [{"index": i, "title": t["title"], "year": t["year"] or "", "object_type": t["kind"],
                                       "poster_url": t["poster"] or "", "description": "", "entry_id": t["node_id"],
                                       "object_id": "", "node_id": t["node_id"], "votes": t["votes"]}
                                      for i, t in enumerate(found, start=1)]
                if not found:
                    raise ValueError(f"None of the {total} titles checked here match. Search a title to check more."
                                     if total else "No titles checked yet. Search a title with warnings chosen to check its results.")
            elif action == "search" and context["title_query"]:
                entries = search(
                    title=context["title_query"],
                    country=context["search_country"],
                    language=context["language"],
                    count=8,
                    best_only=True,
                )
                if not entries:
                    raise ValueError("No results found.")
                context["results"] = search_result_rows(entries)
            elif action == "availability":
                apply_availability_request(context, request.args)
        except ValueError as exc:
            context["error"] = str(exc)
        except (JustWatchApiError, JustWatchHttpError) as exc:
            context["error"] = f"JustWatch API error: {exc}"

    return render_template(
        "index.html",
        country_names=COUNTRY_NAMES,
        country_order=COUNTRY_DISPLAY_ORDER,
        country_flag=country_flag,
        language_flag=lambda code: country_flag(LANGUAGE_TO_FLAG_COUNTRY[code.upper()]) if code.upper() in LANGUAGE_TO_FLAG_COUNTRY else "",
        is_preferred_language=is_preferred_language,
        monetization_label=monetization_label,
        svc_initials=svc_initials,
        related_back=_local_return(request.args.get("back")) if request.args.get("back") else None,
        **context,
    )


# ── PWA routes — serve manifest + service worker from root so SW scope covers "/"

@app.route("/sw.js")
def service_worker():
    response = send_from_directory("static", "sw.js", mimetype="application/javascript")
    # Allow the SW to control the entire origin, not just /static/
    response.headers["Service-Worker-Allowed"] = "/"
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.route("/manifest.webmanifest")
def manifest():
    with open(os.path.join(app.root_path, "static", "manifest.webmanifest"), encoding="utf-8") as handle:
        data = json.load(handle)
    # The installed app opens with this browser's preferences (applied once, on first launch).
    token = request.args.get("p", "")
    if token and any(read_install_token(token)):
        data["start_url"] = url_for("index", install=token)
    response = app.response_class(json.dumps(data, ensure_ascii=False), mimetype="application/manifest+json")
    response.headers["Cache-Control"] = "no-cache"
    return response


@app.route("/favicon.ico")
def favicon():
    return send_from_directory(os.path.join(app.root_path, "static", "icons"),
                               "favicon.ico", mimetype="image/x-icon")


@app.route("/offline")
def offline_fallback():
    return render_template("offline.html")


if __name__ == "__main__":
    app.run(debug=True)
