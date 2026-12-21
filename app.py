#!/usr/bin/env python3
from __future__ import annotations

from collections import defaultdict
from collections import OrderedDict
from datetime import timedelta
from functools import lru_cache
import math
import os
import re
from threading import Lock
import time
from typing import Iterable
from urllib.parse import urlsplit

from flask import Flask, jsonify, redirect, render_template, request, send_from_directory, session, url_for
from simplejustwatchapi import details, offers_for_countries, providers, search
from simplejustwatchapi.exceptions import JustWatchApiError, JustWatchHttpError

app = Flask(__name__)
DEFAULT_SEARCH_COUNTRY = "US"
DEFAULT_LANGUAGE = "en"
APP_PASSWORD = os.getenv("MSNO_PASSWORD", "").strip()
OFFERS_CACHE_TTL_SECONDS = int(os.getenv("MSNO_OFFERS_CACHE_TTL_SECONDS", "3600"))
app.secret_key = os.getenv("MSNO_SECRET_KEY", "msno-dev-secret-change-me")
app.config["SESSION_PERMANENT"] = True
app.config["PERMANENT_SESSION_LIFETIME"] = timedelta(days=365)

_OFFERS_CACHE: dict[tuple[str, str, tuple[str, ...]], tuple[float, dict[str, list]]] = {}
_PROVIDER_CACHE: dict[str, tuple[float, dict[str, str]]] = {}
_RATINGS_CACHE: OrderedDict[str, tuple[float, dict]] = OrderedDict()
_RATINGS_LOCK = Lock()
RATINGS_CACHE_TTL_SECONDS = 86400
LANGUAGE_NAMES = dict(EN="English", FI="Finnish", SV="Swedish", NO="Norwegian", DA="Danish", DE="German", FR="French", ES="Spanish", IT="Italian", PT="Portuguese", NL="Dutch", ET="Estonian", LV="Latvian", LT="Lithuanian", PL="Polish", CS="Czech", SK="Slovak", HU="Hungarian", RO="Romanian", BG="Bulgarian", EL="Greek", TR="Turkish", RU="Russian", UK="Ukrainian", AR="Arabic", HE="Hebrew", HI="Hindi", JA="Japanese", KO="Korean", ZH="Chinese", TH="Thai", ID="Indonesian", MS="Malay", VI="Vietnamese", TA="Tamil", TE="Telugu")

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
        "imdb_url": f"https://www.imdb.com/title/{imdb_id}/" if re.fullmatch(r"tt[0-9]{7,12}", imdb_id) else None,
        "tomatometer": int(tomatoes) if tomatoes is not None else None,
        "source_url": source_url,
        "checked": time.strftime("%d %b %Y", time.gmtime()),
        "temporary_failure": False,
    }


def _cache_ratings(node_id: str, ratings: dict, ttl=RATINGS_CACHE_TTL_SECONDS):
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
    return None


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
    service_country_audio: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    service_country_subtitles: dict[str, dict[str, set[str]]] = defaultdict(lambda: defaultdict(set))
    preference_scores: dict[str, dict[str, int]] = defaultdict(lambda: defaultdict(int))
    preferred_audio_languages = preferred_audio_languages or set()
    preferred_subtitle_languages = preferred_subtitle_languages or set()
    preferred_services = preferred_services or set()

    def audio_sort(lang):
        return (lang not in preferred_audio_languages, language_sort_key(lang))

    def subtitle_sort(lang):
        return (lang not in preferred_subtitle_languages, language_sort_key(lang))

    for country, offers in offers_by_country.items():
        for offer in offers:
            monetization_type = (offer.monetization_type or "").upper()
            if selected_monetization_types is not None and monetization_type not in selected_monetization_types:
                continue
            audio_languages = {lang.upper() for lang in (offer.audio_languages or []) if lang}
            subtitle_languages = {lang.upper() for lang in (offer.subtitle_languages or []) if lang}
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
            score = int(bool(audio_languages & preferred_audio_languages)) + int(bool(subtitle_languages & preferred_subtitle_languages))
            preference_scores[name][cu] = max(preference_scores[name][cu], score)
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
        result[service] = {
            "countries": sorted(countries, key=country_sort_key),
            "audio_languages": sorted(service_to_audio_languages.get(service, set()), key=audio_sort),
            "subtitle_languages": sorted(service_to_subtitle_languages.get(service, set()), key=subtitle_sort),
            "preferred_language_match": bool(preferred_audio_languages or preferred_subtitle_languages) and max(preference_scores[service].values(), default=0) == int(bool(preferred_audio_languages)) + int(bool(preferred_subtitle_languages)),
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
                    audio_languages.add(lang.upper())
            for lang in offer.subtitle_languages or []:
                if lang:
                    subtitle_languages.add(lang.upper())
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


def summarize_finland(availability: dict[str, dict[str, object]]) -> dict | None:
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
            "monetization_types": info.get("monetization_types", []),
        })
    if not fi_services:
        return {"services": [], "audio_languages": [], "subtitle_languages": []}
    audio = sorted({l for s in fi_services for l in s["audio_languages"]})
    subs = sorted({l for s in fi_services for l in s["subtitle_languages"]})
    return {
        "services": fi_services,
        "audio_languages": audio,
        "subtitle_languages": subs,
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
    if explicit_filters and params.get("only_owned") == "1":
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

    offers_by_country = fetch_offers(
        node_id=selected_node_id,
        language=context["language"],
        countries=JUSTWATCH_COUNTRIES,
    )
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
    )
    if (explicit_filters and params.get("only_owned") == "1" and not selected_services) or (services_only and not requested_services) or (audio_only and not selected_audio_languages) or (subtitles_only and not selected_subtitle_languages):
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
    context["only_owned"] = explicit_filters and params.get("only_owned") == "1"
    context["audio_only"] = audio_only
    context["subtitles_only"] = subtitles_only
    context["services_only"] = services_only
    context["selected_monetizations"] = sorted(selected_monetizations)
    context["selected_audio_languages"] = sorted(selected_audio_languages)
    context["selected_subtitle_languages"] = sorted(selected_subtitle_languages)
    context["availability"] = availability
    context["total_country_count"] = total_country_count
    context["finland_summary"] = summarize_finland(availability)


@app.context_processor
def preference_context():
    return {"preferences": session.get("preferences", {}), "setup_done": "preferences" in session,
            "language_names": LANGUAGE_NAMES, "language_name": lambda code: LANGUAGE_NAMES.get(code.upper(), code),
            "language_choices": sorted(LANGUAGE_NAMES.items(), key=lambda item: (item[0] not in {"FI", "EN", "SV"}, item[1])),
            "preference_countries": COUNTRY_NAMES}


@app.route("/preferences", methods=["POST"])
def save_preferences():
    # JSON requests must originate from this app; do not allow cross-site form posts.
    # Render terminates TLS before forwarding requests to Gunicorn.
    origin = urlsplit(request.headers.get("Origin", ""))
    if not request.is_json or (request.headers.get("Origin") and (origin.netloc != request.host or origin.scheme not in {"http", "https"})):
        return jsonify(error="Please save preferences from this app."), 400
    data = request.get_json()
    if not isinstance(data, dict):
        return jsonify(error="Invalid preferences."), 400
    country = data.get("country", "FI")
    if country not in JUSTWATCH_COUNTRIES:
        return jsonify(error="Choose a supported country."), 400
    result = {"country": country}
    for key in ("audio", "subtitles", "services"):
        values = data.get(key, [])
        if not isinstance(values, list) or len(values) > 60 or any(not isinstance(v, str) or not v or len(v) > 120 for v in values):
            return jsonify(error="Invalid selection."), 400
        if key != "services" and any(not v.isalpha() or not 2 <= len(v) <= 3 for v in values):
            return jsonify(error="Invalid language."), 400
        result[key] = list(dict.fromkeys(v.upper() if key != "services" else v for v in values))
    if sum(len(v.encode("utf-8")) for key in ("audio", "subtitles", "services") for v in result[key]) > 2000:
        return jsonify(error="Too many preferences. Please select fewer services."), 400
    session.permanent = True
    session["preferences"] = result
    return jsonify(preferences=result)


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
    return redirect(url_for("login", next=request.path))


@app.route("/login", methods=["GET", "POST"])
def login():
    error = None
    next_path = request.values.get("next", "/")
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
        try:
            if action == "search" and context["title_query"]:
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
        language_flag=language_flag,
        is_preferred_language=is_preferred_language,
        monetization_label=monetization_label,
        svc_initials=svc_initials,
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
    return send_from_directory("static", "manifest.webmanifest",
                               mimetype="application/manifest+json")


@app.route("/favicon.ico")
def favicon():
    return send_from_directory(os.path.join(app.root_path, "static", "icons"),
                               "favicon.ico", mimetype="image/x-icon")


@app.route("/offline")
def offline_fallback():
    return render_template("offline.html")


if __name__ == "__main__":
    app.run(debug=True)
