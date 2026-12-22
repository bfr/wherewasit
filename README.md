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

Services are grouped as: "Match my preferences" (my services, unless their languages are known and none match); full matches (my audio and subtitles in the same offer, or the original-language audio with my subtitles); partial matches; services in my country that report no languages ("could match"); the rest; and last, my services where only the service matches. Regional variants such as en-GB count as their language. The original language comes from Wikidata (P364, matched by IMDb ID); if missing, it is guessed from a production country with one clear language (English for the US, UK, Ireland, Australia and New Zealand; multilingual countries are not guessed). The page says which source was used. The lookup is cached for 24 hours and never delays results by more than 2.5 seconds.

First setup suggests a country without asking for location: the device time zone gives the location, and a non-English device language is preferred over it. If they disagree, setup offers both. Nothing is sent anywhere, and the choice can be changed. The service picker shows the country's services first; browse other countries to add more.

## Suggestions and similar titles

Typing two or more letters in the search box suggests up to six titles (JustWatch search, cached for 10 minutes per query); choosing one opens it directly, and Enter without a choice still runs a full search. Arrow keys, Enter and Escape work in the list. "Similar titles and other fun", next to the full cast link, opens "More like this": JustWatch's similar titles (cached for 24 hours), fetched on first open.

## Series episodes

Series pages show the next episode with its air date and a countdown (or "Next episode not announced", or "Ended") and the last aired episode. Data comes from TVmaze (free, no key), matched by the IMDb ID JustWatch reports, cached for 6 hours and loaded after the page. Dates are TVmaze air dates, usually the US date. Series TVmaze doesn't know show nothing.

## Install as an app

After preferences are saved, the home page suggests installing the app: an Install button where the browser supports it (Chrome, Edge, Android), Add to Home Screen instructions on iPhone and iPad, and Add to Dock on Mac Safari. It is hidden inside the installed app and once dismissed.

On iPhone an installed app does not share Safari's cookies, so the app's start link carries a signed copy of the saved preferences (`/?install=…`, via the manifest's `start_url` and, for Safari, the page address). On first launch the server adopts them only if the app has no preferences yet, then removes the token from the address. Later changes inside the app are kept, and later changes in Safari do not reach an already installed app. Saving preferences refreshes the link. The token is signed with `MSNO_SECRET_KEY`, not encrypted: it contains only country, languages and services, plus a login marker if installed while logged in. That marker lets the installed app skip the password page. This is a bot gate, not strong security: anyone with the link can open the app. Changing `MSNO_PASSWORD` cancels every existing link, and the marker does not reveal the password. A link made without logging in still goes through the password page, which keeps the link.

## Ratings

The selected-title card shows IMDb and Rotten Tomatoes critics' scores from the existing JustWatch data source, with no additional API key or subscription. Missing scores remain explicit. Ratings are cached for 24 hours and load separately when needed, so availability remains usable if ratings fail. See [docs/RATINGS.md](docs/RATINGS.md) for identity matching, source links, caching, and audience-score limitations.

## Cast and crew

The selected-title card shows compact cast, director, and writer credits. Select a person to browse more of their work, then open a title to check availability. Cast and directors come from JustWatch; optional Wikidata enrichment supplies writers where available. Missing or incomplete credits are labeled. See [docs/PEOPLE.md](docs/PEOPLE.md) for identity matching, source limitations, caching, and navigation.

## Verify

```sh
.venv/bin/python -m unittest discover -s tests -v
node --check static/app.js
node tests/country_guess.test.mjs
node --check static/sw.js
```

See [BACKLOG.md](BACKLOG.md) for the feature board and remaining work, and [DEPLOY.md](DEPLOY.md) for the existing Render setup. Render is currently on Free; the move to bfr.fi is paused.
