# Stage 2 requirement ledger — competing sources and the dossier screens

Source: stage-2.md (full text). Every stage-1 requirement continues except where "Carry-over" below says it changes. §n means stage-1.md.
Coverage is against `test/stage_2/test_sample.py` and `test/screens.py` only: **C** covered, **P** partly, **U** uncovered. The stage-1 suite's coverage is in `stage-1.md`.
Each entry is `id [mark] requirement ‖ proof`.

## Probe notation
- As in `stage-1.md` (RESET, BUILD, MRESET, FAULT, LOG, EPOCH). `CP2{pages}` = a scratch corpus company with the stated pages (kind, published, served text, `static_text`, research entries). `UI` = a Playwright step on the served screens. `IMP` = run the accepted stage-1 image, build, export, import into stage 2.

## Invariant
- S2-001 [P] A field's selected value is the one the selection rule picks from its candidates, and the same candidates always give the same value, whatever order they were gathered in. ‖ CP2 with ties; build 5 times with random delays → identical field.

## Page kind and publication time
- S2-002 [U] `Kind:` own, filing, news or aggregator (exact words) in the page's header sets its kind. ‖ CP2 one page per kind → candidate.kind.
- S2-003 [U] With no Kind line, or any other value, the kind is `own` when the URL's host, normalised as §4, equals the company domain, else `aggregator`. ‖ www.d → own; blog.d → aggregator; d.evil.test → aggregator; "Kind: Press" on d → own; "Kind: News" (case) → default.
- S2-004 [U] A `Published:` line holding an RFC 3339 timestamp is the page's publication time; a missing or invalid value (date only, no offset, prose) gives none. ‖ CP2 each → published_at or null.
- S2-005 [U] Kind and Published come only from header lines, never from prose, Facts or a search result's metadata. ‖ CP2 prose "Kind: filing" after the blank line → default kind.

## Page text
- S2-006 [U] A page's text is what a browser shows once loaded, with no control activated. Evidence and candidates are read from that text. ‖ CP2 page whose fact appears only in browser text → candidate present.
- S2-007 [U] Every citation and candidate excerpt appears in the page's browser text; text that only plain search or extract serves (`static_text`) yields no candidate. ‖ CP2 static says X, loaded says Y → only Y; sample pages with static_text → no static-only value (see oracle).
- S2-008 [P] A citation's or candidate's `provider` is a provider that actually served this service the text the excerpt was copied from (nimble, tavily, kernel, browserbase); if several did, any one. ‖ every (url, excerpt, provider) is in LOG served text of that provider.
- S2-009 [U] No control is clicked, and browse-agent output that activates disclosures is never treated as page text. ‖ source review; CP2 disclosure page → hidden fact absent.

## Web access and cost
- S2-010 [U] A Nimble rendered extract is requested through WebRouter as `provider_options={"render": True}` and costs 3 a URL, including a URL with no page. ‖ LOG cost 3 per rendered URL; spent_units equals LOG.
- S2-011 [U] The service obtains every page's browser text with Nimble's rendered extract alone: without kernel and browserbase variables, or with both failing, field results are the same (within budget). ‖ unset the four variables; FAULT(kernel/browserbase, session, error) → same fields.
- S2-012 [U] Browser vendors, if used, are opened through WebRouter `open_browser` / `browse`, with KERNEL_BASE_URL and BROWSERBASE_BASE_URL in `provider_config` as `{"base_url":...}`; every provider request still goes through web_router. ‖ source review; LOG.
- S2-013 [U] Charged: kernel session open 0, browserbase open 2, each page served to a session 1, browse run 4; a failed open, a failed load and release cost 0. ‖ LOG sum = spent_units under session faults.
- S2-014 [U] At most 4 sessions per provider are open at once across ALL builds; a refused open is retried or another route used, never an error to the caller. ‖ 12 concurrent builds → no stuck build, no 5xx.
- S2-015 [U] Sessions are released after use; one idle 60 s is closed by the provider and the service copes. ‖ LOG/session count returns to 0; build after 70 s idle works.
- S2-016 [U] The 80-unit limit and spent_units include rendered extracts, sessions, page loads and browse runs. ‖ never > 80 per build.

## Rate limits
- S2-017 [U] A 429 costs nothing. ‖ weather on → spent_units = LOG sum.
- S2-018 [U] A repeat of the same call (provider, operation, arguments) is not sent until at least 1 s after its 429 was answered. ‖ LOG timestamps / throttle: no second 429 caused by early repeat.
- S2-019 [U] No call is answered 429 more than 3 times running, so a build retries a 429'd call until answered (at least 3 more attempts) and never gives up on it, or marks its method down, because of 429. ‖ FAULT(nimble, search+extract+research, rate_limit) → same fields as without the fault.
- S2-020 [U] A session open refused because 4 are open gets 429 until one closes: waiting must end when a session frees, not after 3 tries. ‖ concurrent builds.
- S2-021 [U] Time spent waiting to repeat a call after a 429 does not count towards the 10 s bound; with other time within the bound's premise, builds finish with full results. ‖ throttle + 0.9 s delay → statuses equal no-fault; build time minus 429 waits ≤ 10 s.

## Candidates
- S2-022 [P] Every value that an evidence page supports for a field is a candidate of that field, once for each such page. ‖ compare candidate (url, value) sets with the stage-2 oracle for every sample domain, e0 and e1.
- S2-023 [U] One page stating the same value in several sentences gives one candidate; one page supporting two values for a field gives two. ‖ CP2.
- S2-024 [U] Evidence is every page a company-naming search returns (browser text) AND every page cited by a claim of a six-field nimble research run, including non-searchable ones; each cited page is read like any other. ‖ CP2 research cites a hidden page whose OTHER sentences support values → those are candidates.
- S2-025 [U] Because research-cited pages are evidence, a build obtains research claims even when search already supports every field. ‖ CP2 all fields in search, hidden research page with a rival → contested.
- S2-026 [U] A research claim whose citation does not support it is not a candidate, but its cited page is still read and that page's own supported values are candidates. ‖ CP2 bad claim; page states another value elsewhere.
- S2-027 [U] A research excerpt that is not in the cited page's browser text gives no candidate. ‖ CP2.
- S2-028 [P] Each candidate has `value, url, excerpt, provider, kind, published_at, retrieved_at, selected`; url, excerpt and provider obey the citation rules (§4, Appendix A, ≤ 500, whole sentence). ‖ shipped assert_candidates + corpus check.
- S2-029 [P] `kind` is the page's kind and `published_at` its publication time or null; only an imported candidate may have null kind. ‖ compare with page headers.
- S2-030 [C] `retrieved_at` is the time of the build that gathered the candidate. ‖ equals researched_at; after clock + refresh, new time.
- S2-031 [C] `selected` is true on exactly one candidate of a non-empty field, the one the rule picks. ‖ shipped.
- S2-032 [U] `candidates` is in rank order, selected first. ‖ re-sort with the rule → same order (shipped checks only that the first is selected).
- S2-033 [U] `candidates` are those of the last build that completed ready: unchanged during a later build and after a failed one; replaced entirely by the next ready build. ‖ refresh with delay, then with all faults.
- S2-034 [P] A field with no candidate has `candidates: []`, value null, status unknown, citations []; also before the first ready build. ‖ GET while building.
- S2-035 [U] Values are the same when equal as JSON values, strings compared exactly after trimming (case, punctuation and inner spaces matter; 1 ≠ "1"). ‖ CP2 "Acme Robotics Inc." vs "Acme Robotics, Inc." → contested.

## Selection rule and status
- S2-036 [U] Authority first: own = filing > news > aggregator, whatever the dates. ‖ CP2 old filing vs new news → filing.
- S2-037 [U] Same authority: later published_at wins, compared as instants across offsets; a dated candidate beats every undated one of that authority. ‖ CP2 offsets that reverse string order.
- S2-038 [U] Equal authority and time (or both undated): smaller url by Unicode code point wins. ‖ CP2 "Z" vs "a" paths.
- S2-039 [U] Same url: provider order nimble, tavily, kernel, browserbase. ‖ UNIT.
- S2-040 [U] Same url and provider: smaller value wins, integers numerically, strings by code point after trim. ‖ CP2 one page, two funding sentences 9000000 and 10000000 → 9000000.
- S2-041 [U] The rule runs over all candidates; a lower authority is selected only when no higher one exists. ‖ CP2.
- S2-042 [P] The field's value is the selected candidate's value. ‖ shipped.
- S2-043 [P] `citations` are url, excerpt, provider of EVERY candidate with the selected value, in rank order. ‖ shipped assert_candidates; CP2 4 agreeing pages → 4 citations.
- S2-044 [P] status: known = candidates, one distinct value; contested = two or more distinct values (with a selected value and citations); unknown = none. ‖ shipped one known and one contested case.
- S2-045 [U] GET /dossiers is unchanged in shape; legal_name is the selected value, and q matches it. ‖ CP2 contested legal_name.

## Screens: routes and delivery
- S2-046 [C] `/`, `/dossiers/{domain}`, `/dossiers/{domain}/evidence`, `/contested`, `/signup`, `/login` open by URL; other screens are reachable through the UI. ‖ shipped direct navigation.
- S2-047 [P] GET /dossiers/{domain} returns the UI (text/html) for `Accept: text/html` (a browser's Accept list included) and the JSON API otherwise (no header, */*, application/json). ‖ four requests.
- S2-048 [U] The API's JSON responses, errors and auth on that path are unchanged by the UI (401 without token for JSON). ‖ stage-1 suite on stage 2.
- S2-049 [U] Browser routes normalise the domain as §4 (/dossiers/WWW.ACME…/ shows the normalised domain, also on the evidence screen). ‖ UI.
- S2-050 [U] All fonts, scripts and styles are served by the image; no screen requests another origin. ‖ UI with request log; isolated mode.
- S2-051 [U] After any successful action the same page shows the new state without a manual reload, and navigation or re-read happens only after the write succeeded. ‖ UI with delayed write.

## Product and visual
- S2-052 [U] A coherent, presentation-ready, evidence-first design with one consistent system for type, spacing, colour, controls and feedback. ‖ screenshot review at 375 and 1280.
- S2-053 [U] On the dossier screen value and status are the clearest information, citations directly beside their value; known, unknown and contested fields tell apart at a glance. ‖ screenshot review.
- S2-054 [U] Known, unknown, contested, building, failed, loading, successful, refused and uncertain states are all visually distinct (not by colour alone is advisable). ‖ force each state, review.
- S2-055 [U] Status, provider, page kind and publication time are readable as words, without raw API data. ‖ review.
- S2-056 [U] Names, years, headcount ranges, money and timestamps are formatted for people; technical ids shown only where they help. ‖ money grouped, year ungrouped, no raw ISO or snake_case labels.
- S2-057 [U] Every citation shows its excerpt as quoted text and links to its URL. ‖ UI.
- S2-058 [U] Research and refresh are easy to identify as primary actions. ‖ review.
- S2-059 [U] At 375 px and desktop widths every required flow works with no horizontal page scroll, including long URLs, domains (253 chars), names and excerpts. ‖ UI scrollWidth ≤ innerWidth on every route with long data.
- S2-060 [U] Every input has a visible label (not only a placeholder), associated with it. ‖ UI.
- S2-061 [U] Keyboard focus is clearly visible, and flows work by keyboard (Enter submits). ‖ Tab through.
- S2-062 [U] Text and controls have sufficient contrast. ‖ axe or ratio check ≥ 4.5:1.
- S2-063 [U] Considered empty, loading and error states exist (including a failed read of the API). ‖ block API calls → message, not a blank screen.
- S2-064 [U] Navigation is consistent across the required routes. ‖ same header/nav on each.
- S2-065 [U] Untrusted web text (excerpts, names, URLs) is rendered as text, and only http(s) URLs become links (a quality and safety rule inferred from product quality). ‖ CP2 excerpt with <img onerror>.

## Signup and login
- S2-066 [P] /signup has signup-email, signup-password, signup-display-name, signup-submit. ‖ UI signup → signed in.
- S2-067 [C] /login has login-email, login-password, login-submit, and signs in. ‖ screens.sign_in.
- S2-068 [U] `auth-error` is present only when there is an error (absent from the DOM otherwise), and shows signup/login refusals. ‖ wrong password; then success.
- S2-069 [P] `current-user` is visible on EVERY screen when signed in and contains the display name; the sign-in survives reload and direct navigation. ‖ visit each route.
- S2-070 [U] `logout-button` signs out; protected data is no longer shown. ‖ UI.
- S2-071 [U] Signed-out visits to data routes lead to a usable sign-in, with no broken screen. ‖ UI fresh context.

## Dossier list `/`
- S2-072 [C] research-domain and research-submit send POST /dossiers; 202 opens /dossiers/{normalised domain}. ‖ shipped.
- S2-073 [U] A 200 (existing dossier, even one another client created after this page read the list) also opens it and starts no build. ‖ create by API, then submit in UI; LOG.
- S2-074 [U] research-error shows any refusal, including an invalid domain; the page stays usable. ‖ "http://x" → error text.
- S2-075 [U] The domain is validated by the server's rule (the UI must not reject or rewrite differently). ‖ spellings.
- S2-076 [U] dossier-search filters as GET /dossiers?q (domain or legal name, server semantics); an older search response must not overwrite a newer one. ‖ UI with delayed first response.
- S2-077 [U] dossier-list holds one dossier-item-{domain} per dossier, ordered by domain ascending, with data-state; text has the domain and, when known, legal name; it links to /dossiers/{domain}. ‖ UI.
- S2-078 [U] The list shows all matching dossiers (beyond the API's 50 default / 200 page): page through or offer more. ‖ 201 dossiers reachable.
- S2-079 [U] empty-dossiers replaces the list when nothing matches (also with an empty service); not shown while loading. ‖ UI.

## Dossier screen
- S2-080 [C] dossier-domain text is exactly the normalised domain. ‖ shipped.
- S2-081 [P] dossier-state text is exactly building, ready or failed. ‖ UI each.
- S2-082 [U] dossier-spent shows spent_units formatted, with data-units = the integer. ‖ UI.
- S2-083 [U] dossier-researched-at contains the formatted researched_at and is absent when null. ‖ UI building/failed.
- S2-084 [P] Six field-{field} elements in stage-1 table order, each with data-status. ‖ shipped checks status, not order.
- S2-085 [P] field-value-{field} only when value non-null, shows it formatted, data-value = API value as text (string unchanged, integer plain digits). ‖ UI.
- S2-086 [U] field-contested-{field} present only when contested. ‖ UI.
- S2-087 [U] field-citations-{field} holds citation-{field}-{n} (from 1) in API order; each contains the excerpt, a link with href exactly the citation url, and data-provider. ‖ UI; screens.has_link_to is exact.
- S2-088 [U] dossier-evidence-link links to the evidence route of this domain. ‖ UI.
- S2-089 [U] dossier-refresh sends POST refresh; the screen then shows building and follows it. ‖ UI; LOG one build.
- S2-090 [U] A refresh while another client's build runs is a normal 202 and the screen follows that build to its end. ‖ API refresh with delay, then UI refresh.
- S2-091 [U] refresh-error shows a refused refresh. ‖ route stub 4xx.
- S2-092 [U] dossier-reload reads again and never starts a build. ‖ LOG/API count.
- S2-093 [U] dossier-not-found replaces the fields when no dossier exists (also for an unusable domain); no fields shown. ‖ UI.
- S2-094 [U] While building, the screen re-reads at least every 2 s (from first sight of building, however reached) until ready or failed, then shows the new fields without reload, and stops polling. ‖ UI request log with delayed build.
- S2-095 [U] Latest read wins: a delayed earlier read (poll or reload) never overwrites a later one, also out of order, and never across a navigation to another domain. ‖ UI route delays.
- S2-096 [U] A failed poll read does not stop polling while the last known state is building. ‖ abort one poll.
- S2-097 [U] No other background polling is required (and none that would break latest-read-wins). ‖ request log when ready.

## Evidence and contested screens
- S2-098 [P] /dossiers/{d}/evidence has six evidence-{field} containers with candidates in API order. ‖ shipped checks one container.
- S2-099 [U] candidate-{field}-{n} (from 1) contains the formatted value and the excerpt and carries data-value, data-provider, data-kind, data-url, data-published-at (the API's RFC 3339 string, empty when null), data-selected "true"/"false". ‖ UI vs API.
- S2-100 [U] For an imported null kind, data-kind is empty and the screen says the kind is unknown. ‖ IMP then UI.
- S2-101 [U] evidence-empty-{field} replaces candidates when there are none. ‖ UI.
- S2-102 [U] The evidence screen handles no dossier and a building dossier cleanly. ‖ UI.
- S2-103 [P] /contested shows contested-list or empty-contested (exactly one, after loading). ‖ UI both.
- S2-104 [U] One contested-item-{domain}-{field} per contested field of ANY dossier (all pages of the list), ordered by domain ascending, then stage-1 field order. ‖ 2+ dossiers, > 50 dossiers.
- S2-105 [U] Each item has data-value = selected value; its text contains the domain, the field and every distinct candidate value; it links to that dossier's evidence screen. ‖ UI.
- S2-106 [U] /contested and the evidence route read the API's data; /contested makes no provider call. ‖ LOG.

## Uncertain outcomes
- S2-107 [U] If a research response is lost (also after the server committed), research-uncertain (nonempty) shows and research-error does not. ‖ UI route: forward then abort.
- S2-108 [U] The same for refresh with refresh-uncertain. ‖ same.
- S2-109 [U] The retry uses the SAME idempotency key and body, until a definitive answer; a changed domain is a new request with a new key. ‖ capture headers.
- S2-110 [U] A successful retry (200 replay included) removes error and uncertainty, shows the dossier, and starts at most one build in total. ‖ LOG.
- S2-111 [U] A confirmed refusal (an HTTP error answer) shows the error, not uncertainty. ‖ 422.
- S2-112 [U] A request that never answers must become uncertain after a client time limit, and double submission is prevented or harmless. ‖ hang route; double click.

## Upgrade from stage 1 (and stage-2 export/import)
- S2-113 [U] POST /_test/import accepts the accepted stage-1 export unchanged (204). ‖ IMP.
- S2-114 [U] Stage-1 accounts, tokens, ids, states, researched_at, spent_units and idempotent responses survive; a browser signed in before the import stays signed in, with no reload or new screen needed. ‖ IMP with UI session.
- S2-115 [U] Imported dossiers appear in the list and on their screens. ‖ IMP UI.
- S2-116 [U] Each imported field gets one candidate for every value that text SERVED to the last ready stage-1 build supports, once per supporting page, excerpt from that text, provider the server of that text. ‖ IMP; compare with the mock LOG served texts of that build. See B-01. **KNOWN GAP: see D-01.**
- S2-117 [U] Imported candidates' kind and published_at are as the export records them, else null; a null kind ranks as aggregator. ‖ IMP.
- S2-118 [U] Imported retrieved_at = the dossier's researched_at. ‖ IMP.
- S2-119 [U] Imported value, status and citations follow from the imported candidates by the rule (not copied from stage 1). ‖ IMP with two served values → contested.
- S2-120 [U] A dossier with no ready build imports with no candidates; one exported while building follows §10. ‖ IMP.
- S2-121 [U] The next ready build replaces imported candidates; a failed one keeps them. ‖ IMP, refresh.
- S2-122 [U] A research or refresh whose response was lost before export is retryable after import with the same key and body; the UI recovers the original response and shows the imported dossier, with no new build. ‖ UI lost response, export/import, retry.
- S2-123 [U] Import makes no provider call. ‖ LOG.
- S2-124 [U] Stage 2's own export/import preserves every §10 item plus candidates (all eight members, order, null kinds), unchanged after a round trip, also after import of a stage-1 export. ‖ export, import, GET equal.
- S2-125 [U] Import validates stage-2 and stage-1 state shapes; invalid → 422 unchanged; providers kernel and browserbase are accepted. ‖ fuzz.
- S2-126 [U] The stage folder has its own Dockerfile, RUN.md, complete source, no .git, and every UI asset; stage-1 limits (2 vCPU, 3 GiB, 60 s start, 5 s requests, 50 in flight) still hold with screens. ‖ clean build, isolated mode.
- S2-127 [U] With every provider call answering within 1 s (429 waits aside) a stage-2 build, which now reads every evidence page and the research-cited pages, still ends within 10 s, also many at once. ‖ 0.9 s delay, 12 and 50 concurrent, statuses equal no-delay.

## CARRY-OVER of stage-1 rulings and entries

Unchanged: S1 §2-§7, §8 routes and idempotency, §10, §11, Appendix A; A-01, A-06, A-07, A-10..A-17, A-19..A-25, A-27, R-01, R-03; the 80-unit budget; exactly one successful domain search; Nimble-only must work.

Changed by stage 2 (proposed; they need the producer's confirmation as new rulings):

| item | change |
|---|---|
| A-02, A-05 | Lite snippets and plain search or extract text are no longer candidate sources: they are not "page text". They serve discovery only. Header lines of BROWSER text are now parsed for Kind and Published and are still never cited. |
| A-03 | Reversed for research: pages cited by this build's research are evidence and must be read. |
| A-04, F5 | A claim now matters mainly for the page it cites. A candidate needs the excerpt in that page's browser text and Appendix A support; it needs no claimed-value match to be a candidate OF THE PAGE (the claim itself stays "not a candidate" if its citation does not support it). |
| A-08 | Browser session loads and browse runs count as provider calls. |
| A-09, R-04 | R-04 must change: 429 waiting time is excluded from the 8.8 s, and a 429 can no longer leave a field unknown (the 4th attempt succeeds). A time cut-off now also changes known/contested and the selected value. |
| A-18 | Browser routes are no longer unknown routes. |
| A-26 | Replaced by the selection rule. All citations of the selected value are returned (MAX_CITATIONS=1 must go). |
| R-02, R-02b | "Re-read only for unsupported fields" and "one URL per field" no longer suffice: every candidate of the current evidence must be gathered again. See B-06. |
| R-05 | Skipping unsignalled pages now also risks a wrong status or selected value, not just a false unknown. See B-07. |
| R-06 | Obsolete as stated: every build needs research (S2-025), so waiting buys nothing and costs time. See B-08. |
| dry stop, "stop once all six are supported" | "All supported" is no longer a stop: every evidence page's candidates matter. Discovery still needs a heuristic stop. |
| S1-047, S1-062, S1-063 | status gains contested; "known exactly when supported" becomes the status table; the value is chosen by the rule. |
| S1-049, snapshot validation | provider may also be kernel or browserbase. |
| S1-056..061 | evidence means browser text, plus research-cited pages. |
| S1-120 | 429 waiting time does not count. |
| S1-159 | Reversed: render is now allowed, and is needed for Nimble-only page text. |

## ECONOMY

What stage 2 obliges a build to gather: (1) one successful domain search; (2) enough company-naming searches to discover the searchable pages; (3) one six-field research run in EVERY build, for its cited pages (25); (4) the BROWSER text of every discovered evidence page and every research-cited page. "Correct" now includes the selected value and status, so a missed page can turn contested into known or pick the wrong value.

Routes to browser text, per page:

| route | cost | notes |
|---|---|---|
| kernel session load + `read(format="text")` | 1 (open 0) | cheapest. WebRouter's handle gives body inner_text. Needs WebRouter's browser extra (Playwright client) in the image. ≤ 4 sessions across all builds. Optional vendor: absent in live runs. |
| browserbase session load | 1 + 2 per open | second choice |
| Nimble extract, render | 3 | required fallback; the only route that must work |
| browserbase browse | 4 | activates disclosures: not stage-2 page text. Never use. |
| plain search / plain extract | 1-16 | NOT page text: static text can differ from what the browser shows, and nothing in a result says whether it does. No conforming shortcut: equality is only known after a browser read. |

- When is render (or a session) needed? Always, for any page whose text supplies a candidate or could. It cannot be told in advance. A plain read followed by a browser read only adds cost.
- Search stays lite (1): it discovers URLs and gives signals for ordering reads. Do not buy fast or deep search text: it is not page text.
- Budget arithmetic: 80 − 25 research − about 3-8 searches leaves 47-52 units. That is about 15-17 pages by Nimble render, or 47-52 by kernel. The sample has 12-22 searchable pages per company, so Nimble-only CANNOT always read everything; kernel can.
- Read order when the budget is short (§9 allows completing with what was obtained): research-cited pages, then company-signalled pages (own host first), then the rest in rank order. Kind and date are unknown before reading, and authority decides selection.
- Never read a URL twice in one build. Research starts at once (it is needed anyway).
- Refusals and 429 cost 0; failed loads and opens cost 0; a lost call costs.

## AMBIGUITIES AND PROPOSED RULINGS

- B-01 (BLOCKER, decide first). **The accepted stage-1 export does not carry the served text.** stage-1/dossier/snapshot.py at 03155744 exports, per dossier, only id, domain, outcome, fields as {value, citations[url, excerpt, provider]}, researched_at and spent_units. With one citation per field, nothing records the other served sentences, or kind or published_at. So S2-116 cannot be met from today's export: a second served value is lost, a field that should import as contested imports as known, and the selected value can be wrong. Stage 2 cannot rebuild it (import may call no provider).
  - Proposed ruling (A): lift the freeze for ONE additive change to stage-1, in a new commit: its export also carries, for each dossier's last ready build, `evidence: [{url, provider, excerpt, kind, published_at}]`, one entry for every served sentence (from any search snippet, extract or research citation excerpt, claim-matching or not) that supports any field under Appendix A. kind and published_at come from a header actually served for that URL, else null. It survives later failed builds, and export during a build holds the pre-build set. Stage-1 import accepts it unchanged. format_version stays 1 (state is opaque, §10). The same text must also be copied into stage-2/. Then re-run the stage-1 gates and I audit the diff. Stage-1 behaviour is otherwise untouched.
  - Why: the spec asks for it of "an export produced by the same team's stage-1 service", and only that service can record what was served.
  - Note: today stage-1 discards an unconfirmed snippet sentence once the full page is read, and may skip claims. For the export, record served sentences when served, before those filters, except truncated fragments (A-02) and header lines.
  - Fallback (B), only if the freeze stands: import builds candidates from the exported citations alone, with null kind and published_at, and records S2-116 as a known gap. Stage-2 import must accept BOTH shapes either way.
- B-02 Candidate identity. Ruling: one per (field, url, same value). Several providers or sentences give one candidate (first supporting sentence in page order; provider = the one that served the browser text used). Why: "once for each such page". Tie-breaks 3-4 still define a total order.
- B-03 Which text can make a candidate in a stage-2 build. Ruling: only browser text this build obtained (rendered extract or session read). Search snippets and plain extracts never do, even when they look identical. Why: citations must appear in the page's text, which only a browser read shows.
- B-04 A research-cited page that cannot be read (errors or budget). Ruling: no candidate from the claim excerpt. Why: it cannot be shown to appear in the page's text. Retry reads within budget and time.
- B-05 Research excerpt absent from the page's browser text. Ruling: no candidate.
- B-06 Refresh (replaces R-02b's re-read clause). Ruling: a refresh may use the previous candidates' URLs to decide what to read first, but reads one only when it is evidence of THIS build (returned by one of its searches or cited by its research); a previous URL that is neither is not read for candidates. This closes R-02's recorded risk, which now matters for status as well. The human-requested "re-read what the last build found first" is kept as an ordering rule: domain search and research first, then the previously cited URLs among them.
- B-07 R-05 in stage 2. Ruling: keep "signalled first", but read every returned page while budget remains, blind ones included when the route is kernel or browserbase (1 a page). On the Nimble-only route keep a cap on blind reads, recorded as a departure from S2-022.
- B-08 Research timing (replaces R-06). Ruling: start research with the first searches in every build, fresh or refresh. Why: it is needed regardless, so starting early costs nothing and protects the 10 s bound.
- B-09 429 policy and the clock. Ruling: wait ≥ 1.1 s and retry until answered (up to 3 retries; session-cap waits until a slot frees or another route is used); 429s never mark a method down; time spent in these waits is excluded from the 8.8 s cut-off and from slow-path measures.
- B-10 Browser vendors. Ruling: Nimble render must work alone. kernel MAY be added as the preferred reader, strictly through WebRouter (`open_browser`, handle `goto`, `read(format="text")`, `release`), with fallback to render when it is absent or failing. No raw CDP code of our own and no browse agent. The director must show that read() text keeps line breaks (A.1) and that the image still runs isolated; under load 4 sessions is a hard cap.
- B-11 published_at form. Ruling: emit the header's RFC 3339 text unchanged when valid (any offset, Z, fractions); compare as instants; duplicate header lines: first wins.
- B-12 Default-kind host. Ruling: the URL's hostname (port ignored), lowercased, one trailing dot and one leading www. removed, equal to the domain; subdomains are not the domain.
- B-13 Accept negotiation. Ruling: HTML when the Accept header lists text/html with q > 0; otherwise JSON. The HTML shell needs no auth and holds no data. The other five browser routes always return HTML for GET. API paths (/dossiers, refresh) are unaffected.
- B-14 Sign-in storage. Ruling: the token is kept in the browser (e.g. localStorage) in a format that survives reload and an import on the same origin; signed-out visits to data routes show or redirect to login.
- B-15 What counts as an unknown outcome. Ruling: no HTTP response (network error, abort, client timeout of about 10 s), a 5xx, or an unreadable body → uncertain. A 4xx with a readable error → refused (a 401 also signs out). Keep the key and body until a definitive answer or until the user changes the domain.
- B-16 "Text contains the domain, the field and every distinct candidate value" (contested). Ruling: show the human field label AND the field name as secondary text, and each distinct value formatted (strings are unchanged).
- B-17 Formats. Ruling: money as full US dollars with grouping ($12,000,000, no rounding); years ungrouped; ranges as "51–200 employees"; times readable with an explicit zone; spent as "N units". data-* attributes carry raw API text.
- B-18 Pages with two different texts across providers in one build (static versus browser). Ruling: only the browser text counts; one candidate per (url, value).
- B-19 Completing on budget. Ruling: a build that cannot read all evidence completes ready with the candidates it has (§9); this is a legitimate limit, not a licence to waste units before reading.
- B-20 Dossier screen for a domain in a browser route that is invalid. Ruling: show dossier-not-found with an explanation; no crash.

## PRODUCER DECISIONS (binding; they settle the proposals above)

- D-01 (B-01). The stage-1 freeze STANDS: the human's instruction is not to change a stage folder once the next spec is open. Fallback B applies. Stage-2 import derives candidates from the exported citations alone, with kind and published_at null (so aggregator authority), retrieved_at = the dossier's researched_at, and value, status and citations from the selection rule. It must also accept a stage-2-shaped export.
  - **KNOWN GAP, S2-116** (stage-2.md, "Existing clients after an upgrade"): "one candidate for every value that text the providers served to the dossier's last stage-1 build that completed ready supports". It cannot be met from our stage-1 export.
  - Evidence: stage-1/dossier/snapshot.py at 03155744 exports for each field only `value` and `citations`. Our stage-1 cites one excerpt a field (MAX_CITATIONS=1). No other served text, kind or publication time is exported, and import may call no provider. So a second served value is lost, a field that should import as contested imports as known, and where the lost value would rank higher the selected value differs too.
  - Size, as an illustration only: in the stage-1 oracle for epoch 0, 11 fields in 9 of the 12 sample companies have two or more supported values. Each is exposed if the build was served the texts for both values. This is not a measurement of any actual export.
  - Unaffected: S2-113..115 and S2-117..125 still apply to what the export does carry.
- D-02. B-02..B-20 are CONFIRMED as proposed. In particular: only browser text makes candidates, and snippets serve discovery only (B-03). A refresh reads only evidence of this build, and previous URLs only order the reads, which closes the R-02 risk (B-06). The R-05 cap on blind reads applies only on the Nimble-only route; with kernel, every returned page is read while budget remains (B-07). Research starts with the first searches in every build, which replaces R-06 (B-08). kernel is the preferred browser-text reader, through WebRouter, falling back to Nimble render (B-10).
- D-03. The CARRY-OVER table is confirmed as stage-2 rulings: A-02/A-05, A-03, A-04, A-08, A-09/R-04 (429 waits excluded from the 8.8 s), A-18, A-26 (all citations of the selected value; MAX_CITATIONS=1 goes for stage 2), R-02/R-02b, R-05, R-06 and the dry stop, plus the changed S1 entries listed there. These apply to stage-2/ only; stage 1's rulings stay as they are for stage-1/.
- D-04. The ECONOMY analysis is the target: kernel at 1 unit a page, Nimble render at 3 only as the fallback.
- D-05 (producer ruling B-21; screens). The stage-2 UI must sign in and render against a STAGE-1 API before the upgrade. Fields without `candidates`, the stage-1 status values (only known or unknown) and missing candidate data must degrade gracefully (for example, the evidence screen shows the cited excerpts or an explained empty state) and never crash. The token format stays stable (B-14). Reason: "a browser signed in before that export/import upgrade must remain signed in afterwards" works only if the browser holds a token issued by stage 1, which import preserves. Probe (editor): sign in on the stage-2 UI with its API calls proxied to stage 1, lose a research response, export, import into stage 2, switch over and retry: still signed in, the original response is recovered, the imported dossier is shown, with no reload and no second build. Bears on S2-114, S2-122 and S2-098..S2-105.
  - Supervisor's notes: against a stage-1 API the screens must not assume `candidates` exists or that status can be `contested`. Cited excerpts shown in place of candidates must not carry `candidate-{field}-{n}` attributes that claim a kind, date or selection the data doesn't have. The S2-098..S2-105 rules apply in full once the stage-2 API answers, without a reload (S2-114).
- D-06 (producer ruling R2-1; reading order, stage-2/). **R2-1 WITHDRAWN: see D-08. No longer in force; B-07 applies as confirmed.** DOSSIER_READ_UNPROMISING=0 is the default: pages whose search snippet shows no field evidence are skipped, except own-host and research-cited pages. It is an accepted departure from B-07 on cost grounds.
  - Supervisor's risk note (S2-022, S2-024; also S2-044 status and the selection rule): a snippet shows only about the first 300 characters, and it is not page text. A candidate on a skipped page whose snippet shows no statement phrase is never gathered. That can turn a contested field into known, select the wrong value, or leave a supported field unknown. On the sample (stage-2 oracle, both epochs, judged on the first 300 characters of served text) the rule would miss no candidate. That is weak evidence, because most sample pages are shorter than 300 characters. It says nothing about longer pages or another corpus.
  - State at 74009b1 when recorded: the code does NOT implement this. The default is 1 (every signalled page is read, as B-07 asks), and when the setting is 0 the exceptions are research-cited, previous-build and snippet-evidence pages, with no own-host exception.
  - Producer decision on D-06 after the item-2 audit: R2-1 is kept, against the supervisor's advice. Reasons given: units per correct field is scored, the sample shows no loss, and the render budget cannot read every page anyway. The code is to get the 0 default and the own-host exemption, and the risk stays recorded. The producer will withdraw R2-1 if the editor's long-page corpus probe shows a lost candidate.
  - Supervisor's note: "the budget cannot read every page" holds on the Nimble-render route. On the kernel route (D-02, D-04) every sample company's evidence pages fit within 80 units (economy-floor-stage2.md), so that reason does not carry over to kernel reads.
- D-07 (producer ruling R2-2; markdown, stage-2/). A sentence makes a candidate only if it appears, with whitespace collapsed, in BOTH the served text and the visible text (the served markdown with the markdown syntax removed). Sentences that contain live markdown are dropped, which is an accepted loss. Text the mock serves stays exact.
  - Supervisor's notes. This keeps S1-050 (copied from served text) and S2-007 (appears in the page's text). The accepted loss is against S2-022 (every value a page supports is a candidate), and so can affect status and the selected value on pages whose supporting sentences carry markdown. "Appears" means as a whole sentence of each text under Appendix A.1 (A-01), not as a substring of a longer sentence: a substring test would let a trimmed sentence through, for example one that dropped a negating phrase. Kind and published_at still come from the header of the visible text.
- D-08 (producer; withdraws R2-1, D-06). The producer's stated condition was met. In the editor's long-page probe on 74009b1 (pages over 1000 characters that name the company, show no field phrase in the first 300 characters and hold candidates further down), the setting 0 missed 2 candidates: founded_year showed known instead of contested, and headcount_range was unknown instead of 501-1000. With the setting 1 the probe passed. DOSSIER_READ_UNPROMISING returns to default 1 (every signalled page is read, B-07), in the engine and RUN.md. The producer accepts the sample cost returning to 936 units an epoch (13.0 per correct field) as the price of not missing candidates. (These probe and cost figures are as reported by the producer; this seat did not measure them.)
- D-09 (producer; amends D-02 on B-10, and D-04). Kernel is DEFERRED, not dropped. It cannot be exercised in this environment: Chromium does not start in the mock here, as both the director and the editor saw (as reported by the producer; this seat did not try it). Time now goes to the later stages, and the producer will revisit kernel if time remains after stage 4. For stage 2:
  - Nimble render is the only reader. The words in D-02 that make kernel the preferred browser-text reader, and D-04's target of 1 unit a page with render only as the fallback, no longer apply. D-07's and D-08's rulings are unchanged. B-07's cap on blind reads applies, since every read takes the Nimble-only route.
  - The stage-2 economy is 936 units an epoch, about 13.0 per correct field (producer's figure), against this seat's kernel floor of about 7.8 (economy-floor-stage2.md).
  - Accepted risk under B-19: budget-limited reads. The floor shows that with render alone 11 of 24 sample company-epochs cannot read every evidence page within 80 units, so status or the selected value can be wrong where an unread page holds a candidate (S2-022, S2-044).
  - Audit at 4aae3e4: S2-012..S2-015 and S2-020 are not applicable while no browser vendor is used. Verdict there: ACCEPT by reading, recorded by the producer.
- D-10 (producer) amends D-09 for stage-3/ only: kernel is the preferred reader there. See stage-3.md. For stage-2/ D-09 stands.
- Note on D-09 (producer's later report, passing on the editor's; not measured by this seat): kernel sessions have since opened on the normal mock here, so D-09's statement that Chromium does not start no longer holds as a settled fact. The cause of the earlier failure is unconfirmed. D-09 still stands for stage-2/, which is frozen and has no kernel reader.
