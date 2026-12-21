# Cast, crew, and more from a person

The selected-title card loads supporting credits separately from availability and ratings. It shows eight main cast members, directors, and writers; additional cast are expandable. Selecting a name opens a compact, role-specific filmography. Selecting a related title opens the normal availability view with saved preferences applied.

## Sources and identity

- Cast, characters, directors, person IDs, and actor/director filmographies use the existing public JustWatch GraphQL service. The Python client does not expose credits, so `people.py` issues a small bounded query directly with HTTPX.
- Writer credits are not supported by JustWatch's current credit-role enum. An optional Wikidata lookup uses the exact IMDb title ID and the screenwriter property P58. Writers may be reported as a group (for example, the Wachowskis), and results may be incomplete.
- Writer filmographies use the corresponding Wikidata entity ID and include movies/series with IMDb IDs. Where they lack a JustWatch node ID, selection searches the catalog and verifies an exact IMDb-ID and movie/series-type match. It never silently substitutes a similarly named title.
- Person-name text is for display; person IDs and roles determine all queries. Separate people with the same name are not merged. Cast/director lists are deduplicated by person ID within each role.
- Series credits are explicitly labeled as potentially varying by episode. A missing writer is not inferred from a director, creator, or producer credit.

No new account, API key, paid service, or database is required. HTTPX was already installed through the JustWatch dependency and is now declared directly because this module imports it.

## Loading and limits

The metadata cache is bounded to 256 entries and retains successful results for 24 hours. Transient errors are cached for five minutes. Writer errors remain separate from the cast/director cache and never remove those credits. Requests have explicit timeouts.

JustWatch filmography pages contain up to 18 provider results before role filtering and exclusion of the original title. Additional pages are available, bounded to 21 pages. Writer pages contain up to 12 items. Neither route queries worldwide streaming availability for every related title; availability is checked after selection.

The original title URL, including its temporary filters, is passed through local-only return links. Related titles link back to the filmography; the filmography links back to the original title. Filmography scroll position is saved in browser session storage when opening a related title. The service worker does not cache metadata API responses.

## Validation and current state

59 backend behavior tests pass, including source role separation, deduplication, exact person matching, missing/failing writer lookups, cache reuse, source identity validation, safe return links, exact IMDb resolution, and nonblocking availability rendering.

Live local checks covered The Matrix cast/directors/writers, Keanu Reeves's acting filmography, Lana Wachowski's directing filmography, and the Wachowskis' writing filmography. A 375px browser check verified the title → actor → John Wick → actor filmography → original movie path, as well as writer browsing, without horizontal overflow.

This feature is local and pending review/deployment. The ratings feature was separately deployed as commit `dd94b64`; movie and series ratings and assets were verified live.

## Actor portraits and known-for labels

Cast entries reserve a circular thumbnail and show a small known-for title below the actor's name; on phones the main cast is a swipeable strip. They load through `/api/cast-details/<node_id>` after the normal cast links, so availability and navigation do not wait for portraits. Missing or broken images retain an initials fallback; missing title data adds no label. The first 40 credited actors are eligible for enrichment.

Identity matching is limited to Wikidata actors credited on the exact selected IMDb title, with an unambiguous normalized full-name match to the JustWatch credit. It never uses a global name search. English and multilingual (`mul`) labels are supported. Ambiguous or absent matches are omitted.

Known-for titles use explicit Wikidata notable works (P800), ranked by Wikipedia language-edition coverage. Where no notable works are reported, an optional cast-film lookup uses the same ranking. This is a recognition heuristic, not a claim about box office, ratings, or a definitive popularity ranking. Coverage varies. The selected movie or series is excluded by exact IMDb identity from both notable works and fallback cast credits; if it was the only notable work, another cast credit is considered. If no other work is available, the label is omitted.

Photos come from Wikidata P18 and Wikimedia Commons thumbnail metadata. Only trusted Wikimedia thumbnail hosts are used, with photographer, license, source-file link, license link when available, and a crop notice in an expandable attribution section. Photos without author/license metadata are omitted. Attribution lookup failures preserve known-for titles. Provider errors use bounded cache entries and explicit timeouts, and the service worker bypasses this endpoint.

Validation includes twelve additional behavior tests for identity ambiguity, full-name matching, known-for ranking/fallback, cache reuse, source failures, safe photo hosts, and plain-text attribution. Live Matrix metadata returned portraits for the main actors; a 375px browser check confirmed loaded thumbnails and no horizontal overflow. Not deployed yet.
