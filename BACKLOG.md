# Product backlog

This file is the planning board for Missä se nyt oli. Update each item's status as work progresses.

Statuses: **Backlog → Ready → In progress → Review → Done**.

## Board

| ID | Priority | Feature | Status |
| --- | --- | --- | --- |
| MSNO-01 | P1 | Set, remember, and prioritize my streaming services | Done — deployed |
| MSNO-02 | P1 | Make audio and subtitle information easier to understand | Review — language matching and original language implemented locally (see MSNO-12) |
| MSNO-03 | P2 | Show IMDb and Rotten Tomatoes scores | Done — deployed via JustWatch |
| MSNO-04 | P1 | Make the mobile header artwork visible | Done — deployed |
| MSNO-05 | P1 | Fix filter behavior and make toggled states obvious | Done — deployed |
| MSNO-06 | P1 | Set and remember default audio and subtitle languages | Done — deployed |
| MSNO-07 | P2 | Show cast, writers, directors, and more from each person | Review — implemented locally |
| MSNO-08 | P2 | Discover similar movies | Backlog |
| MSNO-09 | P2 | Named preference profiles loaded from a URL path | Backlog — plan later |
| MSNO-10 | P2 | Add to Home Screen / install PWA action | Review — implemented locally; needs a real iPhone install test |
| MSNO-11 | P2 | Actor profile with larger portrait and overview | Backlog |
| MSNO-12 | P1 | Simplify the interface, phone first | Review — implemented locally, previewed on phone width |

Next: check MSNO-12 and MSNO-02 on the installed iPhone app, deploy them with MSNO-07, then implement MSNO-08. Language-detail polish remains in MSNO-02. Named profiles (MSNO-09) are reserved for later planning.

## Implementation notes — first batch

- Preferences setup now saves country, audio/subtitle languages, and owned services in the persistent signed session cookie on the current browser/PWA. No database or paid service added.
- Country is suggested from the browser's region setting, with manual correction; this does not detect physical location. The catalog groups local services first and supports browsing other countries.
- Saved language priorities apply server-side to new titles without excluding alternatives; audio and subtitle restrictions each require an explicit checkbox. Owned services sort first, with optional “Only my services”; temporary filters do not alter ownership.
- Filters update the detail section automatically using the existing server offers cache, with debouncing, stale-request cancellation, visible checkboxes, retry feedback, and explicit empty watch-option handling. This is asynchronous server filtering, not fully offline/client-only filtering.
- Reset restores saved language priorities and clears explicit restriction checkboxes. Show everything temporarily removes restrictions. Current languages can be explicitly saved as new defaults.
- Finland and global counts use the same filtered offers. Language labels use full names; missing metadata says “Not reported.” Further per-offer language presentation polish remains under MSNO-02.
- Old remembered service filters can be explicitly imported for review, rather than silently converted into owned subscriptions.
- Mobile title sits below the artwork. PWA cache version is updated and same-origin assets now refresh online with offline fallback.
- Validation: 20 backend behavior tests; browser checks with live HAPPY! data for preference persistence, automatic filtering, zero matches, explicit empty watch options, and reset. Layout checked at 402px without header overlap or horizontal overflow. Installed iPhone PWA and slow/offline network behavior still need user-device verification.
- Preferences, filters, header and compact-preferences corrections are deployed. Ratings and their stronger styling were deployed separately as `dd94b64` and verified live on 21 December 2026.

## MSNO-01 — Set, remember, and prioritize my streaming services

**Goal:** Help me find something on a service I already pay for before considering another subscription or rental.

Current behavior: service selections are remembered in browser local storage, but they act as filters. Results are ordered by availability in Finland, offer type, and service name. There is no separate list of subscriptions I own.

### Proposed first version

- At the start, alongside the language setup, clearly ask which streaming services I have. Allow skipping and provide an obvious “My services” setting to edit the choices later.
- Remember these choices and automatically prioritize owned services for every search and newly selected title, without requiring repeated selection or Apply filters.
- Show a compact saved-services summary near the search/preferences controls, with an Edit action.
- Show matching services first and mark them “My service.” Keep other services visible below.
- Provide a separate “Only my services” filter for when I want to hide alternatives.
- Remember subscriptions across searches and app restarts on the same device.
- If none of my services has a title, say so and show alternatives.
- Keep rental and purchase offers clearly labeled, even when they come from a service I own. A subscription must not imply that a rental is included.

### Acceptance criteria

- Selecting Netflix and Disney+ moves their matching offers ahead of other services.
- Turning off “Only my services” restores alternatives without erasing my subscription settings.
- Clearing search filters does not erase “My services.”
- The distinction between an owned service and a search filter is clear on iPhone.
- Existing remembered service filters are handled explicitly rather than silently treated as owned subscriptions.
- Closing and reopening the iPhone PWA retains owned services; app updates and temporary filter resets do not erase them.
- Temporary per-title service filters do not change the saved subscriptions unless explicitly saved.

### Bonus — Country-aware service selection

- Ask for the user's country during initial setup and make it editable later. Offer a best-effort detected suggestion where feasible, with the detection approach assessed before implementation. Do not request precise device location for country-level ordering.
- Treat any detected country as a suggestion: allow correction, including when a VPN or travel makes detection misleading. Provide a manual picker if detection is unavailable.
- Use the service catalog for the selected country to list locally available services first in the subscription picker. Keep services from other countries searchable and selectable in a clearly separated section.
- Keep already selected services easy to find, even if they are outside the current country's catalog. Changing country must not delete subscriptions.
- Country affects ordering in the service picker, not an automatic restriction of worldwide title availability. Catalog presence does not establish that a specific title is included in a user's subscription.
- Save the selected country with preferences on the same device.

Acceptance: selecting Finland puts Finland's catalog services before other services; correcting a detected country reorders the picker without losing selections; failed detection still permits setup; title availability continues to show other countries unless explicitly filtered.

### Decisions before implementation

- Start with a simple owned/not-owned preference; consider manual ordering of owned services later.
- Proposed default: ownership affects result ordering, while Finland remains first within each service's countries. Whether to replace Finland-specific result emphasis with the saved country is a separate product decision; the requested bonus concerns the service picker.
- Use browser storage for the first version. Cross-device syncing would need a separate persistence feature; this app currently has no database.

## MSNO-02 — Clarify audio and subtitle languages

**Goal:** Make it immediately clear whether I can watch a specific title with the audio and subtitles I want, on a specific service and in a specific country.

Current behavior: the UI uses language codes, flags, counts, colored badges, and expandable country details. Service-wide language summaries combine information across countries, which can obscure which combination is actually available where.

### Proposed first version

- Use distinct, labeled “Audio” and “Subtitles” rows with readable language names, such as “English” and “Finnish.”
- Put the useful combinations near the service/country entry: “English audio · Finnish subtitles.”
- Keep Finnish subtitles and English audio/subtitles easy to spot, without relying on color or flags alone.
- Distinguish “Not reported” from an explicit absence of a language. Missing source metadata must not become “No subtitles.”
- Explain filter behavior: choices within one language group are alternatives; choosing both audio and subtitle filters requires both to match.
- Make selected filters obvious and easy to reset on mobile.
- Retain country context when presenting language availability; avoid suggesting a combination exists everywhere a service carries the title.

### Acceptance criteria

- From a service/country entry, I can identify audio and subtitle options without decoding abbreviations or opening a legend.
- Language controls and details remain readable and tappable on an iPhone-width screen.
- Status is understandable without color and has accessible text labels.
- Missing language metadata has its own neutral state.
- Verify whether the source associates languages with individual offers. Do not promise that two languages occur in the same offer based only on their combined presence across offers.

### Decisions before implementation

- Sketch the default mobile service row and expanded details before coding.
- Persistent preferred audio/subtitle languages are requested in MSNO-06; design them alongside this display work.

## MSNO-03 — IMDb and Rotten Tomatoes scores

**Implementation:** IMDb score and vote count, and Rotten Tomatoes critics' score, are deployed using existing JustWatch metadata. No extra credentials, subscriptions, or dependencies. Exact node IDs prevent ambiguous title matches; a bounded 24-hour cache reuses search data, with asynchronous lookup for direct title links and graceful missing/error states. IMDb links to its exact title page; Rotten Tomatoes attribution links to the known JustWatch source listing rather than guessing a Rotten Tomatoes slug. Audience scores remain unavailable from this source. See [docs/RATINGS.md](docs/RATINGS.md). Validation: 34 backend tests plus local movie/series/missing-score and 375px browser checks. Deployed as `dd94b64`; movie and series rating endpoints and all changed assets verified live.

**Goal:** See useful rating information beside a title without leaving the app.

### Research needed

- Evaluate a permitted data provider for IMDb and Rotten Tomatoes ratings. Check coverage, attribution, caching rights, rate limits, credentials, and recurring cost before selecting one.
- Check whether current JustWatch responses provide useful external title identifiers or rating metadata.
- Confirm whether Rotten Tomatoes critic and audience scores are available separately, including for TV series.
- Present any paid-provider requirement for approval before subscribing.

### Proposed first version

- Show IMDb rating on its native 10-point scale and Rotten Tomatoes critic score as a percentage.
- Show the Rotten Tomatoes audience score separately if the selected provider supplies it; label the two clearly.
- Link each rating to its source title page and include vote counts when supplied.
- Resolve titles using external identifiers where available; otherwise use title, release year, and movie/series type. Handle ambiguous matches explicitly.
- Fetch ratings on the server and cache them. Keep provider credentials out of browser code and Git.
- Load availability even when ratings are unavailable, slow, or rate-limited.
- Start on the selected-title detail view; consider search-result ratings later to limit requests.

### Acceptance criteria

- A known movie and TV series show correctly labeled ratings linked to the correct title.
- Remakes and titles with the same name are not confused.
- Unavailable scores display “Not available,” never zero.
- Provider failures do not break title search or streaming availability.
- Cached ratings have a defined refresh interval and do not imply they are live.
- Provider terms, ongoing cost, and environment-variable setup are documented before release.

## MSNO-04 — Mobile header artwork

**Goal:** Keep Rick visible instead of covering the illustration with the title on iPhone.

Deployed: below 600px, the title sits under the artwork; desktop retains the overlay. PWA cache version is bumped so the updated CSS can be fetched after deployment.

Validation: homepage renders; checked 375px and 402px viewport widths for title/artwork overlap and horizontal overflow. Desktop structure checked at 1452px.

Deployed and followed by a smaller Preferences control. Continue user-device verification in the installed iPhone PWA.

## MSNO-05 — Fix filtering and make toggle states obvious

**User report:** It is difficult to tell which buttons are toggled. Filtering feels cumbersome or may not work, including the monetization controls. Reproduce the reported behavior on iPhone before treating it as only a visual issue.

**Reported example:** The iPhone PWA shows HAPPY! with “0 services · 0 markets,” hero counts of 0 services / 0 countries, but “4 in Finland” and a Finland card advertising 4 services. The first counts use filtered availability; the Finland count uses the unfiltered summary. This is a confirmed inconsistency in count scope, not evidence that Finland has results matching the selected filters. The screenshot does not establish which filters were active.

### Findings from the current code

- Tapping a pill changes its selected styling, but results only change after a separate “Apply filters” submission. The UI can therefore show selections that do not match the visible results.
- Clearing every monetization checkbox is interpreted by the server as selecting every monetization option again. There is no distinction between the initial default and an explicit empty selection.
- “Reset filters” is a native form reset: it restores values from the rendered page, which may already be filtered. It does not inherently clear filters or refresh results.
- Restoring remembered services can change the visible service selections without applying those selections to the server-rendered results.
- The Finland summary is built from unfiltered offers, while the main service list is filtered. Without labeling, these can appear contradictory.

These are code findings; the exact iPhone interaction failures still need reproduction.

### Proposed first version

- Make selected controls visibly distinct with a checkmark, clear contrast, and an accessible checked state. Support keyboard use and comfortable touch targets.
- Replace the label “Monetization” with “Watch options”: Subscription, Free, Free with ads, Rent, and Buy, as available.
- Apply filter changes directly to already-fetched offers, with a result count and a clear updating state if asynchronous work is needed. Avoid a full availability fetch for each tap.
- Keep displayed results and selected controls synchronized, including remembered services and browser back/forward navigation.
- Distinguish the default “all watch options” state from intentionally deselecting all. Proposed behavior: an explicit empty selection shows no matches, with a clear way to select all again.
- Make “Reset filters” clear temporary filters and restore saved language defaults (MSNO-06) in one action, without erasing preferences or the future “My services” settings. Provide a separate, clearly labeled action to view fully unrestricted results.
- Show a useful empty state with active-filter summary and a reset action.
- Either apply filters to the Finland summary or explicitly label it as an unfiltered overview.
- Preferred resolution: use the same filtered offers for all prominent counts and the Finland card. If useful, present excluded alternatives separately as “4 services in Finland before filters,” with an action to clear filters.

### Acceptance criteria

- Subscription-only results contain no rental-only or purchase-only offers; verify Free and Free with ads separately too.
- Each control's visible and accessible selected state matches the applied query and displayed results.
- Selecting and deselecting all watch options behaves deliberately, without silently selecting everything again.
- Combining watch options, services, audio, and subtitles filters individual offers correctly; alternatives within a group use OR and different groups use AND.
- Reset works after a filtered page load, after a new search, and after returning with the back button.
- A zero-result combination gives useful feedback and can be undone immediately.
- For the reported HAPPY! case, never show an unqualified “4 in Finland” beside 0 matching services. All primary counts must describe the same applied filters.
- Reproduce and verify on an iPhone-width layout and the installed PWA. Check behavior with a slow network and a warm offers cache.
- Add focused behavioral tests for filter combinations, empty selections, and reset semantics when implementing the fix.

## Language behavior refinement

The user clarified that audio and subtitle selections must **prioritize matches**, not exclude other languages by default (including shows with different original audio). Services follow the same preference-versus-restriction distinction. This supersedes earlier wording that implied saved languages automatically filtered offers out.

Implemented locally: the Filters panel starts as a single expandable summary row. Selected languages are listed first; matching offers rank first within service preferences, using individual-offer language pairs. Separate “Only these audio languages” and “Only these subtitle languages” checkboxes enable exclusions. “Only my services” and “Only selected services” explicitly enable service exclusions. The collapsed summary states whether languages are prioritized or restricted. Opening the panel is preserved during asynchronous updates.

## MSNO-06 — Remember default audio and subtitle languages

**Goal:** Clearly define the languages I am interested in at the start, separately for audio and subtitles. Remember these preferences and prioritize matching options in all searches by default; exclude other languages only when explicitly requested.

### Proposed first version

- On first use, show a clear language setup before the first search, with two distinct groups: “Audio languages” and “Subtitle languages.” Use full language names and obvious selected states.
- Allow multiple languages in each group and an explicit “Any language” choice. Do not silently interpret an empty selection as a specific preference.
- Save the choices on the device and restore them across searches, app restarts, and PWA updates.
- Apply saved language priorities automatically for every newly selected title. All offers remain visible until explicit restriction checkboxes are enabled; Finland and all primary counts reflect those same restrictions.
- Show a compact preference summary near the search field, such as “Audio: English · Subtitles: Finnish, English,” with an obvious Edit action.
- Allow temporary per-title overrides without silently changing saved defaults. Provide a separate, explicit “Save as defaults” action.
- If explicit restrictions leave no matches, explain which language restrictions are enabled and offer a temporary “Show everything” action. Turning restrictions off keeps the saved language priorities.
- First version uses browser storage on the same device. Cross-device syncing is separate work.

### Filtering rules and reset behavior

- Multiple choices within one group mean any selected language is acceptable (OR).
- When both explicit restriction checkboxes are enabled, an offer must match at least one selected audio language AND at least one selected subtitle language. Without those checkboxes, selections only affect ordering.
- “Any language” leaves that group unconstrained.
- Unknown source metadata must remain distinguishable from a confirmed mismatch; explain this when it affects results.
- “Reset filters” restores saved language defaults and clears temporary search filters. It must not delete preferences. Fully unrestricted results require a clearly separate action.
- Editing saved preferences requires an explicit save. The next search uses the updated defaults.

### Acceptance criteria

- On a fresh device, the initial setup clearly separates audio and subtitle preferences before searching.
- After choosing English audio and Finnish/English subtitles, every new title prioritizes those languages without pressing Apply filters; other original audio languages remain visible until explicitly excluded.
- Closing and reopening the iPhone PWA retains the choices; deploying a new service-worker cache version does not erase them.
- Temporary overrides affect the current title only unless explicitly saved as defaults.
- Reset restores saved defaults; “Show all languages” does not overwrite them.
- Summary counts, Finland availability, and individual offers all reflect the same applied language preferences.
- An empty result explains the active defaults and offers a clear recovery action.
- Verify saved-default restoration, multiple-language matching, explicit Any language, reset, and temporary overrides with focused behavioral tests when implementing.

## MSNO-07 — Cast, crew, and “More from this person”

**Implementation:** Compact credit rows, expandable additional cast, actor/director filmographies, and optional writer enrichment/filmography are ready locally. JustWatch supplies stable cast/director IDs; Wikidata supplies screenwriters by exact IMDb ID. Writer coverage can be incomplete or temporarily unavailable and is labeled accordingly. Related-title navigation preserves the original title and filters, with exact IMDb resolution where needed. No new account or paid API required. Actor portraits and compact known-for labels are also implemented, with Wikimedia image attribution and safe fallbacks. Validation: 59 tests and live/mobile navigation checks. See [docs/PEOPLE.md](docs/PEOPLE.md). Not deployed yet.

**Goal:** After selecting a movie, see its main actors, writers, and directors in the title-information panel, then discover more of their work.

### Proposed first version

- Add compact, clearly labeled Cast, Writers, and Directors rows to the selected-title panel. Show the main actors first; expand to see additional credits rather than making the panel dominate the mobile screen.
- Make person names actionable. Selecting a person opens “More from [name]” with their other titles and the relevant role, such as actor, writer, or director.
- For cast, show character names when provided. Deduplicate people with multiple credits without losing their roles.
- Add small face portraits and a muted known-for title in parentheses after actors' names. Keep the mobile layout compact; missing images or known-for data must leave names and navigation usable. Include image attribution. Exclude the selected title from known-for labels; use another work or omit the label.
- Display related-title cards with title, year, movie/series type, and poster when available. Selecting a card opens that exact title's normal availability view.
- Preserve the current title, search, scroll position, and preferences when returning from a person or related title.
- Keep credits and filmography loading independent of streaming availability; missing credits or provider failures must not block watching options.

### Research and decisions

- Check existing JustWatch metadata for credits, stable person IDs, and filmography support before selecting another provider.
- If another provider is needed, verify movie/series identity mapping, people with identical names, coverage, attribution, rate limits, caching rules, and cost before implementation. Do not select a paid plan without approval.
- Define TV-series roles explicitly: creators, series writers, and episode directors must not be presented as interchangeable whole-series credits.
- Start with a small filmography preview and load more on request. Default to the role that was selected; offer other roles if useful.

### Acceptance criteria

- A selected movie shows its principal cast, writers, and directors with distinct labels, and missing categories have a clear neutral state.
- Two people with the same name are distinguished by stable IDs; a remake's credits do not get attached to a different release.
- “More from this person” excludes the current title and identifies the person's role on each result.
- Opening a related title resolves the correct movie/series and retains saved service/language priorities. Other options stay visible unless explicitly restricted.
- Credits remain compact and usable on iPhone, with no large filmography dump inside the main title card.

## MSNO-08 — Similar movies

**Goal:** From a selected movie, find other movies with a similar feel and quickly check where to watch them.

### Proposed first version

- Add an on-demand “Similar movies” action or compact expandable section in the selected-title view.
- Return a short, deduplicated list of related movies with title, release year, poster, and ratings when available.
- Use a provider's recommendations/similar-title relationship when available. Assess how useful the results are before introducing an additional recommendation service.
- Label a reason only when supported by data, for example shared genre or director; do not invent explanations for opaque provider recommendations.
- Keep “Similar movies” distinct from “More from this person”: shared cast or crew alone should not be presented as proof of similarity.
- Open a recommendation through the normal selected-title/availability flow, preserving a path back to the original movie.
- Prioritize recommendations on the user's services when availability is known. Clearly mark unchecked availability, and do not claim a recommendation is watchable without checking it.
- Preserve the preference-versus-filter distinction: saved services and languages affect ordering; exclusions require an explicit checkbox.

### Research and decisions

- Check existing JustWatch support, then evaluate another provider only if needed. Document recommendation coverage, identifier mapping, cost, attribution, and caching rules.
- Decide whether the first version is movie-only, as requested, and define a separate “Similar shows” experience if extending to series.
- Avoid querying full worldwide availability for every recommendation up front. Load recommendations separately and check availability on selection or through a bounded, cached country lookup.
- No account, watch history, or AI subscription is required by default; personalized recommendations can be planned separately later.

### Acceptance criteria

- For several movies across different genres, review whether suggestions are useful and correctly matched by title identity/year.
- The selected movie, duplicate releases, and unintended episodes are excluded.
- Missing ratings, unavailable posters, an empty recommendation list, or a recommendation-provider failure do not disrupt the original title view.
- Availability indicators distinguish confirmed matches on owned services from recommendations whose availability has not been checked.
- Mobile results stay compact, and back navigation returns to the original title without losing preferences or filter state.

Suggested sequence: review/deploy MSNO-07, then implement MSNO-08 using the related-title cards and identity mapping already built.

## MSNO-09 — Named preference profiles

**User request:** A small username/name box, with no additional login or account flow. Save preferences under that name and automatically load the profile when its name is included in the URL path. Backlog only for now; plan the details later.

### Intended behavior

- Enter a name in a small, secondary control rather than a large onboarding panel.
- Save service, audio/subtitle, and country preferences under the chosen name.
- A profile URL, for example `/u/roni`, automatically loads that person's saved preferences. The exact path format is to be decided.
- Continue using the same profile when searching, opening titles, and browsing cast/filmographies.
- No separate registration, password, or sign-in process for these profiles.

### Questions for later planning

- Choose persistent shared storage: current preferences live only in the browser/PWA's signed cookie, so named URLs alone cannot load preferences on another device.
- Decide naming rules, reserved paths, duplicate names, renaming, and what happens when a profile does not exist.
- Define when changes are saved, how anonymous device preferences become a named profile, and how to switch back to device-only preferences.
- Decide how to handle concurrent edits and overwrites. A name in a URL is not proof of identity; define who may view or change a profile without introducing an unwanted login flow.
- Define which preferences belong to the profile versus temporary per-title filters, and how a profile URL can be shared or bookmarked.

## MSNO-10 — Add to Home Screen

**User request:** A small “Add to Home Screen” button for the PWA.

- Provide a compact install action without making it the centerpiece of the search page.
- Use a native install prompt where the browser supports one; otherwise show short instructions appropriate to the browser, including iPhone guidance.
- Hide the action when the app is already running as an installed PWA.
- Plan and verify current browser support when implementing. Backlog only for now.

## MSNO-11 — Actor profile overview

**User request:** When selecting an actor, show a larger image and an overview of the actor on the next page, in addition to their movies.

- Extend the existing person/filmography page with a larger portrait and a short biography above the movie list.
- Preserve the selected actor's exact identity, photo attribution, filmography, and navigation back to the original title.
- Keep the profile header compact on mobile, with longer biography text expandable if needed.
- Missing portrait or biography data must not prevent browsing the actor's movies. Check source coverage and attribution during planning.
- Backlog only; implement separately from the compact cast portraits.

## MSNO-12 — Simplify the interface, phone first

**Goal:** Answer “can I watch this here, on my services, in my languages?” first, with less technical-looking detail.

Implemented locally (22 December 2026):

- Answer card “Watch in Finland” first: each service with its Finnish offer types and lowest Finnish price, and which of my languages matched. Prices are per country; they are never mixed across currencies.
- The 49-country grid on every service is replaced by one row (“Rent, Buy · 38 countries”) that expands to each country's price and languages.
- Services are grouped: my services; match my languages; partly match; could match (languages not reported in my country); other services. Long groups are shortened.
- Language matches show as “Audio: flag · Subtitles: flag”, decided from a single offer, so separate offers cannot combine into a false match.
- Original language from Wikidata (by IMDb ID), else guessed from a single-language production country, and labelled with its source. Original audio with my subtitles counts as a match (anime with Finnish subtitles). English-speaking production countries count as English. Regional variants (en-GB) count as their language.
- Removed decorative metadata, monospaced capital labels and the yellow toggles. Search results are a simple list; cast is a swipeable strip; filters fold long language lists and use switches for “Only” restrictions; preferences open full screen on phones.
- Header picture: whole on the home page, a strip after searching.

Still to do: check on the installed iPhone app; decide whether English should show the 🇺🇸 or 🇬🇧 flag; decide whether the answer card should follow the saved country instead of always Finland. Options: keep Finland; follow the saved country everywhere (recommended); or saved country plus a quick country switch on the answer card. Separately, suggest the country from the browser time zone (no prompt, nothing sent anywhere) instead of the browser language, which suggests the United States for en-US browsers.
