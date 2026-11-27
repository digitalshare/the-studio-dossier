# Stage-2 screen review checklist

For the editor's screenshot review and the supervisor's code-quality read. Sources: stage-2.md "Screens" to "Existing clients after an upgrade", and ledger ids S2-046..S2-115, S2-122 (rulings B-13..B-17, B-20).

## How to use

- Mark each line **PASS**, **FAIL** or **N/A**, with a screenshot name or note. One FAIL on a testid or behaviour line fails that route.
- Viewports: **375 × 812** and **1440 × 900**. Run every "visual" line at both.
- Items marked `[shot]` need a screenshot at both widths. Items marked `[dom]` are checked in the DOM. Items marked `[flow]` need a scripted interaction.
- Test data: one dossier each of `ready` with known, unknown and contested fields; `building` (delayed provider); `failed` (all providers faulted); an imported stage-1 dossier; 55+ dossiers for paging; and one long-text company (63-character labels, a 200-character URL path with no spaces, a 500-character excerpt, a long legal name). Also an excerpt containing `<img src=x onerror=alert(1)>` and a source URL starting `javascript:`.

## G. Every route, every state

- G1 [shot] No horizontal page scroll: `document.documentElement.scrollWidth <= innerWidth`, also with the long-text data. Nothing is clipped or overlapping; long URLs and domains wrap. (S2-059)
- G2 [shot] One type scale, spacing rhythm, colour set, button style, input style and message style across all routes. No unstyled native-looking controls or raw JSON. (S2-052)
- G3 [shot] The same header and navigation on every route, with links to the list and to contested fields; the current place is evident. Other screens are reachable through the UI. (S2-064, S2-046)
- G4 [dom] Signed in: `current-user` is visible on every route and contains the display name, at 375 px too (not hidden in a closed menu). `logout-button` is reachable. (S2-069, S2-070)
- G5 [flow] Keyboard only: every control is reachable in a sensible order; focus is clearly visible on links, inputs and buttons against their background; Enter submits each form. (S2-061)
- G6 [dom] Every input has a visible, associated `<label>`; a placeholder is not the label. (S2-060)
- G7 [dom] Contrast: body text ≥ 4.5:1; large text and control borders, focus ring and state badges ≥ 3:1; badge text ≥ 4.5:1. Disabled and muted text stays readable. (S2-062)
- G8 [shot] States are told apart without relying on colour alone (word, icon or shape): known, unknown, contested, building, failed, loading, success, refused, uncertain. (S2-054)
- G9 [shot] Loading: a visible loading state while data is pending; no flash of an empty state or of "not found" before the first answer. (S2-063)
- G10 [flow] API read fails (blocked or 500): a clear error with a way to retry; no blank screen, endless spinner or stack text. (S2-063)
- G11 [dom] All CSS, JS, fonts and icons load from the service's own origin; the network log shows no other origin; the console shows no errors on the happy paths. (S2-050)
- G12 [flow] Untrusted text shows literally (no script or image runs); only `http:` and `https:` URLs become links. (S2-065)
- G13 [shot] People-first values: money `$12,000,000`; years `2014`, never `2,014`; ranges like `51–200 employees`; times readable with a zone; units as `N units`; no snake_case field keys or raw ISO strings as the primary text. IDs are not shown. (S2-056, B-17)

## R1. `/` — dossier list

- R1.1 [dom] `research-domain` (labelled input) and `research-submit`; research is visibly the primary action. (S2-058, S2-072)
- R1.2 [flow] Submit sends POST /dossiers with the typed text; 202 opens `/dossiers/{normalised}`; no navigation before the answer. (S2-072, S2-051, S2-075)
- R1.3 [flow] A domain that already has a dossier (200), including one just created through the API, opens it and starts no build. (S2-073)
- R1.4 [flow] An invalid domain shows `research-error` with a readable message; it is absent otherwise; the input keeps its text. (S2-074)
- R1.5 [flow] Double click or repeated Enter starts at most one build and shows a pending state. (S2-112)
- R1.6 [flow] Lost response (request forwarded, then aborted): `research-uncertain` with non-empty text, no `research-error`; retry sends the same key and body; success removes both and opens the dossier. A changed domain uses a new key. (S2-107, S2-109, S2-110, B-15)
- R1.7 [shot] Refused and uncertain look different from each other and from success. (S2-054)
- R1.8 [dom] `dossier-search` is labelled and filters by domain or legal name as the API's `q` does. A slow earlier answer never replaces a newer one. (S2-076)
- R1.9 [dom] `dossier-list` holds `dossier-item-{domain}` in domain order, each with `data-state`, the domain, the legal name when known, and a link to `/dossiers/{domain}`. (S2-077)
- R1.10 [shot] Items show their state as a word and badge; building and failed stand out. (S2-054)
- R1.11 [flow] With 55+ dossiers (and over 200), every one can be reached. (S2-078)
- R1.12 [shot] `empty-dossiers` replaces the list for no dossiers and for no match, with helpful text; it is not shown while loading or after an error. (S2-079, S2-063)

## R2. `/dossiers/{domain}`

Check in states: ready (known + unknown + contested), building (first build), building (refresh), failed (first build), failed refresh after ready, imported, not found.

- R2.1 [dom] `dossier-domain` text is exactly the normalised domain (no label inside it), also when reached as `/dossiers/WWW.{DOMAIN}`. (S2-080, S2-049)
- R2.2 [dom] `dossier-state` text is exactly `building`, `ready` or `failed` (decoration through CSS only, no extra text inside). (S2-081)
- R2.3 [dom] `dossier-spent` is formatted, with `data-units` = the integer. (S2-082)
- R2.4 [dom] `dossier-researched-at` contains the formatted time; it is absent from the DOM when null. (S2-083)
- R2.5 [dom] Six `field-{field}` in the order legal_name, hq_city, ceo, founded_year, headcount_range, funding_total, each with `data-status`, and a human label. (S2-084)
- R2.6 [dom] `field-value-{field}` only when the value is non-null, formatted, with `data-value` = raw API text (integers as plain digits). (S2-085)
- R2.7 [dom] `field-contested-{field}` only when contested, readable as words. (S2-086)
- R2.8 [shot] At a glance: value and status are the most prominent things in each field; known, unknown and contested are unmistakably different; unknown says so and shows no empty citation box that looks broken. (S2-053, S2-054)
- R2.9 [dom] `field-citations-{field}` with `citation-{field}-{n}` from 1 in API order; each has the excerpt as quoted text (`blockquote` or `q` styling), a link whose `href` is exactly the citation URL, and `data-provider`. Provider is readable as a word. All citations of the selected value are present. (S2-087, S2-057, S2-055, S2-043)
- R2.10 [shot] Citations sit directly beside or under their value, never in a distant list; many or long citations stay scannable at 375 px. (S2-053)
- R2.11 [dom] `dossier-evidence-link` goes to this domain's evidence route. (S2-088)
- R2.12 [flow] `dossier-refresh` is a clear primary action; it sends the POST, then the screen shows building without a reload and follows to the end. A refresh while another client's build runs behaves the same. (S2-089, S2-090, S2-058, S2-051)
- R2.13 [flow] While building, reads happen at least every 2 s from first sight of building (direct visit included); they stop at ready or failed, and the new fields appear without a manual reload. One failed poll doesn't stop polling. (S2-094, S2-096, S2-097)
- R2.14 [flow] `dossier-reload` reads again and sends no POST. (S2-092)
- R2.15 [flow] Latest read wins: delay an earlier poll or reload past a later one; the later data stays. Navigate to another domain while a read is pending: the old answer never appears there. (S2-095)
- R2.16 [flow] Refused refresh shows `refresh-error`; a lost response shows `refresh-uncertain` (non-empty) and no error; retry uses the same key; success removes both. (S2-091, S2-108..S2-111)
- R2.17 [shot] Building: clear progress state; previous values stay visible during a refresh and are not presented as new. Failed: clearly failed, says previous values are kept if any. (S2-054, S2-033)
- R2.18 [dom] `dossier-not-found` replaces the fields for an unknown or unusable domain; no `field-*` elements; there is a way back. (S2-093, B-20)

## R3. `/dossiers/{domain}/evidence`

- R3.1 [dom] Six `evidence-{field}` containers; children in API order. (S2-098)
- R3.2 [dom] `candidate-{field}-{n}` from 1: formatted value and excerpt as text; `data-value`, `data-provider`, `data-kind`, `data-url`, `data-published-at` (the API's string, empty when null), `data-selected` "true"/"false". (S2-099)
- R3.3 [shot] The selected candidate is obvious (word or icon, not colour alone); kind, provider and publication time read as words; a missing date and an unknown (imported) kind say so; each excerpt is quoted and links to its URL. (S2-055, S2-057, S2-100)
- R3.4 [dom] `evidence-empty-{field}` instead of candidates when there are none. (S2-101)
- R3.5 [shot] Candidates are easy to compare within a field; at 375 px they stack without a wide table. (S2-059, S2-052)
- R3.6 [shot] Building and not-found are handled; there is a way back to the dossier. (S2-102)

## R4. `/contested`

- R4.1 [dom] Exactly one of `contested-list` or `empty-contested` once loaded. (S2-103)
- R4.2 [dom] One `contested-item-{domain}-{field}` per contested field of every dossier (also beyond 50 and 200 dossiers), ordered by domain, then field order. (S2-104)
- R4.3 [dom] Each has `data-value` (selected, raw), text with the domain, the field label and field name, every distinct value formatted, and a link to that dossier's evidence screen. (S2-105, B-16)
- R4.4 [shot] The selected value stands out from the other values; items are scannable. (S2-053)
- R4.5 [shot] Empty and loading states are considered; a partly failed load says so and doesn't show `empty-contested`. (S2-063)

## R5. `/signup` and `/login`

- R5.1 [dom] `signup-email`, `signup-password` (type password), `signup-display-name`, `signup-submit`; `login-email`, `login-password`, `login-submit`; all labelled, with autocomplete hints. (S2-066, S2-067, S2-060)
- R5.2 [flow] `auth-error` is absent until there is an error, then readable (email taken, short password, wrong password); it clears on success. (S2-068)
- R5.3 [flow] Success signs in, shows `current-user`, and survives reload and direct navigation. Logout removes protected data. (S2-069, S2-070)
- R5.4 [flow] A signed-out visit to /, a dossier, evidence or contested gives a usable sign-in. A 401 during use signs out cleanly. (S2-071, B-14, B-15)

## U. Upgrade (once, with a session)

- U1 [flow] Signed in, then import the stage-1 export between requests: still signed in, with no reload; imported dossiers are in the list and open on their screens. (S2-114, S2-115)
- U2 [flow] A research or refresh whose response was lost before export: retry after import recovers the original response and shows the dossier, with no new build. (S2-122)

## Q. Code-quality read (supervisor)

- Q1 UI code is separate from API and research code, in small named modules; no screen is one huge file or HTML built by string concatenation of untrusted data.
- Q2 One place each for API calls (with the bearer token and error mapping), value formatting, state badges, and routing. Formatting isn't repeated per screen.
- Q3 Polling and latest-read-wins use one explicit mechanism (a request sequence or abort), cancelled on navigation; no stray timers.
- Q4 Idempotency keys are created per intent and kept until a definitive answer, in one place.
- Q5 Text enters the DOM through text nodes or an auto-escaping template; link URLs are checked for scheme.
- Q6 Design tokens (colour, spacing, type) are defined once; no scattered literals; no dead CSS or JS.
- Q7 No CDN, remote font or runtime download; any third-party asset is vendored with its licence noted; RUN.md says how the UI is built and served.
- Q8 No behaviour keyed to test data, test ids used only as attributes (not as logic or styling hooks that break when the id changes), and no sample domains or values in the code.
