# Missä se nyt oli?

A Flask app for finding movie and series streaming availability through JustWatch.

## Run locally

```sh
python3.14 -m venv .venv
.venv/bin/python -m pip install -r requirements.txt
.venv/bin/gunicorn --bind 127.0.0.1:5055 --workers 1 --threads 4 --timeout 180 app:app
```

Open http://127.0.0.1:5055. The local password gate is disabled unless `MSNO_PASSWORD` is set. Production also needs a private, stable `MSNO_SECRET_KEY` to retain login and preference cookies across restarts. Do not commit either value.

No database is required. Availability and country service catalogs come from JustWatch and are cached in server memory. Country catalogs refresh after one hour; availability uses `MSNO_OFFERS_CACHE_TTL_SECONDS` (default: one hour).

## Preferences and filters

First-use setup saves audio languages, subtitle languages, country, and subscriptions in the persistent session cookie on the current browser or installed PWA. Clearing site cookies resets them. Preferences do not sync between devices or browser/PWA storage profiles.

Saved languages prioritize matching services, country details, and language choices for every newly selected title. They do not hide other languages. Expand the compact Filters row and explicitly check “Only these audio languages” or “Only these subtitle languages” to restrict results. Multiple choices within one restricted group mean OR; when both restrictions are on, they must match the same individual offer. Unknown metadata stays visible until a restriction requires a confirmed match.

Owned services appear first without hiding alternatives. “Only my services” restricts results to those subscriptions. Temporary service selections also prioritize by default; “Only selected services” makes them a restriction. Subscription ownership does not imply rental or purchase offers are included.

Filter changes refresh results automatically, using cached offers when available. All counts, including Finland, describe the applied filters. “Reset to my defaults” restores saved priorities and turns off explicit language/service restrictions; “Show everything” temporarily removes restrictions. Neither deletes saved preferences. Deselecting every watch option deliberately matches no offers.

The country suggestion comes from the browser language's region, not physical geolocation. Confirm or change it in setup. The service picker shows the country's services first; browse other countries to add more.

## Ratings

The selected-title card shows IMDb and Rotten Tomatoes critics' scores from the existing JustWatch data source, with no additional API key or subscription. Missing scores remain explicit. Ratings are cached for 24 hours and load separately when needed, so availability remains usable if ratings fail. See [docs/RATINGS.md](docs/RATINGS.md) for identity matching, source links, caching, and audience-score limitations.

## Verify

```sh
.venv/bin/python -m unittest discover -s tests -v
node --check static/app.js
node --check static/sw.js
```

See [BACKLOG.md](BACKLOG.md) for the feature board and remaining work, and [DEPLOY.md](DEPLOY.md) for the existing Render setup. Render is currently on Free; the move to bfr.fi is paused.
