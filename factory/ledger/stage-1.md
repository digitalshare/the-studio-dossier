# Stage 1 requirement ledger — Dossier

Source: stage-1.md (full text) and the mock web README. Owner: script-supervisor.
Coverage is against `test/stage_1/*.py` and its helpers only: **C** covered, **P** partly, **U** uncovered.
Each entry is `id [mark] requirement ‖ proof (request or setup → passing result)`. The section of each entry is its heading.

## Probe notation

- `RESET` = `POST /_test/reset {"now":"2026-03-01T09:00:00+00:00","users":[ada,bob]}`; `T`/`T2` = tokens of the two users; `K`,`K2` = fresh Idempotency-Keys; `d` = a `.test` domain in the served corpus.
- `BUILD d` = `POST /dossiers {"domain":d}` with `T`,`K`, then poll `GET /dossiers/d` until state is not `building`.
- `MRESET` / `FAULT(provider, methods, mode[, seconds])` / `LOG` / `EPOCH n` = mock admin `/_mock/reset`, `/_mock/faults`, `/_mock/log`, `/_mock/epoch`.
- `CP{prose}` = corpus probe: a scratch corpus (never the shipped one) with company `acme-robotics.test` whose only searchable page has exactly that prose and no research entry; `BUILD`; check the named field. `CP{...} → unknown` means the field is `unknown` with `citations: []`. Several pages or research entries are stated where needed.
- `UNIT` = a direct test of the support function is an acceptable substitute for `CP`.

## §1 Scope and invariants

- S1-001 [P] Every non-null field value has at least one citation whose excerpt some provider endpoint actually served to this service for that URL, and every citation supports that value; no citation is invented, reworded or attached to a value it does not support. ‖ BUILD every corpus domain, twice with refresh: each citation appears (whitespace collapsed) in LOG `served` text for the same url and provider, and passes A.2 for the field's value. Shipped check only looks the excerpt up in the corpus, on one company.
- S1-002 [U] No build spends more than 80 units, including under errors, retries, delays and timeouts. ‖ For each corpus domain: MRESET, BUILD, sum LOG cost ≤ 80; repeat with weather on, with each method faulted, with FAULT delay 10.
- S1-003 [P] Both invariants hold for concurrent requests and retries. ‖ 20 concurrent POST /dossiers and refresh for one domain → one build's calls in LOG, ≤ 80 units, citations still valid.
- S1-004 [U] No contact data, people search, or fields beyond the six: `fields` has exactly the six keys. ‖ GET /dossiers/d → set(fields) equals the six names (shipped check tolerates later-stage extras).

## §2 Delivery and deployment

- S1-005 [P] The stage folder holds an HTTP service, a Dockerfile, a RUN.md with one command that builds and starts it with no manual setup, and complete source with no .git directory. ‖ Run the RUN.md command from a clean copy → /health 200.
- S1-006 [P] The image runs alone with `-e PORT=<port>` and a port mapping; dependencies, initialisation and seed data are in the one container; no compose needed. ‖ `docker run -e PORT=9137 -p ...` with no volumes → /health 200 and signup works.
- S1-007 [U] A dependency manifest in the stage folder lists `webrouter>=0.12.0`, and the Docker build installs `webrouter[search,extract,research]>=0.12.0` from PyPI. ‖ Inspect manifest and Dockerfile; `pip show webrouter` in the image ≥ 0.12.0.
- S1-008 [U] Every provider request goes through `web_router` (in process or a Python helper in the same container); no direct provider HTTP or provider SDK call by the service's own code. ‖ Source search: no hand-built provider requests; only web_router calls the endpoints.
- S1-009 [U] Research works with Nimble alone: with no TAVILY_API_KEY and TAVILY_BASE_URL, builds are `ready` with the same field statuses. ‖ Start without Tavily variables; BUILD d → ready, fields as with them.
- S1-010 [U] Tavily failing never prevents research while Nimble answers. ‖ FAULT(tavily, search+extract, error) → BUILD d ready with expected statuses.
- S1-011 [U] Provider settings come from NIMBLE_API_KEY / NIMBLE_BASE_URL / TAVILY_API_KEY / TAVILY_BASE_URL; a used Tavily gets its base URL via `provider_config={"tavily":{"api_base_url":...}}`. ‖ Point both base URLs at the mock → all calls appear in LOG; none leave the network.
- S1-012 [U] With NIMBLE_BASE_URL unset the service passes no empty value to the SDK (the live default endpoint is used). ‖ Start with NIMBLE_BASE_URL unset; inspect the environment/config handed to web_router: absent, not "".
- S1-013 [P] At run time the only outbound traffic is to the listed provider endpoints; all runtime assets are in the image. ‖ Isolated run (no outbound network) with mock → builds ready; no import-time or first-call download.
- S1-014 [U] Within 2 vCPU and 3 GiB, with up to 50 requests in flight, every request answers within 5 s (reset: 10 s). ‖ `--cpus 2 --memory 3g`; 50 concurrent mixed signup/login/POST/GET while builds run → all < 5 s, no 5xx.
- S1-015 [U] Reset answers within 10 s, including password hashing for many seeded users. ‖ RESET with 50 users → 204 < 10 s.
- S1-016 [P] Start to first healthy response is at most 60 s. ‖ Time `docker run` to /health 200 under the limits.

## §3 Runtime contract

- S1-017 [P] Listens on 0.0.0.0:$PORT, default 8080. ‖ Run without PORT, map 8080 → /health 200.
- S1-018 [C] GET /health → 200 `{"status":"ok"}` without auth once service and store can serve; non-200 only before that. ‖ GET /health.
- S1-019 [C] /health makes no provider call. ‖ MRESET; GET /health; LOG empty.
- S1-020 [U] Starting the service makes no provider call. ‖ MRESET, restart service, GET /health → LOG empty.
- S1-021 [C] POST /_test/reset needs no auth, is enabled in the delivered image, and returns 204 with no body. ‖ RESET → 204.
- S1-022 [P] After reset's 204 only the fixture exists: no other users, no dossiers, no stored idempotent responses; old tokens are no longer valid. ‖ Signup, BUILD, RESET → old token 401, signed-up login 401, GET d 404, old key is a first use.
- S1-023 [C] Repeated resets are supported. ‖ RESET ×3 → 204 each, login works.
- S1-024 [U] A build running at reset time changes nothing afterwards: no dossier, fields, spend or key reappears, including for the same domain requested again. ‖ FAULT delay 3 s; POST d; RESET at once; wait 15 s → GET d 404. Repeat, re-POST d after reset: spent_units and researched_at reflect only the new build.
- S1-025 [C] Reset sets the clock to the fixture's `now`, also when that is earlier than the current clock. ‖ clock forward; RESET; BUILD → researched_at = now.
- S1-026 [U] Before the first reset the clock follows system time. ‖ Fresh container: signup, BUILD → researched_at within seconds of wall time.
- S1-027 [U] The clock stands still between control calls. ‖ RESET; wait 3 s; BUILD → researched_at equals fixture now exactly.
- S1-028 [C] POST /_test/clock needs no auth, returns 204, and later timestamps read the new time. ‖ clock then BUILD → researched_at equals it.
- S1-029 [P] A clock `now` earlier than the current clock is 422 validation_failed and changes nothing (compare instants across offsets). ‖ `now` 08:59:59Z → 422; same instant written with +01:00 → 204.
- S1-030 [U] A clock `now` equal to the current time is accepted. ‖ → 204.
- S1-031 [C] A clock `now` without an explicit offset is 422 validation_failed. ‖ "2026-03-02T09:00:00" → 422.
- S1-032 [U] Clock `now` missing or not RFC 3339 ("tomorrow", "2026-13-01T00:00:00Z", date only) is 422; non-string is 400; clock unchanged. ‖ send each, then BUILD → old time.
- S1-033 [U] Requests and responses are `application/json; charset=utf-8`, errors included. ‖ Check Content-Type on 200, 201, 202, 401, 404, 422.
- S1-034 [P] Every timestamp returned is RFC 3339 with an explicit offset and comes from the service clock. ‖ regex on researched_at after clock moves.
- S1-035 [P] Unknown request body fields are ignored on every endpoint (including reset, clock, login, import envelope). ‖ add `"zz":1` to each → same result.
- S1-036 [P] Unknown query parameters are ignored on every endpoint. ‖ GET /health?x=1, GET /dossiers/d?x=1, POST with ?x=1 → normal.
- S1-037 [P] IDs (dossier_id, user_id) are strings of at most 64 characters. ‖ check lengths.

## §4 Model: users and domains

- S1-038 [C] Every authenticated user sees the same dossiers. ‖ A builds, B reads and lists the same body.
- S1-039 [C] Domains in bodies and paths are normalised: trim surrounding whitespace, lowercase, remove one trailing ".", remove one leading "www."; every spelling names one dossier. ‖ POST and GET with `  WWW.ACME-ROBOTICS.TEST.  ` forms.
- S1-040 [U] Only one "." and one "www." are removed: "d.." is 422; "www.www.d" normalises to "www.d" (a different dossier from d), applied once only. ‖ POST www.www.d → 202 domain "www.d"; GET /dossiers/www.www.d → 200.
- S1-041 [C] After normalisation: ≥ 2 labels, each 1–63 of a-z 0-9 "-", not starting or ending with "-", total ≤ 253; anything else (scheme, path, one label, underscore, space, empty) is 422. ‖ shipped INVALID list.
- S1-042 [U] Also 422: label ending in "-", port ("d:80"), userinfo, query string, non-ASCII label, trailing "/". ‖ POST each → 422.
- S1-043 [C] Maximum lengths are accepted: 63-character label, 253-character domain, digits and inner hyphens. ‖ POST → 202.
- S1-044 [C] Responses always carry the normalised domain (POST, GET, list). ‖ as S1-039.
- S1-045 [U] The refresh path is normalised too: invalid → 422, any spelling refreshes the same dossier. ‖ POST /dossiers/WWW.D./refresh → 202 domain d; /dossiers/localhost/refresh → 422.

## §4 Model: fields

- S1-046 [C] A dossier always has the six fields legal_name, hq_city, ceo, founded_year, headcount_range, funding_total, even before and after a failed build. ‖ GET while building → six unknown.
- S1-047 [C] Each field is `{value, status, citations}`; status is `known` iff value is non-null, else `unknown`; known has ≥ 1 citation; unknown has value null and citations []. ‖ inspect.
- S1-048 [C] legal_name, hq_city, ceo are strings with no surrounding whitespace; founded_year and funding_total are JSON integers; headcount_range is one of the eight ranges. ‖ type checks.
- S1-049 [P] A citation is `{url, excerpt, provider}`: url is the page the excerpt was served for, provider is the one (`nimble`/`tavily`) that served that excerpt. ‖ match each triple to a LOG served item of that provider.
- S1-050 [P] An excerpt is copied character for character from served text; only whitespace runs may become one space (no case, punctuation, quote, entity or markdown changes, no ellipsis). ‖ collapse both and substring-test against LOG served.
- S1-051 [P] An excerpt is 1–500 characters; a supporting sentence longer than 500 is never cited truncated. ‖ CP{600-char founded sentence} → unknown; two pages, long and short → cites the short.
- S1-052 [U] Excerpts come from prose, never header lines; `Facts:` alone yields no value. ‖ CP{header `Facts: {"ceo":"Dana Ruiz"}`, prose silent} → ceo unknown.
- S1-053 [U] Header = leading `Name: value` lines (capitalised words joined by "-") up to the first empty line; a text whose first line is not one is all prose. ‖ UNIT; CP{page with `First-Published-By:` header containing a supporting-looking sentence} → not cited; CP{no header, first line a supporting sentence, then blank line} → cited.
- S1-054 [U] Header lines other than Facts may be ignored and never change what counts as support. ‖ same prose with extra headers → same result.
- S1-055 [U] An excerpt may express a value differently from the API form ($12M, "12 million dollars", "about 120 people" → 51-200). ‖ CP for each → the normalised value, excerpt verbatim.

## §4 Model: evidence and gathering

- S1-056 [U] Evidence includes every page any company-naming search (any provider) returns, with its full text: support only beyond a snippet or truncated body still makes the field known. ‖ CP{2,000+ chars of filler, then the supporting sentence} → known.
- S1-057 [U] Evidence reaches beyond the 10 results of the domain search: a supporting searchable page ranked 11th or lower makes the field known. ‖ CP{25 pages, one supporting page that does not mention the domain and ranks > 10 for the domain query but high for "name + field phrase"} → known; also per sample corpus: each field the key's supports show on searchable pages is known.
- S1-058 [U] Evidence includes every claim of a nimble research run asking all six fields, including claims citing non-searchable pages. ‖ CP{supporting text only on a searchable:false page named by a research entry} → known, cited with the research excerpt, provider nimble.
- S1-059 [U] A research claim is asserted only when its own citation supports the claimed value (A.2, after normalising the claim). ‖ CP{research value "Sam Ortiz" with excerpt naming Dana Ruiz; no other support} → Sam Ortiz never asserted.
- S1-060 [U] A field with no supporting evidence is unknown even if research claims it. ‖ CP{research claim with a negating or company-less excerpt} → unknown.
- S1-061 [U] A string claim for an integer or range field ("$12M", "2014", "about 120") is compared by normalised value; the asserted value has the API type. ‖ research entry with string value and supporting excerpt → integer/range asserted.
- S1-062 [P] When a build completes ready, each field is known exactly when the evidence supports a value (no false unknowns, no unsupported knowns). ‖ every sample domain: known set equals the fields supported by key `supports` on searchable pages plus supported nimble research claims; repeat with weather on.
- S1-063 [U] With several supported values the field holds exactly one and cites only excerpts that support that one. ‖ CP{two pages, founded 2014 and 2015} → one value, all citations match it.
- S1-064 [P] Of searches answered without error, each build makes exactly one whose query is exactly the normalised domain (any provider). ‖ MRESET; BUILD "WWW.D." → LOG: exactly one status-200 search with query == d; also after a refresh, one more.
- S1-065 [U] All other successful searches of the build use other queries. ‖ same LOG: no second status-200 search with query == d, either provider.
- S1-066 [U] An errored search does not count: after a failed domain search the build still gets exactly one successful one (retry or other provider). ‖ FAULT(nimble, search, throttle) and weather on → exactly one 200 domain search; FAULT(nimble, search, error) with Tavily configured → one via tavily.

## §4 Model: fixture

- S1-067 [C] Fixture = `{now (required), users[{id,email,password,display_name}]}`; missing `now` is 422. ‖ RESET without now → 422.
- S1-068 [C] Seeded users can log in with the given password immediately. ‖ login → 200.
- S1-069 [U] A seeded user's user_id is the fixture `id`. ‖ login → user_id "u_ada".
- S1-070 [C] A fixture with two users sharing an email is 422 validation_failed and changes nothing (including dossiers, keys, clock). ‖ shipped checks users; also confirm dossier and clock survive.
- S1-071 [U] Any other invalid fixture (bad `now`, wrong types) is 422/400 and changes nothing, never 5xx. ‖ users:"x" → 400; now:"abc" → 422; old login still works.

## §5 Errors

- S1-072 [P] Every 4xx/5xx has body `{"error":{"code","message"}}`, including unknown routes, wrong methods and framework-level rejections. ‖ GET /nope, DELETE /health, oversized or non-UTF-8 body → envelope.
- S1-073 [C] Unparseable body → 400 malformed_request. ‖ "{not json".
- S1-074 [U] A JSON body that is not an object ([], 5, "x", null) → 400 malformed_request on every body endpoint. ‖ send to signup, login, POST /dossiers, clock, reset.
- S1-075 [C] A field of the wrong JSON type → 400 malformed_request. ‖ domain 5.
- S1-076 [C] A missing required field or query parameter, or a broken stated rule with no more specific code → 422 validation_failed. ‖ {}.
- S1-077 [C] Correct type but invalid format or range → 422 validation_failed. ‖ bad domain.
- S1-078 [C] Integer query parameters are plain decimal digits only: "1e1", "4.0", "+4", "ten", "-1" → 422. ‖ shipped.
- S1-079 [U] Also 422: limit="", " 5", "0x10", non-ASCII digits; huge digit strings never 5xx (limit → 422, offset → 200 empty). ‖ offset=99999999999999999999999.
- S1-080 [U] Idempotency-Key longer than 255 → 422 validation_failed; exactly 255 and 1 are accepted. ‖ both paths.
- S1-081 [C] limit is 1–200, offset ≥ 0, else 422. ‖ shipped.
- S1-082 [U] No request ever yields 5xx, including under concurrent load, hostile input (deep nesting, huge numbers, NUL, lone surrogates) and provider 500/429/slow/garbled answers. ‖ fuzz plus S1-014 load with faults.

## §6 Authentication

- S1-083 [C] POST /auth/signup → 201 `{user_id, display_name, token}`; the token works at once. ‖ shipped.
- S1-084 [C] POST /auth/login → 200 with the same shape and user. ‖ shipped.
- S1-085 [C] Registered email (signed up or seeded) → 409 email_taken. ‖ shipped.
- S1-086 [U] Concurrent signups with one email: exactly one 201, the rest 409. ‖ 20 parallel.
- S1-087 [C] Password shorter than 8 → 422; 8 accepted. ‖ shipped.
- S1-088 [P] Email not `local@domain` → 422. ‖ also "a@b@c", "a b@c.test" → 422; "dee@localhost" → 201.
- S1-089 [C] display_name empty or > 100 characters → 422; 100 accepted (characters, not bytes). ‖ shipped; also 100 × "é" → 201.
- S1-090 [C] Missing signup/login field → 422; wrong type → 400; unparseable → 400. ‖ shipped.
- S1-091 [C] Wrong password or unknown email on login → 401 unauthenticated. ‖ shipped.
- S1-092 [P] Every endpoint but /health, /_test/*, signup and login requires a valid bearer token, else 401 unauthenticated (missing, malformed, unknown). ‖ shipped on four routes; also GET /dossiers/{d} for a missing or invalid d without token → 401.
- S1-093 [U] 401 wins over a missing Idempotency-Key, and over an invalid body or domain. ‖ POST /dossiers with no token and no key → 401; with "{bad" → 401.
- S1-094 [C] Tokens do not expire; several tokens and sessions stay valid together. ‖ shipped; also after clock moves a year.
- S1-095 [U] Passwords are stored only as bcrypt/scrypt/Argon2 or equivalent salted hashes, never plaintext (store, export, logs). ‖ export contains no fixture password string; code review.
- S1-096 [U] The whole password is significant: a different long password sharing the first 72 bytes is rejected. ‖ signup 100-char password; login with last char changed → 401.

## §7 Idempotency (POST /dossiers and POST /dossiers/{domain}/refresh, independently)

- S1-097 [U] Absent or empty Idempotency-Key → 400 missing_idempotency_key, on both paths, with no effect and no provider call. ‖ omit and "" on both.
- S1-098 [U] Keys are scoped per user: two users using one key string do not interact. ‖ T: POST a with K → 202; T2: POST b with K → 202.
- S1-099 [P] Replay (same user, method, path, body) → 200 with a body equal as JSON to the original. ‖ shipped: immediate POST /dossiers only; repeat for refresh.
- S1-100 [U] Replay returns the original body even after the dossier changed. ‖ POST (202 building), wait ready, replay → 200 state "building".
- S1-101 [U] A replay of an original 200 (existing dossier) also returns 200 with that original body, even after a later refresh changed the state. ‖ as stated.
- S1-102 [U] A replay starts no build and makes no provider call. ‖ after ready: MRESET, replay both paths → LOG empty, state unchanged.
- S1-103 [U] Same key on a different path is a new request that succeeds normally. ‖ K on refresh of a then of b → both 202; K on POST /dossiers then on refresh → 202.
- S1-104 [U] Paths differing only in spelling are different requests: same K on /dossiers/D/refresh and /dossiers/d/refresh both run normally (202). ‖ as stated.
- S1-105 [U] Same key, different body → 409 idempotency_key_reuse, including a body differing only in domain spelling. ‖ POST {"domain":d} then {"domain":D-uppercase} same K → 409.
- S1-106 [U] "Same body" is JSON equality of known fields: key order, whitespace and unknown fields are ignored. ‖ replay with reordered keys + "x":1 → 200 original.
- S1-107 [U] Refresh ignores any body entirely, including unparseable JSON, in both the first request and the replay decision. ‖ first with no body, replay with "{bad" → 200; first with "{bad" → 202.
- S1-108 [U] A key whose original request failed 4xx (400, 404, 422) is a first use next time. ‖ POST {"domain":"localhost"} K → 422; POST valid K → 202. Refresh unknown → 404, create, same K → 202.
- S1-109 [U] Concurrent identical requests with an unused key: exactly one gets the normal response, all others 200 with the same body; one effect. ‖ 30 parallel on each path with delayed provider → one 202, 29×200, one build in LOG.
- S1-110 [U] With an authenticated caller and a parsed JSON object, a claimed key is resolved before field validation: invalid, missing or wrong-typed domain with a claimed key → 409. ‖ after success with K: {}, {"domain":5}, {"domain":"localhost"} → 409.
- S1-111 [U] An unparseable or non-object body on POST /dossiers is 400 even with a claimed key, and does not disturb the stored response. ‖ then replay → 200.

## §8 Builds

- S1-112 [C] The first build starts with POST /dossiers and later ones with refresh; builds run in the background (the POST returns without waiting). ‖ FAULT delay 5; POST returns < 1 s with 202.
- S1-113 [C] A build's time is the clock when the starting request was received. ‖ shipped clock check.
- S1-114 [U] Moving the clock during a build does not change that build's time. ‖ delay 3; POST; clock forward → researched_at = old time.
- S1-115 [U] A dossier has at most one running build. ‖ delay; POST + 20 refreshes → one build's worth of calls (one 200 domain search).
- S1-116 [P] A build ends `ready` if it completed; it ends `failed` when none of its provider calls succeeded. A build with at least one successful call ends ready. ‖ fault all → failed (shipped); only nimble research answering → ready.
- S1-117 [U] A failed build leaves fields (and researched_at) as they were. ‖ BUILD ready; fault all; refresh → failed, fields and researched_at identical.
- S1-118 [U] A ready build replaces all fields with its own result; nothing is merged from earlier builds. ‖ EPOCH or corpus change removing a support; refresh → that field unknown, citations only from this build's served text.
- S1-119 [U] A refresh that completes picks up new evidence. ‖ BUILD in epoch 0; EPOCH 1; refresh → every citation is text served in the second build; statuses match epoch-1 evidence.
- S1-120 [U] When every provider call answers within 1 s, a build ends within 10 s of the starting request, in the worst case (many unknown fields, research needed, errors and retries). ‖ FAULT delay 1 on every provider and method; BUILD each domain, time ≤ 10 s; also an all-unknown company and weather on.
- S1-121 [U] The 10 s bound also holds when many builds run at once. ‖ POST all sample domains together with delay 1 → each ≤ 10 s.
- S1-122 [U] Against live endpoints (NIMBLE_BASE_URL unset or host sdk.nimbleway.com) no call is abandoned before 30 s of waiting. ‖ code review of every timeout (web_router, SDK, HTTP, helper); delay 10 mock → calls succeed and are not retried.
- S1-123 [U] Against live endpoints gathering is not cut off for elapsed time during the first 120 s. ‖ code review: no sub-120 s build deadline on that path.
- S1-124 [U] Every build ends ready or failed within 300 s, even if a call never returns. ‖ stub that never answers → state leaves building ≤ 300 s.
- S1-125 [U] Only POST /dossiers and refresh cause provider calls: GET, list, auth, health, reset, clock, export, import make none. ‖ MRESET after builds; call each → LOG empty.

## §8 POST /dossiers

- S1-126 [C] New domain → create, start the first build, 202 `{dossier_id, domain, state:"building"}`. ‖ shipped.
- S1-127 [P] Existing dossier → no build, no provider call, 200 with its dossier_id, domain and current state (ready, failed or building). ‖ MRESET; repost ready and failed dossiers → 200, LOG empty.
- S1-128 [U] Concurrent requests for one domain, any keys, users and spellings, create one dossier and start one build: one 202, the rest 200 with the same id. ‖ 30 parallel.
- S1-129 [C] domain missing → 422; invalid after normalisation → 422. ‖ shipped.
- S1-130 [U] A rejected POST creates no dossier and makes no provider call. ‖ MRESET; invalid POSTs → list empty, LOG empty.

## §8 GET /dossiers/{domain}

- S1-131 [C] Returns `{dossier_id, domain, state, researched_at, spent_units, fields}`. ‖ shipped.
- S1-132 [P] state is `building` while a build runs, otherwise the latest build's outcome. ‖ delay; GET right after POST and after refresh → building.
- S1-133 [U] Before the first ready build every field is unknown and researched_at null. ‖ GET while building; after failed.
- S1-134 [U] While a later build runs, fields and researched_at are those of the last ready build. ‖ delay 3; refresh; GET → old fields.
- S1-135 [C] researched_at is the time of the last build that completed ready, or null. ‖ shipped; also after a later failed refresh it stays.
- S1-136 [U] spent_units is the total cost of every provider call made for this dossier by every build since creation, failed builds included. ‖ MRESET; BUILD, refresh, refresh with faults → spent_units == sum LOG cost for that dossier at each end.
- S1-137 [U] A read is consistent at every moment: state, fields, researched_at never mix two builds, and spent_units never decreases. ‖ poll rapidly through a refresh.
- S1-138 [C] No dossier for the normalised domain → 404 not_found; invalid path domain → 422. ‖ shipped.

## §8 Refresh

- S1-139 [C] Starts a new build and returns 202 `{dossier_id, domain, state:"building"}`. ‖ shipped.
- S1-140 [U] Refresh while a build runs (first or later) starts no second build and returns 202 with the same body; it is a success for that key. ‖ delay; refresh → 202; replay → 200; one build in LOG.
- S1-141 [U] A refresh of an idle dossier (ready or failed) always makes provider calls even if nothing changed; their cost adds to spent_units. ‖ MRESET; refresh twice → LOG has calls each time incl. one domain search; spend grows by their sum.
- S1-142 [U] No dossier → 404 not_found, no dossier created, no provider call. ‖ shipped has no refresh 404 check with a valid token.

## §8 GET /dossiers

- S1-143 [C] Returns `{dossiers:[{dossier_id, domain, state, legal_name, researched_at, spent_units}], has_more}`. ‖ shipped.
- S1-144 [C] legal_name is the dossier's legal_name value or null. ‖ shipped.
- S1-145 [U] While refreshing, list legal_name is that of the last ready build and q still matches it. ‖ delay; refresh; GET ?q=<name part> → listed.
- S1-146 [C] Optional q lists only dossiers whose domain or legal_name contains it, case-insensitively; empty q lists all. ‖ shipped.
- S1-147 [U] q is a literal substring (no normalisation, trimming or wildcards: "%", "_", "." are literal) with Unicode-aware case folding. ‖ ?q=% → none; CP legal name with "Ü", q="ü" → found.
- S1-148 [C] Ordered by domain ascending. ‖ shipped; also domains differing by "-" and "." order by code point.
- S1-149 [C] limit defaults to 50 (range 1–200), offset to 0. ‖ shipped covers range; check default with 51 dossiers → 50 and has_more true.
- S1-150 [P] has_more is true iff items exist beyond the last returned, applied after q filtering. ‖ exact-multiple page → false; offset past end → [] false.

## §9 Providers and cost

- S1-151 [U] Charged cost per call: nimble search lite 1, fast 5, deep 15; tavily lite 8, fast 16, deep 16. ‖ per call in LOG, spent_units equals the sum.
- S1-152 [U] Extract costs per URL requested (nimble 1, tavily 2), including URLs that return no page, whatever status reports it. ‖ extract a URL that 404s → counted.
- S1-153 [U] A nimble research run costs 25 when started; polling and collecting cost 0. ‖ delayed run → +25 once.
- S1-154 [U] A call refused with an error status costs 0 (500, 429), including each refused attempt. ‖ fault all → spent 0 (shipped checks only this total case); weather on → spent == LOG sum.
- S1-155 [U] A call with no answer (timeout, connection failure) costs its table units, received or not, and counts toward 80 and spent_units. ‖ point NIMBLE_BASE_URL at a stub that drops the connection → failed, spent_units > 0 and equals attempts × price, ≤ 80.
- S1-156 [U] Hidden retries by web_router or the SDK are counted or disabled: every attempt that can cost is in spent_units and in the 80 budget. ‖ drop-connection stub: attempts seen by stub × price == spent_units.
- S1-157 [U] The build stops before a call that would push spending above 80, counting calls in flight, and completes (ready if any succeeded) with what it has. ‖ company needing many reads (25+ pages, fields unsupported) → ≤ 80, state ready.
- S1-158 [U] No search is assumed to return more than 10 results. ‖ LOG/CP as S1-057.
- S1-159 [U] Nimble extract never sets render. ‖ LOG: every nimble extract cost == number of urls; source review.
- S1-160 [U] A research request names the company by its normalised domain in its query. ‖ LOG research query contains d.
- S1-161 [U] A research request names the fields it asks for as output-schema property names; research relied on for evidence asks all six. ‖ LOG research `fields` == the six sorted names.

## §10 Export and import

- S1-162 [C] GET /_test/export needs no auth: 200 `{track:"dossier", format_version:1, state:{...}}`. ‖ shipped.
- S1-163 [U] POST /_test/import takes that object unchanged (also after parse and re-serialise) and returns 204; needs no auth. ‖ export → import into a second container → 204.
- S1-164 [U] Import atomically replaces all state: previous destination users, tokens, dossiers and keys are gone; repeating it duplicates nothing. ‖ populate B, import A twice → B-only token 401, list equals A.
- S1-165 [U] Import depends on nothing of the source process, files, volume, port or address. ‖ stop A, import into fresh B on another port.
- S1-166 [U] Invalid JSON → 400; missing fields, wrong track or version, or invalid state → 422, destination unchanged (type errors never 5xx). ‖ send each, including state:{} and a corrupted state.
- S1-167 [U] Import and export each answer within 10 s with a large state; no small body limit. ‖ 200 dossiers.
- S1-168 [U] Export is an atomic read-only snapshot: later source writes do not change it and export changes nothing. ‖ export during writes → internally consistent; import succeeds.
- S1-169 [U] Accounts survive with hashed-password login (same user_id, wrong password still 401). ‖ login on destination.
- S1-170 [U] Existing bearer tokens stay valid. ‖ old T on destination → 200.
- S1-171 [U] Dossiers keep ids, states, fields, citations, researched_at, spent_units exactly. ‖ GET bodies equal.
- S1-172 [U] Completed idempotent requests survive: same replay → 200 original, different body → 409; failed-request keys stay reusable. ‖ as stated.
- S1-173 [U] New ids issued after import never collide with imported ones. ‖ import into fresh B, create user and dossier → ids unique.
- S1-174 [U] Import makes no provider call and researches nothing again. ‖ MRESET; import → LOG empty, later too.
- S1-175 [U] Reset after import clears all imported state. ‖ RESET → imported token 401.
- S1-176 [U] Export and import do not change the clock. ‖ set source and destination clocks differently; after import a new build uses the destination time.
- S1-177 [U] An export during a build holds the dossier as before that build (fields, researched_at, spent_units); after import it is in its last ended state, or failed with all unknown, researched_at null if none had ended. ‖ delay 3; export during first build and during a refresh; import → as stated, never "building".
- S1-178 [U] The key of the request that started such a build is exported; its replay returns the original "building" response and starts nothing. ‖ replay on destination → 200, LOG empty; fresh refresh works.
- S1-179 [U] A build still running in the destination at import time (or in the source after export) cannot corrupt imported state. ‖ delay 3; POST on B; import A at once; wait → B equals A.

## §11 Concurrency

- S1-180 [U] Concurrent requests give results equal to some one-at-a-time order, and all requirements hold at every read. ‖ mixed storm of signup, POST, refresh, GET, list, then check ids unique, one dossier per domain, no state regressions.

## Appendix A.1 Sentences

- S1-181 [U] Prose is split at every line break, then into sentences; a sentence never spans lines. ‖ CP{"Acme Robotics\nwas founded in 2014."} → unknown.
- S1-182 [U] A sentence ends after . ! ? plus any directly following " ” ’ ) when whitespace follows; no whitespace, no end. ‖ UNIT: `He said "go." Next` → 2; "v2.5 is" → 1; CP{"Acme Robotics was founded in 2014! It moved in 2019."} → 2014.
- S1-183 [U] A "." ending a whole-word legal suffix (Inc. Corp. L.P. B.V. N.V. S.A. S.A.S. S.L. S.r.l. S.p.A. s.r.o. a.s. K.K.), exact case, never ends a sentence, even before closers. ‖ UNIT for each; CP{"Acme Robotics is registered as Acme Robotics, Inc. in Delaware."} → "Acme Robotics, Inc.".
- S1-184 [U] The exception needs the whole word and exact case: "areas.", "inc.", "ZInc.", "Ltd." (suffix has no dot) do end sentences. ‖ UNIT.
- S1-185 [U] Because of the exception, text after "Inc." stays in the same sentence, so its values and negations count. ‖ CP{"Acme Robotics was founded in 2014 as Acme Robotics, Inc. It moved in 2019."} → founded_year unknown.
- S1-186 [U] Sentences are trimmed and empty ones dropped; a citation excerpt is a single sentence (splitting its whitespace-collapsed form yields exactly one). ‖ run the splitter over every returned excerpt → 1.

## Appendix A.2 The rule

- S1-187 [U] The excerpt must contain the normalised domain or the company name; otherwise it supports nothing. ‖ CP{"The firm was founded in 2014."} → unknown.
- S1-188 [U] The name is the domain's first label with each "-" read as one space. ‖ CP{"Acme-Robotics was founded in 2014."} → unknown; "Acme Robotics ..." → 2014.
- S1-189 [U] A domain alone names the company. ‖ CP{"acme-robotics.test was founded in 2014."} → 2014.
- S1-190 [U] Name, domain and every phrase match case-insensitively. ‖ CP{"ACME ROBOTICS was FOUNDED in 2014."} → 2014.
- S1-191 [U] They match only as whole words (no letter or digit, of any alphabet, directly before or after); punctuation and hyphen neighbours are allowed. ‖ CP "AcmeRobotics", "Acme Robotics2", "unfounded" → unknown; "co-founded", "Acme Robotics’" → match.
- S1-192 [U] Multi-word phrases match with a single space (judged on the whitespace-collapsed sentence). ‖ CP{"based  in Lisbon" with Acme Robotics} → Lisbon; "based-in" → unknown.
- S1-193 [U] A statement phrase for the field is required. ‖ CP{"Acme Robotics opened a sales office in Porto."} → hq_city unknown.
- S1-194 [U] Any negating phrase voids the sentence for every field. ‖ one CP per phrase of A.3 (18) → unknown.
- S1-195 [U] Negators are whole words: "notable", "cannot", "knot", "formerly-" variants behave per whole-word rule. ‖ CP{"Acme Robotics, a notable maker, was founded in 2014."} → 2014; "cannot" does not negate; "not-for-profit" negates.
- S1-196 [U] At least one value in the field's format, and all such values in the sentence normalise to the same V; two different ones → no support. ‖ CP{"Acme Robotics, founded in 2014, opened a lab in 2019."} → unknown.
- S1-197 [U] Repeated or differently written values that normalise equally do support. ‖ CP{"Acme Robotics raised $12M, or 12 million dollars, in funding."} → 12000000.
- S1-198 [U] Support is decided by Appendix A alone: no extra heuristics reject a passing sentence or accept a failing one. ‖ mechanically odd but passing cases (S1-221, S1-231) behave as written.

## Appendix A.3 Statement phrases

- S1-199 [U] legal_name: legal name, registered name, registered as, registered company, legal entity, name of record. ‖ CP per phrase.
- S1-200 [U] hq_city: headquartered in, headquarters in, head office in, based in, registered office in, registered seat in. ‖ CP per phrase.
- S1-201 [U] ceo: chief executive officer, chief executive, CEO. ‖ CP per phrase; "CEOs" → no match.
- S1-202 [U] founded_year: founded, founding, established, incorporated. ‖ CP per phrase.
- S1-203 [U] headcount_range: employs, employees, staff, people, headcount, workforce. ‖ CP per phrase; "employed" alone → unknown.
- S1-204 [U] funding_total: raised, funding, invested, investment. ‖ CP per phrase; "raises" alone → unknown.

## Appendix A.4 Formats

- S1-205 [U] Capitalised word = uppercase letter + ≥ 1 lowercase letters, any alphabet, no adjacent letter or digit. ‖ CP "Zürich" → hq_city "Zürich"; "McTown", "ZURICH" → not a value.
- S1-206 [U] Uppercase word = ≥ 2 uppercase letters, no adjacent letter or digit (usable inside legal names only). ‖ CP{legal "Acme Robotics AI GmbH"} → that string.
- S1-207 [U] Numbers: digits, optional comma groups of exactly three, optional "." decimals; digits touching letters or otherwise joined by "," or "." are not numbers. ‖ UNIT: "Q3","2nd","12M","1,20","1,2000","3.1.4" → none; "1,200." → 1200.
- S1-208 [U] legal_name starts with the company name or domain (A.2 matching), then capitalised/uppercase words each after one space, optional ",", one space, suffix not followed by a letter or digit. ‖ CP "Acme Robotics Holdings, GmbH" → whole; "Acme Robotics of Texas Inc." → no value.
- S1-209 [U] Where several legal-name texts start at one place, the shortest counts. ‖ CP{"Acme Robotics AB Holding Ltd" registered name} → "Acme Robotics AB".
- S1-210 [U] All 30 suffixes are accepted: Inc. Corp. LLC LLP L.P. Ltd Limited "Pty Ltd" plc PLC GmbH AG KG SE AS A/S ASA AB Oy Oyj B.V. N.V. S.A. S.A.S. S.L. S.r.l. S.p.A. s.r.o. a.s. K.K. ‖ table-driven UNIT/CP, one per suffix.
- S1-211 [U] Suffixes are case- and punctuation-exact, and a shorter one never matches inside a longer (Oy/Oyj, AS/ASA, S.A./S.A.S.). ‖ CP "INC.", "Inc" (no dot), "Gmbh" → no value; "Oyj" → full.
- S1-212 [U] hq_city is the place name directly after an hq phrase and one space. ‖ CP "based in the city of Lisbon" → unknown; "based in: Lisbon" → unknown.
- S1-213 [U] It is the longest run of capitalised words joined by single spaces or "-" from there. ‖ CP "headquartered in New York City, USA" → "New York City"; "Aix-en-Provence" → "Aix"; "Stoke-On-Trent" → whole.
- S1-214 [U] Every hq phrase occurrence yields a value; differing places void the sentence. ‖ CP{"headquartered in Lisbon with a team based in Porto"} → unknown.
- S1-215 [U] ceo is a run of exactly two or three capitalised words joined by single spaces, not part of a longer run. ‖ CP one word or four-word run → unknown.
- S1-216 [U] Company-name and ceo-phrase occurrences are first removed and separate the words around them. ‖ CP "Acme Robotics CEO Sam Ortiz spoke." → "Sam Ortiz"; "Dana Ruiz Chief Executive Officer of Acme Robotics" → "Dana Ruiz".
- S1-217 [U] Any other 2–3 word capitalised run counts as a rival name. ‖ CP{"In May, Acme Robotics named Dana Ruiz chief executive."} → unknown ("In May").
- S1-218 [U] founded_year values are exactly four digits 1800–2099, not part of an amount. ‖ CP 1799, 2100, "2,014" → no value; 1800 and 2099 ok; "founded in 2014 with $2000" → 2014.
- S1-219 [U] A four-digit year inside a date (2014-03-01) counts; every qualifying number must agree. ‖ CP → 2014.
- S1-220 [U] headcount values are integers ≥ 1 with no decimal part, not part of an amount; decimals and 0 are ignored, not rivals. ‖ CP "employs 120 people across 2.5 floors" → 51-200.
- S1-221 [U] Any other qualifying number (year, percentage) in a headcount sentence is also a value. ‖ CP{"In 2024 Acme Robotics had 120 employees."} → unknown (two ranges).
- S1-222 [U] Qualifiers such as "about" or "roughly" do not change the number; a stated range is two numbers. ‖ CP "51-200 employees" → 51-200; "150-250 employees" → unknown.
- S1-223 [U] Amount form 1: $, US$ or USD, optional space, number; optional k/m/mn/bn directly after or one space + thousand/million/billion. ‖ UNIT/CP "$12M", "$12.5 million", "US$12 million", "USD 12 million", "$12m", "$12,000,000", "$5k", "$3mn", "$1.2bn", "$ 900 thousand".
- S1-224 [U] Amount form 2: number, optional space + thousand/million/billion, then space + "dollars" or "US dollars". ‖ "12 million dollars", "12,000,000 US dollars", "500 dollars".
- S1-225 [U] Amounts match case-insensitively with no letter or digit directly before or after. ‖ "usd 12 MILLION" ok; "A$12M", "C$12 million", "$12Mio", "$12millions" → not amounts.
- S1-226 [U] Other currencies are not amounts and never contribute funding values. ‖ CP "raised €12M" → unknown; "raised €10M ($11M)" → 11000000.
- S1-227 [U] Numbers inside amounts never count as years or headcounts. ‖ CP "120 employees after raising $12 million in funding" → headcount 51-200, funding 12000000.

## Appendix A.5 Normalisation

- S1-228 [P] legal_name, hq_city, ceo are the exact text the excerpt writes (case, accents, comma kept). ‖ value is a substring of the whitespace-collapsed excerpt.
- S1-229 [P] founded_year is the integer. ‖ type and value.
- S1-230 [U] headcount maps to the containing range with exact boundaries 10/11, 50/51, 200/201, 500/501, 1000/1001, 5000/5001, 10000/10001. ‖ UNIT all fourteen and 1; "1,200" → 1001-5000.
- S1-231 [U] funding = number × scale (k, thousand 1e3; m, mn, million 1e6; bn, billion 1e9), exact decimal arithmetic. ‖ "$1.005 billion" → 1005000000; "$0.29 million" → 290000; "$12 bn" → 12 (the spaced "bn" is not a scale).
- S1-232 [U] An amount that is not a whole number of dollars is not a value (ignored, not a rival). ‖ CP "$1.2345k" alone → unknown; with "$12M" in the same funding sentence → 12000000.

## ECONOMY

What bounds or shapes cost:

1. Ceiling 80 units per build, reserved before each call, in-flight included (S1-002, S1-157). Timeouts and dropped connections cost; refused calls cost 0 (S1-154..156).
2. Exactly one successful search per build with query == normalised domain; others use other queries (S1-064..066). Retry it only when it errored.
3. Research: 25 units at start, polls free; query names the domain, schema properties are the field names, all six when relied on as evidence (S1-153, S1-160, S1-161).
4. Replays, existing-dossier POSTs, rejected requests, reads, control calls and startup make no provider call (S1-102, S1-125, S1-127, S1-130, S1-174, S1-020). Refresh of an idle dossier must call providers again (S1-141); no cross-build cache may replace the calls.
5. No render on nimble extract (S1-159). A search returns ≤ 10 results (S1-158).
6. The 10 s bound (S1-120) requires independent calls to run in parallel; parallel calls still need budget reservation.

What the evidence definition obliges:

- A field supported by any searchable page that some company-naming query returns (judged on its full text), or by a supported claim of a six-field nimble research run, must end `known`.
- So a field still missing after the domain search needs further, different, company-naming queries until the company's reachable pages have been read in full; one top-10 list is not enough (sample companies have 13–24 pages).
- Research claims may cite non-searchable pages that no search returns. While any field is still unsupported, a build cannot skip the research run: no cheaper call reaches that evidence (S1-058). When all six fields already have valid support, further calls cannot change any status, any supported value is acceptable, and the build should stop without research.
- Cheapest adequate reads (price facts, not requirements): lite nimble search 1 for discovery plus nimble extract 1 per URL for full text; deep nimble search 15 gives up to 10 full pages (1.5 per page); fast 5 gives truncated bodies; tavily is 8–16 per search and 2 per URL. Do not re-read a URL already held in full within a build.
- Research alone is not proof: its claims need A.2 validation, and it does not discharge the search obligation of S1-062/S1-064.
- An unknown field is legitimate only after both the search route and the research route found nothing supporting it, or the budget, provider errors or refusals prevented it.

## AMBIGUITIES AND RULINGS (binding unless the producer overrides)

- A-01 Whole sentence or any substring? Ruling: candidates are whole A.1 sentences of the page prose, cited entire (whitespace may be collapsed), ≤ 500 chars; never cut a sentence to drop a negator or rival value; a longer sentence is not citable. Why: A.1 splits the page's prose, and trimming would defeat A.2(4) and (5) and §1(1).
- A-02 Truncated texts (lite snippet, fast body, research snippet). Ruling: never cite a segment that truncation may have cut at either end; the last unterminated or boundary-length segment of a snippet or truncated body is used only if the full text confirms it is a whole sentence. A research citation is judged as served, but if the full page is held and shows it is only a fragment of a sentence that fails A.2, reject it. Why: "$12" cut from "$120M" would assert an unsupported value.
- A-03 May a page outside evidence be used (extract of a research-cited or linked non-searchable URL)? Ruling: values come only from pages a search returned (any text form, plus their extract) and from research claims supported by their own citation. Why: "a field is unknown when no evidence supports a value". **Overridden for refreshes only by R-02.**
- A-04 Research citation supports a different value than claimed. Ruling: not asserted from that claim, neither value. Why: only the claim is evidence and it is asserted only when supported.
- A-05 Header detection in non-full texts. Ruling: parse headers on full pages and truncated bodies; treat lite snippets and tavily `content` as prose, but never cite a leading line that matches a known header name (Kind, Published, Effective, Registrant, Canonical, First-Published-By, Facts) or contains a Facts JSON object. Why: the Pages rule describes page texts; header text must never be cited.
- A-06 What is a "capitalised word" in header names? Ruling: uppercase letter followed by lowercase letters (A.4), so "CEO: Sam Ortiz" as a first line is prose.
- A-07 Domain search impossible (every attempt errors). Ruling: retry within the time bound (and Tavily if configured); if none succeeds, the build ends per S1-116 with what it has. A search with zero results answered without error counts and must not be repeated. A timed-out domain search did not answer, so it may be retried (its units still counted).
- A-08 "Succeeded" call. Ruling: a call the provider answered without an error (empty results included; an accepted research start whose result is obtained included). An extract answered with only failed/no-page entries, or a research run that never yields a result, is not a success but is still charged.
- A-09 Timing rules for slow non-live endpoints. Ruling: use one policy everywhere: per-call timeout ≥ 30 s, no elapsed-time cut-off before 120 s, hard end < 300 s. Why: satisfies live rules and the 10 s bound, which only concerns calls answering within 1 s.
- A-10 spent_units during a build. Ruling: may rise as calls are charged; never decreases; equals the exact total when the build ends. Export during a build holds the pre-build figure (§10).
- A-11 "Last completed build" after import when the last ended build failed. Ruling: restore the state before the running build: that failed outcome, with fields of the last ready build. "failed, all unknown" applies when no build had ended (or none ended ready and the last failed). Why: "holds the dossier as it was before that build".
- A-12 Idempotency scope. Ruling: record keyed by (user, method, path as sent without query string, key). Same key on another path is always independent, whatever the body.
- A-13 Order of checks on idempotent writes. Ruling: auth 401 → key absent 400 → key > 255 422 → (POST /dossiers only) body parses to an object else 400 → claimed key: replay 200 or 409 → field type 400 → field value/path 422 → resource 404. Only 2xx claims a key.
- A-14 "Same body" with unknown fields only. Ruling: compare the JSON value of known fields as sent (domain un-normalised); an absent domain differs from null.
- A-15 JSON null for a required field. Ruling: wrong JSON type → 400. With both a wrong-type and a missing/invalid field, 400 wins.
- A-16 Email form and identity. Ruling: exactly one "@", non-empty parts, no whitespace; no dot required; uniqueness and login compare the string exactly (the spec defines normalisation only for domains).
- A-17 Lengths. Ruling: characters are Unicode code points (password, display_name, key, excerpt).
- A-18 Unknown route or method. Ruling: 404 not_found with the envelope (authentication not required for non-endpoints); never a framework default body or 5xx.
- A-19 Path domains. Ruling: percent-decode the segment, then normalise; an encoded slash or space that makes it invalid is 422; literal extra segments are unknown routes (404).
- A-20 Repeated query parameter. Ruling: use the first; never 5xx.
- A-21 Clock after a clock call made before any reset. Ruling: it stands still at that value.
- A-22 Builds replaced by reset or import. Ruling: cancel them: they must change no state and should make no further provider calls.
- A-23 Whitespace inside matching and values. Ruling: judge support on the sentence with whitespace runs collapsed to one space; string values are taken from that form. Non-breaking spaces count as whitespace.
- A-24 "Letter" and "digit". Ruling: letters of any alphabet (Unicode) for boundaries and capitalised words; numbers are written in ASCII digits 0-9; any Unicode digit still blocks a word boundary.
- A-25 Appendix A mechanical oddities ("$12 bn" → 12 dollars; hyphenated given names split; apostrophe surnames fail; "sub.d" or "x-d" contains d). Ruling: follow the text literally, with no common-sense repair. Why: "the service decides support by these rules alone". A different, better-formed supported value may be chosen when several exist.
- A-26 Choosing among several supported values. Ruling: any is conforming; pick deterministically.
- A-27 Failed dossier re-POSTed. Ruling: 200 with state failed, no build; only refresh rebuilds.

## PRODUCER RULINGS (issued after the ledger; they override the rulings above where stated)

- R-01 (producer). A whitespace-only display_name is not empty: signup accepts it (201). The spec rejects only "empty or longer than 100" (S1-089). Reason: the spec's literal wording, which the editor also recommended.
- R-02 (producer; overrides A-03 for refreshes only). A refresh build first re-reads what the last ready build found: the mandatory domain lite search, then one extract for each URL the last ready build cited, at 1 unit a URL. A supporting sentence still served at a previously cited URL counts as evidence again, including at a URL first found through research. On a refresh, research runs only when fields stay unsupported after the re-read and the cheap steps. Reason given: the human asked that a refresh re-read what the last build found before searching again. Unchanged: citations come only from text served in this build (S1-118), support follows Appendix A, the 80-unit limit applies (S1-157), extract never sets render (S1-159), and a first build is still bound by A-03. **Its re-read clause is replaced by R-02b below.**
  - Supervisor's note on the spec: §4 limits evidence to pages that some search returns plus the claims of a six-field nimble research run. A previously cited URL that no search can return, and that research no longer claims, is outside that definition. A value taken only from it would break "a field is unknown when no evidence supports a value" (S1-060, S1-062). The sample corpus has no such case (see economy-floor-stage1.md). This is a remaining risk of R-02, not a reading of the spec by this seat.
  - Producer decision on that note: R-02 stays as written. The producer accepts the risk rather than paying 25 units to close it. The editor will measure the epoch-0 build plus epoch-1 refresh against the epoch-1 oracle.
- R-03 (producer; withdraws audit item 7 on 657b331). A non-ASCII character that Unicode lowercasing turns into a valid ASCII one, such as the Kelvin sign U+212A giving "k", may be accepted or rejected. Neither behaviour is required, and audits do not count it. Reason: the spec lowercases first and then validates. Other non-ASCII labels are still 422 (S1-042).
- R-02b (producer; replaces the re-read clause of R-02). "On a refresh, after the mandatory domain search, re-read the URLs the last ready build cited for fields the domain search leaves unsupported; when that search is slow (>0.5 s), all cited URLs may be read alongside it. The re-read comes before any further search." Unchanged from R-02: each re-read is one extract a URL; a supporting sentence still served at a re-read URL counts as evidence again, including at a URL first found through research; research runs on a refresh only when fields stay unsupported after the re-read and the cheap steps. The supervisor's risk note under R-02, and the producer's decision to accept it, still apply to every URL that is re-read.
  - Clarification of R-02b (producer): re-reading ONE cited URL per unsupported field, preferring URLs shared by several fields, conforms to R-02b, even when a dossier carries several citations per field. Reason: each re-read must earn its unit, and one supporting sentence is enough.
- R-04 (producer; S1-120, fast regime). While every provider answer so far in the build arrived within 1 s, start no new call or retry attempt after 8.8 s elapsed since the build's request, and finish with what was gathered. Fields left unreachable are unknown because refusals prevented them. The live or slow regime (any answer over 1 s, or live endpoints) keeps A-09. This replaces an earlier "where feasible" wording that never reached this ledger, so S1-120 counts as required, including under a permanent rate_limit on every method.
  - Supervisor's note on the spec: the cut-off meets S1-120 but can compete with S1-062 ("known exactly when the evidence supports a value"). The stated reason, that refusals prevented the field, holds only where there were refusals. If the call path with quick, error-free answers can itself reach 8.8 s, a supportable field could end unknown without any refusal. So audits and probes must show that with 1 s answers and no errors the cut-off never stops a call that was needed. An error answer returned within 1 s counts as an answer within 1 s.
- R-05 (producer; economy). A returned page is company-signalled when its URL, title or snippet names the company (domain or name). Every signalled page is read while a field is missing. Unsignalled pages returned by company-naming queries are blind reads: done only after all signalled pages are read, while a field is still missing, in rank order, at most 3 per build. The bounded dry stop counts only new signalled pages. Reason: a pageless company spends the whole 80 units in 56 calls, and quillmate went from 43 to 55 units by reading other companies' pages. Each call must earn its units. The producer's stated view is that the risk of a false unknown is bounded by the 3 blind reads. It replaces item (d) of the bounded dry stop ("any unread returned URL") and narrows audit finding F4.
  - Supervisor's risk note against S1-056 (and S1-057, S1-062). §4 evidence is EVERY page that a company-naming search returns, with its full text. A.2 asks only that the supporting sentence names the company, and that sentence can lie anywhere in the page. A lite result shows the URL, the title and the first part of the text. So a page that names the company only further down is unsignalled, and can still carry the only support for a field. After 3 blind reads, any further such page is never read, and the field ends unknown although the evidence supports it. The 3 blind reads cap what is spent on this case. They do not cap how many supporting pages can be missed. This is an accepted departure from S1-056 for economy, not a reading of the spec by this seat. The sample corpus cannot show how often it happens on another corpus.
  - Supervisor's reading of "names" (binding unless the producer overrides): match the normalised domain or the company name as whole words without regard to case (as in A.2) in the title and the snippet. In the URL, the domain counts as the host or inside the path, and the name also counts when its words are joined by "-", "_", "+" or "%20" (for example /news/acme-robotics-raises), since a URL cannot carry a plain space. Any narrower URL match would raise the risk above.
  - The 80-unit limit and the order of reads still matter: searches must not use up the units that the reads of signalled pages need while a field is missing.
- R-06 (producer; research order). In every regime (fast, slow, live), on fresh builds and refreshes, the research run starts only after the cheap steps have left at least one field unsupported. On a fresh build the cheap steps are the domain and combined searches, then the per-field aimed searches and their extracts. On a refresh they are the domain search, the R-02b re-read, then the per-field step. Reason: starting research early on slow builds breaks R-02 on refreshes and costs about 25 units for each company the cheap steps would have filled. No spec entry asks for early research. It leaves R-04 (S1-120) in force.
