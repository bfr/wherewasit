# Title ratings

The selected-title card shows IMDb (out of 10, with vote count when supplied) and Rotten Tomatoes critics' score (percentage). Ratings are supporting information beside the title, not a separate large panel.

## Data source and cost

The existing `simple-justwatch-python-api==1.3.0` dependency already returns `MediaEntry.scoring.imdb_score`, `imdb_votes`, `tomatometer`, and `MediaEntry.imdb_id`. Live checks on 21 December 2026 confirmed scores for The Matrix, HAPPY!, and The Last of Us. No new provider account, API key, paid subscription, or dependency was added.

Scores are attributed as “Ratings via JustWatch.” The source link opens the exact JustWatch title listing returned by the provider. IMDb links use the provider's validated IMDb ID. JustWatch does not supply a canonical Rotten Tomatoes title URL through this client; the app does not guess slugs or present an unverified Rotten Tomatoes link as a title match.

Rotten Tomatoes audience/Popcornmeter scores are not exposed by this client and are not displayed. Missing scores say “Not available.” A genuine zero-percent critic score remains 0%; IMDb's zero/missing score is not treated as an actual rating.

Source references checked during implementation:

- [JustWatch's Matrix listing](https://www.justwatch.com/us/movie/the-matrix) displays IMDb and Rotten Tomatoes scores.
- [OMDb](https://www.omdbapi.com/) and its [free-key page](https://www.omdbapi.com/apikey.aspx) were evaluated; an additional provider is unnecessary for this first version.
- [Rotten Tomatoes integration information](https://www.rottentomatoes.com/help_desk/licensing) describes its direct licensing route. This implementation uses the app's existing JustWatch metadata, not a direct Rotten Tomatoes API integration, and adds no source logos.

## Identity, loading, and caching

Ratings use the exact JustWatch node ID (`tm…` for movies, `ts…` for shows), rather than fuzzy title matching. A details response with a different node ID is rejected.

Search results populate a bounded in-memory cache of up to 256 titles. Scores are cached for 24 hours; expired scores refresh on the next lookup. Provider failures are cached for five minutes to avoid retrying every time filters change. The displayed checked date records retrieval from JustWatch, not the date IMDb or Rotten Tomatoes last recalculated the score.

If a title isn't cached, availability renders first and the browser requests `/api/ratings/<node_id>` separately. Rating failures do not interrupt availability. The PWA service worker does not cache this endpoint, preventing offline reuse of stale error responses. Cache entries are per worker and disappear when the service restarts; they contain no user preferences.

## Validation

34 backend behavior tests pass, including the 13 new rating checks: exact movie/series identity, rejected mismatches, missing scores, genuine 0%, safe links, cache hits/expiry/bounds, failure caching, reuse of search data, and nonblocking availability rendering.

Live local checks covered The Matrix (IMDb and critics' score), HAPPY! (series), and Happy (missing critics' score). Browser checks at 375px verified no horizontal overflow and that ratings remain present after asynchronous filter changes. Installed iPhone PWA verification follows deployment.
