# Dossier — stage 4

An HTTP service that researches companies by web domain and keeps a dossier of six fields,
each with every candidate value its evidence supports and the one a fixed rule selects
(specs `stage-1.md` and `stage-2.md`), their change over time with executives
(`stage-3.md`), and which independent sources stand behind each value, with investors
(`stage-4.md`).

## Build and start

From this folder:

```sh
docker build -t dossier-stage2 . && docker run --rm -e PORT=8080 -p 8080:8080 dossier-stage2
```

`GET http://localhost:8080/health` answers `{"status": "ok"}` within a couple of seconds.
No manual setup: every dependency is installed during `docker build`. State is kept on the
container's own filesystem (`/app/data`, no volume): it survives `docker kill` and
`docker start` of the same container, and a new container starts empty.

### Beside the mock web

Start the mock web (see the kickoff repository's `challenges/dossier/web/README.md`) on a
Docker network, then point the provider variables at it:

```sh
docker run --rm --network dossier -p 8080:8080 \
  -e PORT=8080 \
  -e NIMBLE_API_KEY=local -e NIMBLE_BASE_URL=http://web:8080/nimble \
  -e TAVILY_API_KEY=local -e TAVILY_BASE_URL=http://web:8080/tavily \
  dossier-stage2
```

Against the live providers, pass a real `NIMBLE_API_KEY` and leave `NIMBLE_BASE_URL` unset
(never set it to an empty string; an empty value is removed before the SDK sees it).

## Environment

| Variable | Default | Meaning |
|---|---|---|
| `PORT` | `8080` | Port to listen on (`0.0.0.0`) |
| `DOSSIER_DATA_DIR` | `/app/data` in the image | Where the state journal (SQLite) lives; unset: memory only |
| `NIMBLE_API_KEY` | — | Nimble credential; without it builds end `failed` |
| `NIMBLE_BASE_URL` | Nimble's live endpoint | Nimble endpoint (the mock's `/nimble` route in tests) |
| `TAVILY_API_KEY` | — | Optional; enables Tavily as the domain-search fallback |
| `TAVILY_BASE_URL` | Tavily's endpoint | Passed to WebRouter as `provider_config["tavily"]["api_base_url"]` |
| `KERNEL_API_KEY` | — | Kernel credential. Kernel sessions are used only when this or `KERNEL_BASE_URL` is set |
| `KERNEL_BASE_URL` | Kernel's endpoint | Passed to WebRouter as `provider_config["kernel"]["base_url"]` (the mock's `/kernel` route in tests) |

Research strategy knobs (the defaults are the measured best; see "Research" below):

| Variable | Default | Meaning |
|---|---|---|
| `DOSSIER_NAME_SEARCHES` | `1` | Last discovery step: searches by the company's name, when budget remains |
| `DOSSIER_READ_UNPROMISING` | `1` | Last read step: also read returned pages that name the company but whose snippet shows no field evidence (ruling B-07; ruling R2-1, which set `0`, is withdrawn). `0` skips them, except own-host pages: cheaper, but a long page whose first lines name no field can hold candidates |
| `DOSSIER_MAX_BLIND_READS` | `3` | Pages read per build that do not name the company (R-05 / B-07 on the Nimble-only route); negative reads them all |
| `DOSSIER_TAVILY_FALLBACK` | `1` | Domain search via Tavily when Nimble refuses it (needs `TAVILY_API_KEY`) |
| `DOSSIER_CALL_TIMEOUT` | `40` | Seconds per provider request (at least 30) |
| `DOSSIER_BUILD_SECONDS` | `270` | The engine's own end for a build (150 to 280; a 290 s backstop ends every build) |

## Stack and why

- **Python 3.12.** The service may reach providers only through WebRouter (`web_router`),
  which is a Python package. Calling it in-process (`AsyncWebRouter`) avoids running and
  supervising a second helper process and a cross-process protocol.
- **Starlette on uvicorn (uvloop, httptools), one process, one event loop.** Up to 50
  requests in flight are served concurrently by asyncio; CPU-heavy work (password hashing)
  runs in worker threads so the loop stays responsive inside the 5 s request timeout.
- **In-memory state, journalled to SQLite** (`dossier/journal.py`). Reads are served from
  memory. One process with one event loop makes every mutation between two `await`s
  atomic, which gives the one-at-a-time semantics of spec §11 without locks. Every write
  is also committed to a SQLite file (stdlib `sqlite3`, WAL, `synchronous=NORMAL`, which
  survives a killed process) in one transaction before the request is answered, so
  whatever was answered survives an abrupt stop (stage 3, Restarts): users, tokens, stored
  idempotent responses, each dossier (its export shape; each completed build is its own
  row, written once; a running build's start, batch, spend and outstanding units), the
  feed and its counters, batches, and the clock once set. A provider call's units are
  written as outstanding before the call is sent and settled with its answer in the same
  write as any charge (ruling H-13), so no billed unit is lost at a kill. A call is charged
  on every exit once its request may have gone (an answer, a lost call, a cancellation or
  any unforeseen error); one that fails while its request is built, before anything is sent,
  is not. Reset and import
  rewrite it in one transaction. A failed commit, or a transaction that cannot start, stops
  the process (exit 70), so the restart serves what the disk holds. On start the file is
  loaded; a build that was running at the stop ends `failed` at once (ruling H-12): logged
  at its own time with its spend plus its outstanding units (counted in its dossier and its
  batch, whose state is then `done`; a sent call is settled whatever ends it, so a batch
  never counts past its budget; should a journal ever hold more, every unit is still
  counted, logged, and the journal loads again, while an import of it is refused), the dossier's fields, history and feed as they were;
  no call is made after the restart. The clock reads what it read before (import never
  sets it). `DOSSIER_DATA_DIR` names the directory (the image
  sets `/app/data`); unset, nothing is written (the in-process tests).
- **scrypt** (stdlib `hashlib`) for passwords: no native build dependency, sized at
  n=2^14, r=8 (16 MiB, tens of ms per hash).

`requirements.txt` is the dependency manifest (it lists `webrouter>=0.12.0`);
`constraints.txt` pins the exact versions the image was checked with.

## Layout

| Path | What it holds |
|---|---|
| `dossier/__main__.py` | Entry point: listens on `0.0.0.0:$PORT` (default 8080) |
| `dossier/app.py` | Route table, error handlers, and the guard that turns any unexpected error into an envelope (never a 5xx) |
| `dossier/routes/control.py` | `/health`, `/_test/reset`, `/_test/clock`, `/_test/export`, `/_test/import` |
| `dossier/routes/auth.py` | `/auth/signup`, `/auth/login` |
| `dossier/routes/dossiers.py` | `/dossiers…` endpoints and their order of checks; hands browser requests for `/dossiers/{domain}` to the screens |
| `dossier/routes/batches.py` | Stage 4: `POST /batches` (the third idempotent write path) and `GET /batches/{id}` |
| `dossier/routes/screens.py` | The browser routes: the HTML shell and `Accept` negotiation |
| `dossier/web/shell.html` | The one HTML page every screen starts from |
| `dossier/web/static/` | The browser client (below), served at `/static/` |
| `dossier/idempotency.py` | Replay / key-reuse decisions for the three idempotent write paths (bodies compared as JSON, types included) |
| `dossier/builds.py` | Background builds: one task per build, spend charged once known, 290 s backstop; a completing build's record, history and feed entries |
| `dossier/timeline.py` | Stage 3: build records, history and feed entries, the change/correction rule, `as_of` and the page-version rules of `/values` |
| `dossier/research/__init__.py` | The engine interface (`ResearchEngine`, `BuildJob`) and result types |
| `dossier/research/support.py` | Appendix A: sentences, formats, and when an excerpt supports a value |
| `dossier/research/pages.py` | Page texts: header vs prose, which sentences of a cut snippet are whole |
| `dossier/research/lineage.py` | Stage 4: lineage header values, the kind rule, lookalikes, origins (rules 1-4) |
| `dossier/research/evidence.py` | Supported excerpts gathered by a build, as candidates (one per page and value), and the default page kind |
| `dossier/research/selection.py` | The selection rule (authority, recency, URL, provider, value) and known / contested / unknown |
| `dossier/research/gateway.py` | Every provider call: WebRouter, pricing, the 80-unit budget, retries, timing rules |
| `dossier/research/pool.py` | Stage 4: a batch's budget shared by its builds (even shares, lending, never exceeded) |
| `dossier/research/kernel.py` | The shared pool of kernel browser sessions (the 1-unit page reader) and when it overflows |
| `dossier/research/engine.py` | The research strategy: which call to make next, cheapest first |
| `dossier/journal.py` | Durable state: the SQLite journal every write commits to before answering, and loading it at start |
| `dossier/snapshot.py` | Export/import of the whole state (stage-4 shape, marked and complete); import of our stage-1, stage-2 and stage-3 exports |
| `dossier/store.py` | The in-memory `State` (users, tokens, dossiers, stored responses) and the `Store` that swaps it |
| `dossier/domains.py` | Domain normalisation and validation |
| `dossier/clock.py` | The test-controlled clock and strict RFC 3339 parsing/formatting |
| `dossier/inputs.py` | JSON body, typed fields, query integers, bearer token, `Idempotency-Key` |
| `dossier/errors.py`, `dossier/responses.py` | Error envelope and JSON responses |
| `dossier/passwords.py` | scrypt hashing |
| `tests/` | In-process tests: API with a fake engine, research with a fake WebRouter, selection, screens (not part of the image) |

Reset and import build a fresh `State`, swap it in and cancel the builds of the old one;
work that started before keeps a reference to the old state, so nothing it writes
afterwards is visible. A dossier tracks the outcome and fields of its last completed build
separately from the running build, which is what export snapshots.

Tests: `pip install -r requirements.txt pytest httpx` then `python -m pytest -q tests`
from this folder.

## Screens

The screens are rendered in the browser from the JSON API: plain ES modules, no build step,
no framework, system fonts. The server sends one HTML shell for `/`, `/login`, `/signup`,
`/contested` and `/dossiers/{domain}/evidence`, and for `/dossiers/{domain}` when `Accept`
lists `text/html` with a q above 0; any other request to `/dossiers/{domain}` gets the JSON.
The shell needs no sign-in; the client sends the bearer token, kept in `localStorage`, so
a browser stays signed in across an export/import upgrade.

| File in `dossier/web/static/` | What it holds |
|---|---|
| `app.js` | Router, top bar (`current-user`, `logout-button`), redirect to sign-in |
| `api.js` | Requests and their outcome: ok, refused (an HTTP 4xx) or uncertain (no answer within 10 s, a 5xx or an unreadable body); `Write` keeps one key and body for retries; `Reads` makes the latest read win |
| `format.js` | Field order and labels; people-first values, times (UTC), kinds, providers |
| `dom.js` | Element builder (text only, never HTML; links only for http/https URLs), notices |
| `views/*.js` | One module per screen: `list`, `dossier`, `evidence`, `contested`, `auth` |
| `styles.css` | The visual system: tokens, status colours with symbols, one breakpoint at 480 px |

Behaviour worth knowing:
- An uncertain research or refresh shows `research-uncertain` / `refresh-uncertain` with a
  Retry that resends the same key and body; only a 4xx shows the error element.
- While a dossier is `building` it is read every 1.5 s, timed from the start of each read,
  until a read shows `ready` or `failed`; a failed read does not stop that, and a refresh
  answered 202 shows `building` at once and starts the polling. Every read takes a ticket
  when it starts; an answer is drawn only if its ticket is newer than the last one drawn,
  so a delayed earlier answer never overwrites a later one and slow reads still apply.
- Every request, body included, has 10 s; past that its outcome is uncertain.
- `/contested` reads the whole list, then each dossier, six at a time.
- An empty value says the same on every screen (`format.noValueText`): "Not found in the
  sources read" only once a research has completed; before that "Researching…", "No
  source could be reached yet" (a failed first build) or "Not researched yet".
- Executives (stage 3) appear as a full-width card after the six fields on the dossier
  screen (one row per title with its person and sources) and as a section on the evidence
  screen (candidates by title), and a title whose sources name different people is marked
  contested there. They carry no test ids, and `/contested` lists only the six
  fields (the screens' test ids name those six).
- Investors (stage 4) appear as a full-width card after Executives on the dossier screen
  (one compact row per investor: its own independent sources and the pages naming it,
  each quote on one clipped line (whole on the evidence screen); then the names one independent source gives,
  which are not listed; with names but no member it says "No name meets the rule yet") and
  as a section on the evidence screen (members first, then the names not listed, each with
  its own independent sources and candidates). Every field card and evidence section says
  which independent sources stand behind its value ("2 independent sources: …", for
  executives and investors "… across all listed names: …", and "Corroborated since …" when
  set), and every source shows its origin ("Origin: wire.test"). On a contested card
  "Sources disagree" stays right under the value. No test ids are added; `/contested`
  still lists only the six fields.
- A 401 on any read or write signs the browser out and opens sign-in, coming back after
  (one place: `api.js`).
- Against a stage-1 API (before an export/import upgrade, ruling B-21) the screens work
  unchanged: fields without `candidates` show their cited sources on the evidence screen,
  with a note that page kind and publication time are not known, and no `candidate-*`
  element claims a kind, date or selection the data lacks. The token format is the same,
  so the browser stays signed in across the upgrade.

## Change over time (stage 3)

Every completed build is kept (`timeline.BuildRecord`): its time (the clock when its
request was received), outcome and spend, and for a ready build the candidates it gathered
and every page it read, each page with its `true_from` (a page version; a page read with
no candidate is still one, ruling G-01). Everything below is derived from these records,
so it answers the same after an export/import.

- `true_from`: the page's `Effective: YYYY-MM-DD` header line, else the UTC date of its
  `Published` time, else null (first header line of each name counts). `learned_at` of a
  candidate: the first build that gathered the same field (title for executives), value,
  URL and provider, kept per dossier in a first-seen store; of a field: the build that made
  its value the selected value (from history).
- History: a ready build adds one entry per field whose selected value changed: `initial`
  on the dossier's first ready build, else `correction` when both values are dated and the
  new date is on or before the old one (compared with the field as shown just before the
  build, G-05), else `change`. Executives are typed title by title. Every non-initial entry
  is also a feed entry; `seq` grows across all dossiers, in field order within a build.
  A build completes in one synchronous step, so readers see all of it or none of it.
- Executives: `cfo`, `coo`, `cto` are Appendix A fields with the ceo name rules and their
  own phrases; selection runs per title; the field lists the selected person of each title.
  Research still asks for the six fields; its cited pages are executives evidence too.
- `GET /dossiers/{d}?as_of=` is the latest ready build at or before `as_of` (instants;
  last in build order on ties); `spent_units` counts every build up to then. An unencoded
  `+` in `as_of` arrives as a space and is read back as `+` (G-02).
- `GET /dossiers/{d}/values?true_at=&as_of=` takes the page versions of the ready builds
  known at `as_of` in build order: a later version of a URL replaces earlier ones dated on
  or after it (all of them when undated) and ends the latest one it does not replace; the
  candidates of the versions holding on `true_at` go through the selection rule.
- `GET /dossiers/{d}/history` and `GET /changes?since=&limit=`.
- Upgrades: the stage-4 export is marked `"stage": 4` in `state` (ruling H-15) and holds
  every build, history, feed, first-seen store, candidate origins, investors and batches
  (and the clock, which import never applies); it round-trips exactly. A stage-3 export
  (unmarked, with a feed) keeps its builds; it has no investors (unknown, no history, in
  every kept build) and no origins (each candidate takes its URL's host, H-14). Our stage-1
  and stage-2 exports hold no builds (ruling C-01, gap S3-UPG): each dossier becomes one
  ready build at its `researched_at` with the exported candidates (`true_from` from
  `published_at`), one `initial` entry per valued field, and an empty feed. Only a stage-4
  export may hold batches, and none whose id `b_N` is one `next_batch_seq` would issue
  again. A string the journal stores as a key column (a user id, a token, a batch id) must
  be valid UTF-8, so one with a lone surrogate is 422 (ruling C-14); an email or display
  name with one imports, kept escaped in its JSON document.

## Independent sources and investors (stage 4)

- Lineage (`research/lineage.py`): `Registrant`, `Canonical` and `First-Published-By` are
  read from a served page's header lines only (with markdown escapes undone and nothing
  else, so a URL keeps every character, `pages.header_meta`), first line of each name, valid
  values only (H-01: a domain normalised as §4 and a valid host; a Canonical an absolute
  http(s) URL with a valid host, compared with the page's URL as written). With no valid
  Registrant line a page's registrant is its URL's host (when it is not a valid domain:
  as written, lower-cased, without surrounding whitespace, so every page has an origin).
  `lineage.canonical_origin` makes every origin (never cut, however long) and
  `lineage.is_origin` is the one check an import and the journal apply, so the service
  never writes an origin it cannot load. A URL with no host (`https:///p`) is not a usable
  page (C-10): a search hit or research citation with one is skipped, so it makes no
  candidate, citation or version and is never read as an original; as a Canonical it is
  invalid; an import holding one is 422.
- Kind: `own` only when the registrant is the company's domain (with no Kind line, the
  URL's host must be too, H-02); any other page that is or would be `own` is `aggregator`.
  A lookalike states `Kind: own` with a valid Registrant other than its own host.
- Origin, first rule that applies: First-Published-By; the original's origin when the
  Canonical URL is not the page's own (at most 3 Canonical URLs followed in a row, a fourth
  or an unserved one gives that URL's host); the company's domain for a lookalike; the
  registrant. A read round that binds (it would leave less than 1 unit of the build's
  budget or batch share, at the route's price) holds 1 unit back for an original in both
  ledgers, and its lowest-ranked read that needs that unit waits; once the round's texts are
  in and no copy took the unit, it goes back and that read starts if it still fits (ruling
  C-08; two or more copies in one binding round may still lack units, P4-03). Otherwise
  nothing is held. As a page's text arrives, before anything else runs, a Canonical line
  that needs an original takes the held unit, or books its fetch's unit ahead of the build's
  reads not yet sent, taking units back from the lowest-ranked ones queued below the page
  (ruling C-07; a unit no fetch uses goes back). Once the page shows candidates,
  its origin is resolved beside the build's later steps (pages at the same time, a chain in
  order; each further link books ahead the same way), and the build waits for every origin
  before it ends. An original is obtained once per build: from this build's browser read of
  it when one has started in the round, else by one plain Nimble extract (1 unit; Tavily's,
  2 units, only when Nimble refused or lost it), shared by every page that needs it; the URL
  is fetched once. That header fetch is not a read: a page fetched only for its origin
  never enters the reading queue, which holds cited pages and search results; one that is,
  or later becomes, either (research cites it, a later search returns it) is still read as
  evidence in its turn. An original that is the
  round's read waiting for the held unit is read at once, as evidence, not fetched for its
  header. Each browser read records its outcome: a page, an answered "no page", or a failure (empty
  text counts as a failure, not as "no page", H-03). An original whose read was answered with
  no page is not fetched again (its host stands in); one whose read failed is fetched once,
  that fetch shared by every copy waiting on it, with the unit booked for it. A unit booked for an
  original is used by that page's own fetch or given back, exactly once; the budget refuses
  (and logs) any give-back beyond what is reserved. A page fetched only for its
  origin is not evidence (H-04). If no provider can serve it in budget and time, its host
  stands in (logged). Origins are checked on import and when the journal loads by the same
  rule that produces them (`lineage.is_origin`), so any host the engine meets survives.
- Each candidate shows `origin`; each field `origins` (the distinct origins behind the
  selected value: its candidates, or every member's for executives and investors),
  `corroborated` (two or more, for every member) and `corroborated_since`, computed from
  the kept builds (`timeline.corroborated_since`): the earliest ready build after which the
  value (each member, from the build after which it last became one) had two or more
  standing origins, gathered by any ready build since; for several members the latest of
  their first qualifying builds (H-05). `as_of` uses the builds up to then; imported
  candidates count at their build's time, and with no recorded origin take their URL's host
  (H-14).
- Investors: Appendix A rules 1-4 with the phrases investor, investors, led by, backed by,
  participated (`support.investor_names`); the company's name and the phrases separate the
  words; a run of two or more capitalised words ending Ventures, Capital, Partners, Fund,
  Investments, Holdings or Equity is a name, and with an amount in the sentence so is the
  run right after "led by " or "backed by ". One candidate per page and name. A name is a
  member when a candidate of it is on an `own` or `filing` page or its candidates have two
  or more origins (`selection.investors_view`); the value is the members' names in code
  point order, `known` exactly when there is one. History is typed by name (H-06: a removed
  name makes a `change`), and a build numbers its feed entries with investors last.
- The investor phrases are snippet signals, and "investors" joins the one combined search;
  investors get no aimed search of their own.

## Batches and provider failure (stage 4)

- `POST /batches` (`routes/batches.py`): token, `Idempotency-Key`, JSON object, replay
  (200) or key reuse (409; bodies compared as JSON with their types, so `true` is not `1`,
  on all three write paths, H-07), types (400: `domains` not an array of strings, checked
  before any value), values (422: `domains` missing, empty, over 50, an invalid or repeated
  normalised entry; `budget_units` missing, not a JSON integer literal, or outside 1 to
  100000). A domain with no dossier gets one and its first build, at the request's time;
  a domain that has one is not researched and costs the batch nothing.
- Shared budget (`research/pool.py`): every unit a batch build reserves is reserved against
  the batch too, in-flight calls included, so a call that would not fit is not made (H-08).
  Each build is first granted an even share (at most 80); a build that needs more takes
  what no build was granted; a build that ends gives back what it did not use (H-10). A
  build buys research only when its first searches and then six reads of the cited pages
  still fit, the reads priced as a read would go at that moment: kernel's unit when a
  session is free or the queue would serve it in time, else a render's 3 (H-09); its aimed
  searches keep six reads' worth free. A build
  left with nothing it can call obtains nothing and ends `failed`.
- `GET /batches/{id}`: the owner's only (else 404). `state` is `running` while a build the
  batch started runs, then `done` (H-11; a batch that started none is `done` at once);
  `dossiers` shows each dossier's current state; `spent_units` is what its builds' calls
  cost, never more than `budget_units`.
- Provider failure: a refused call (429, 5xx) costs nothing and is tried again after more
  than a second; a read that kernel fails is rendered; a research run that fails leaves
  the build to its searches and reads; a build whose every call fails ends `failed`. The
  domain search goes to Tavily (8 units) when Nimble refused it or never answered it,
  never for want of budget or time. A JSON integer too long to convert is read as a huge
  integer of its sign, so an out-of-range `budget_units` of any length is 422.

## Research

A build reaches providers only through WebRouter (`web_router`, in process), Nimble by
default. Every candidate matters (a missed page can turn a contested field known or change
the selected value), so a build gathers all the evidence its budget allows (the full order
is at the top of `dossier/research/engine.py`):

1. At once: the search whose query is exactly the domain (lite, 1 unit), one lite search
   naming every field's key word, and the research run (25 units), needed in every build
   because the pages its claims cite are evidence (ruling B-08).
2. Lite searches aimed at each field, beside reading what step 1 returned.
3. The pages the research cites, and the rest of what the searches returned; then, if
   budget remains, searches by the company's name and their pages.

Candidates come only from a page's browser text (ruling B-03). The preferred reader is a
kernel browser session (ruling B-10; `research/kernel.py`), 1 unit a page: WebRouter's
`open_browser("kernel")`, then `goto` and `read(format="text")` per page, sessions released
when idle 20 s. At most 4 sessions are open across the service, each loading one page at a
time. Kernel is used for every page whenever it can serve it (ruling R3-1). A read goes to
a Nimble render instead when kernel is not configured, an open is refused with no session
open (the pool rests 30 s, or 1.1 s after a 429 "too many sessions"; with sessions open, a
429 only stops new opens for 1.1 s while they keep serving), a session is gone (the read
tries past every stale session to a fresh one first), the session's text does not look like
a page's (empty, one long line with no line breaks, header lines merged or not ended by a
blank line), kernel answers the load with an error status other than 404/410, or no
session is free and the wait for one would not fit. A free session (idle, or room to open
one) is always used. A read with none free queues only while its expected wait (reads
ahead, 4 at a time, at the pool's median load time) fits: against Nimble's live endpoint a
bounded 10 s; otherwise it must leave time to load the page and to render it if the wait
runs out (1 s beyond the build's median answer time), all before the 8.8 s cut-off of
ruling R-04, in either regime. So a burst of builds is served by kernel as far as kernel
can serve it in time, and only the rest goes to render (S3-KQ).

Page reads keep their priority order in the budget (N1; `gateway.Budget`). Each read takes
a ticket in reading order. A kernel read reserves its unit and claims the 2 further units
its fallback render would need; a render waiting for units is a request for all 3. A
render may reserve only what the claims and requests of earlier tickets leave, and a
kernel read only what their requests leave; a request waits while earlier tickets are open
or later reads still hold units that may come free. A kernel read that holds its unit but
has not been sent (queued for a session) gives it up to an earlier ticket's need, the
lowest-ranked such read first (ruling C-07): a render after a kernel failure, timeout or
rejected text, or an original's fetch for that page. The unit leaves the build budget and
the batch pool together, and the read leaves the queue without loading; nothing is sent
without a reserved unit. It then asks for a render in its own turn, like a failed read, so
units that come free later go to it before any lower-priority page's render. A read's units are recorded under its ticket, and only that record settles
them: a unit taken back leaves the record, so a read evicted and then cancelled settles
nothing twice; a read cancelled while it waits for a session gives back any session it was
handed. So a failed read's render keeps its turn: no lower-priority page is read
with the units it needs, unless those units were already charged or sent (C-07 (b)). A
session that sat idle and fails within 0.25 s of a load was stale: the read tries the next
one, keeping its place among the waiting reads (the pool serves them in the order they
first asked). A session that was not idle, or that dies later in the load, failed because
of the page: it is rendered at once, in its turn. Once kernel serves a page, its
unit is charged and its claim ends. When the last session ends during the 1.1 s
pause after a 429, the reads waiting for one are woken when the pause ends. A read
is charged once a page was served (even if reading its text then fails). A page kernel
answers with 404 or 410 is no page: no text, no version, no charge. Every exit of a read,
cancellation included, gives its session back or retires it, and a build that runs out of
time or budget never retires a healthy session.
The Nimble render costs 3 units a URL, asked for as markdown (Nimble serves markdown or HTML, no plain text). The
text a browser shows is the markdown without link targets, images, emphasis and heading
marks and escapes (`pages.visible_text`, bounded patterns, linear on any input). A sentence
can make a candidate only if it is a whole Appendix A.1 sentence of both the served text
and the shown text (ruling R2-2), so an excerpt is always copied from the served text;
sentences that carry live markdown are dropped. Pages are read off the event loop. Search snippets serve
discovery and the reading order only. Reads go, while the budget lasts: pages the research
cites, pages the last ready build's candidates came from (on a refresh, when this build
finds them; ruling B-06), pages whose snippet already shows field evidence, pages on the
company's own host, the other pages that name the company, pages earlier builds read that
never gave a candidate (G-10: always due, never blind reads, but after the likelier
pages), then at most three that do not name the company (ruling B-07).

The budget is held for what must come first: the research's 25 units are reserved at the
start and kept through its retries; until it answers, 18 units (six renders) stay free for
the pages it cites; the six searches aimed at each field reserve their units before the
first reads.

How support, cost and time are decided:

- **Support** is Appendix A exactly (`support.py`): candidates are whole sentences of a
  page's browser-text prose, header stripped (A-01, A-05, A-06); the header's `Kind` and
  `Published` lines give the page's kind and publication time (rulings B-11, B-12). Each
  page gives one candidate per value (B-02); `selection.py` picks the field's value by
  authority, recency, URL, provider and value, and sets known / contested / unknown.
- **Cost** (`gateway.py`): every call's units are reserved against the 80-unit budget
  before it starts, in-flight calls included, and recorded once known. SDK retries are off,
  so every attempt is priced: a 429/5xx refusal costs 0 and is retried after 1.1 s (up to
  4 attempts, the units staying reserved meanwhile; a 429 never takes a method down,
  ruling B-09; in the fast regime a repeat starts only if its wait and a typical answer
  still end before the 8.8 s cut-off, so a build whose every call fails ends well inside
  10 s); a timeout or lost connection
  costs its table price; an extract with no page is charged but is not a success (A-08). A
  research run is started once, charged 25 when accepted and never restarted.
- **Throughput**: one Nimble SDK client is shared by every build, on its aiohttp transport
  (`nimble-python[aiohttp]`; httpx's own pool rescans every idle connection per request,
  which cost more CPU than the builds at hundreds of requests). At most 256 provider
  requests are in flight across all builds, below that client's connection pool, so
  requests never wait in the pool and 200 concurrent builds cannot wedge the service.
- **Time**: against fast endpoints (every answer within 1 s, not the live endpoint) no call
  starts after 8.8 s, not counting waits to repeat a call after a 429 (rulings R-04, B-09;
  spec §8's 10 s bound); otherwise ruling A-09 holds
  (requests of at least 30 s, research waited up to 240 s, no cut before 120 s, the engine
  ends at 270 s and every build by 290 s). A research run still queued after a second
  puts the build under A-09 (ruling N1).
- **Reset/import** cancel running builds; all engine work is asyncio tasks, so no provider
  call follows (A-22).

## Known gaps

- **Live research citations (N3).** WebRouter gives a Nimble research claim an excerpt only
  when the run's output carries `trust` data, and nimble-python 1.6's `agents.run` has no
  parameter to request it. The service reads the pages a run cites either way; a live run
  whose citations carry no URL adds no evidence. The mock always returns trust data.
- **Budget when pages are rendered.** A Nimble render costs 3 units a page, so a company with
  more evidence pages than about 15 cannot all be read within 80 units through render alone;
  the build reads in the order above and completes with what it has (ruling B-19). With
  kernel this binds only when kernel is unavailable or overflowing: under a burst of builds,
  a build whose reads overflow to render can stop on budget where it would not alone.
- **Import from stage 1 (S2-116).** A stage-1 export carries each field's value and its
  cited excerpts only, so an imported field gets one candidate per cited URL (unknown kind,
  no publication time); values the stage-1 build saw but did not cite are not recovered.
- **Stopping rules.** The name searches and the three blind reads end discovery before
  every possible company-naming query has been tried; on an unseen corpus a page that only
  a further query would find can be missed.
