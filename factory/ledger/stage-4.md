# Stage 4 requirement ledger — independent sources, batches and provider failure

Source: stage-4.md (full text). Stages 1–3 continue except where "Carry-over" says they change. §n means stage-1.md.
Coverage is against `test/stage_4/test_sample.py` and the helpers it calls only: **C** covered, **P** partly, **U** uncovered. Earlier suites are covered in the earlier ledgers.
Each entry is `id [mark] requirement ‖ proof`. H-nn are proposed rulings (below).

## Probe notation
- As before (RESET, BUILD, REFRESH, CLOCK, KILL, MRESET, FAULT, LOG, EPOCH). `CP4{e0: pages | e1: pages}` = a scratch corpus company with the stated pages (kind, lineage, published_at, true_from, prose, research entries). `BATCH(ds, n)` = POST /batches, then poll until `done`.

## Invariant
- S4-001 [P] Spending never exceeds a budget set by the spec or the caller: 80 units a build and `budget_units` a batch, counting what providers bill, under concurrency, retries, fallbacks and restarts. ‖ per BATCH and per build: LOG sum ≤ limit; also with weather, delays, drops, KILL. Shipped: one tight batch.

## Lineage header lines
- S4-002 [U] `Registrant`, `Canonical` and `First-Published-By` are read only from header lines of text a provider served (never prose, Facts, snippets or metadata); first line of a name wins. ‖ CP4 each in prose → ignored.
- S4-003 [U] Domains in these lines are normalised as §4 (trim, lowercase, one trailing dot, one leading www.). ‖ "WWW.Wire.TEST." → wire.test.
- S4-004 [U] The host of a Canonical URL is normalised the same way (port and userinfo not part of it). ‖ https://WWW.Wire.test:443/a → wire.test.
- S4-005 [U] A page with no valid Registrant line has its own URL's normalised host as registrant. ‖ missing; "not a domain"; a URL; empty → host.
- S4-006 [U] Invalid Canonical or First-Published-By values are ignored (H-01). ‖ CP4 each.

## Own pages and lookalikes
- S4-007 [U] A page counts as kind `own` for a company only when its registrant equals the company's domain. ‖ CP4 own page, Registrant other → aggregator.
- S4-008 [U] Every other page stating `Kind: own` is `aggregator` for selection, and its candidates report "aggregator". ‖ lookalike newer than the real own page loses.
- S4-009 [U] The same applies to the default kind: a page without a Kind line on the company's host with another registrant is not `own` (H-02). `filing` and `news` are unaffected. ‖ CP4.
- S4-010 [U] A lookalike is a page that STATES `Kind: own` and whose registrant differs from its own URL's normalised host. With no valid Registrant line it is never one. ‖ CP4.

## Origins
- S4-011 [U] Every page has one origin; rule 1: a (valid) First-Published-By domain, whatever else the page says (lookalikes included). ‖ CP4 FPB + Canonical + lookalike → FPB.
- S4-012 [U] Rule 2: when Canonical is not the page's own URL (exact string, H-01), the origin is that of the original, by the same rules (its FPB, its Canonical, its lookalike status, its registrant). ‖ CP4 originals of each kind.
- S4-013 [U] A self-referring Canonical is ignored. ‖ → registrant.
- S4-014 [U] From the sought page at most three Canonical URLs are followed in a row; where a fourth would be, that URL's host stands for the original's origin. The count is per sought page (a middle page may resolve further when it is the one sought). ‖ CP4 chain of 3, 4 and 5; both the head and a middle page as candidates.
- S4-015 [U] Cycles end by the same limit, with no loop or error. ‖ A↔B.
- S4-016 [U] Where no provider serves a page at a Canonical URL, that URL's host is used. ‖ CP4 canonical to a missing page.
- S4-017 [U] A build obtains from a provider each original that rule 2 needs, searchable or not, within its budget and the 10 s bound; it does not conclude "unserved" from an error, a refusal or an unaffordable call (H-03). ‖ hidden originals in LOG; FAULT(nimble, extract, error) then.
- S4-018 [U] An original obtained only for its origin is not evidence: it makes no candidate and no page version (H-04). ‖ original with its own claims → absent from candidates unless searchable or cited.
- S4-019 [U] Rule 3: a lookalike without FPB or Canonical-derived origin has the COMPANY's domain as origin (so it never corroborates the company's own pages). ‖ own + lookalike same value → origins [domain], corroborated false.
- S4-020 [U] Rule 4: otherwise the registrant. Pages with one origin are one source whatever their URLs, providers or kinds. ‖ three pages, one registrant → one origin.
- S4-021 [P] Every candidate carries `origin`. ‖ shipped compares origins of first builds with the corpus.

## Origins on fields
- S4-022 [P] Each field has `origins`: distinct origins of the candidates with the selected value, ascending by code point; [] when unknown. ‖ shipped structure check.
- S4-023 [P] `corroborated` is true exactly when `origins` has two or more entries. ‖ same.
- S4-024 [U] A single-value field's standing origins are the origins of every candidate with that value gathered by any ready build from the one that made it selected (its latest history entry) on, in build order, whether or not later builds gather it. ‖ CP4: origin A in e0, only origin B in e1 → corroborated false, corroborated_since set.
- S4-025 [P] `corroborated_since` is the time of the earliest ready build after which there are two or more standing origins, else null. ‖ shipped only checks the key and format.
- S4-026 [U] It survives later builds with fewer current origins; it never moves while the value stays selected. ‖ as S4-024, third build.
- S4-027 [U] A new selected value starts with no standing origins, also when an old value returns (A, B, A); candidates of that value gathered before it became selected don't count. ‖ CP4.
- S4-028 [U] Failed builds add nothing; builds with equal times are told apart by build order. ‖ equal clock.
- S4-029 [U] Imported candidates count as gathered at the imported researched_at; the builds of a stage-3 export count at their own times. ‖ IMP then GET.
- S4-030 [U] executives and investors: `origins` are the distinct origins of the candidates of all members, sorted; [] when unknown. ‖ CP4.
- S4-031 [U] `corroborated` is true only when EVERY member's candidates have two or more distinct origins; false when unknown. ‖ one member 2, one 1 → false.
- S4-032 [U] A member's standing origins start with the build after which it last became a member; candidates gathered before don't count; leaving and rejoining starts again. A member that stays while others change keeps its own. ‖ CP4.
- S4-033 [U] Their `corroborated_since` is the time of the earliest ready build by which every current member has had two or more standing origins (the latest, in build order, of the members' first such builds), else null (H-05). ‖ member joins; member leaves.
- S4-034 [U] All three keys are in as_of responses too, computed with no later build. ‖ as_of before and after corroboration.

## Investors
- S4-035 [P] An eighth field `investors` follows `executives` in every response that lists a dossier's fields (GET, as_of, /values, history). ‖ key order.
- S4-036 [U] Research still asks for the six fields; a research claim is never an investors candidate (its cited page's text may give candidates). ‖ LOG; CP4.
- S4-037 [U] Statement phrases: investor, investors, led by, backed by, participated; A.2 rules 1–4 apply (one sentence, names the company, has a phrase, no negating phrase). ‖ vectors per rule.
- S4-038 [U] The company's name and the statement phrases are removed first and separate words; names come from maximal runs of capitalised words joined by single spaces. ‖ "Investors Northwind Ventures …" → Northwind Ventures.
- S4-039 [U] A run of ≥ 2 words ending Ventures, Capital, Partners, Fund, Investments, Holdings or Equity is an investor name; a one-word or other-ending run is not. ‖ vectors; "The Northwind Fund" → whole run.
- S4-040 [U] In an excerpt with an A.4 amount, the run starting directly after "led by " or "backed by " (one space) is a name whatever its length and ending; without an amount it is not. ‖ the two spec sentences; two spaces; "led by the …".
- S4-041 [U] An excerpt supports EVERY investor name it contains (no one-value rule); names are as written; one candidate per (page, name). ‖ two names in a sentence; same name in two sentences of a page.
- S4-042 [U] A candidate's value is one name; it carries all candidate members including origin. ‖ shape.
- S4-043 [U] A name is a member when some candidate with it has kind own or filing (kind after S4-007..009), or its candidates have two or more distinct origins. ‖ one news page → not; two pages one origin → not; two origins → yes; lookalike "own" alone → not.
- S4-044 [P] The value is the members' names sorted by code point, or null. ‖ shipped one value.
- S4-045 [U] investors is `known` exactly when it has a member, else `unknown` even with candidates; then candidates are listed, citations [] , origins [], corroborated false, true_from, learned_at, corroborated_since null. ‖ CP4 single news mention.
- S4-046 [U] `selected` is true on every candidate whose name is a member and false on others. ‖ CP4.
- S4-047 [U] `candidates` lists every candidate in the stage-2 rank order (not grouped). ‖ re-sort.
- S4-048 [P] `citations`: per member in value order, every candidate with that name in rank order. ‖ shipped only "not invented".
- S4-049 [U] A member's true_from is the EARLIEST non-null true_from of its candidates (null if all null); the field's is the latest of the members', null when value null or any member's is null. ‖ CP4.
- S4-050 [U] The field learned_at is the time of the build that made the array the selected value; a candidate's learned_at is by (name, URL, provider). ‖ stage-3 probes.
- S4-051 [U] /values decides membership from the candidates at true_at (kinds and origins of those versions) and gives value, true_from, citations by these rules; null/[] without members. ‖ date before the second origin holds.
- S4-052 [U] History/feed typing: a name new to the value counts as correction when its true_from and the EARLIER value's true_from are non-null and its is on or before it; the entry is correction only when every name in exactly one of the two values counts. A removed name never counts (H-06). ‖ table: add earlier, add later, remove, null→value, value→null.
- S4-053 [U] A history/feed entry appears only when the array changes; first-value rules as stage 3; one build's feed entries number investors last. ‖ build changing several fields.
- S4-054 [U] Screens give investors no stage-2 test id; /contested's "no field is contested" means the six; all stage-2/3 screens keep working. ‖ DOM scan.

## Batches
- S4-055 [P] POST /batches needs a bearer token (401) and an Idempotency-Key (400 missing, 422 > 255). ‖ shipped: missing key.
- S4-056 [U] It is the third idempotent write path under §7: replay → 200 with the original body, no new build or batch; same key, different body → 409; only success claims the key. "Same body" compares domains and budget_units as JSON, type-strictly: true is not 1, "1" is not 1 (H-07). ‖ replay; replay with true after 1 → 409.
- S4-057 [U] domains missing, empty or > 50 entries → 422; exactly 50 accepted. ‖ 0, 50, 51 (shipped: empty).
- S4-058 [U] An entry invalid after normalisation → 422; two entries equal after normalisation → 422 ("A.test", "www.a.test."). ‖ each.
- S4-059 [U] budget_units missing, non-integer of ANY JSON type (string, true, 1.5, null, list), < 1 or > 100000 → 422, even where §5 would say 400; 1 and 100000 accepted. ‖ each (H-07 for 1.0).
- S4-060 [U] domains not an array, or a non-string entry, is 400 per §5 (H-07). A non-object or unparseable body is 400. ‖ each.
- S4-061 [U] A refused request creates no batch or dossier and makes no provider call. ‖ one bad entry among good ones.
- S4-062 [P] 202 body: batch_id, state, budget_units, spent_units, dossiers [{domain, state}] with normalised domains in the order given. ‖ shipped.
- S4-063 [U] A domain without a dossier gets one and the batch runs its first build; one with a dossier is not researched, whatever its state, and costs the batch nothing. ‖ mix; LOG.
- S4-064 [P] spent_units is the total cost of the batch's builds' calls and never exceeds budget_units; each build also stays ≤ 80; each build's cost also counts in its dossier. ‖ shipped one budget; also 1, 25, 26, 5000.
- S4-065 [U] The budget is shared atomically: concurrent builds can never together reserve beyond it (in-flight calls included). ‖ 50 domains, budget 100, 1 s delay.
- S4-066 [U] When a further call would exceed the budget the batch does not make it (H-08); remaining builds complete with the pages and claims obtained, each field known exactly when those support a value (H-09). ‖ tight budgets; compare fields with served texts in LOG.
- S4-067 [U] A batch build that obtained nothing (no call succeeded) ends failed (§8) (H-10). ‖ budget 1 with 3 domains.
- S4-068 [U] Batch builds are ordinary builds: time = the batch request's, one per dossier (a refresh meanwhile starts none), history/feed rules, the 10 s bound each in the fast regime, also 50 at once. ‖ refresh during batch; 50-domain batch timed, statuses compared.
- S4-069 [U] A concurrent POST /dossiers or second batch for the same new domain never starts two builds. ‖ parallel requests.
- S4-070 [P] GET /batches/{id} returns the same shape with current dossier states and spend. ‖ shipped.
- S4-071 [U] `state` is running while any of the batch's OWN builds runs, then done; a batch that started none is done at once (H-11). ‖ all-existing batch.
- S4-072 [P] Unknown batch, or another user's → 404 not_found; no token → 401. ‖ shipped: other user.
- S4-073 [U] spent_units never decreases and is final when done; later refreshes of its dossiers don't change it. ‖ refresh after done.

## Provider failure
- S4-074 [U] After a 5xx or 429 the build continues; it may repeat the request there or elsewhere. ‖ weather and faults.
- S4-075 [P] With every call to one or more other providers failing and nimble answering, the build ends ready with every field known that evidence reachable through answering providers supports. ‖ shipped: each optional provider alone; also all three together; kernel session faults.
- S4-076 [P] With every research run failing, ready with every field that search and extract can reach. ‖ shipped nimble research error; also research 429 forever, accepted-then-failed run.
- S4-077 [U] With every call to every provider failing, the build ends failed, within 10 s when answers come within 1 s, and within 300 s always. ‖ FAULT all error; error + 0.9 s delay.
- S4-078 [U] A failed build leaves fields, history, feed and researched_at as they were. ‖ refresh under total failure.
- S4-079 [U] A refused call costs nothing, in the dossier and the batch. ‖ spent_units 0 after total error failure.
- S4-080 [U] A batch under provider failure behaves the same per build and still ends done. ‖ FAULT + BATCH.

## Restarts
- S4-081 [U] Batches survive a restart like other state (id, owner, budget, spend, domains, replay). ‖ KILL after done; compare.
- S4-082 [U] With builds running at the kill, everything else is answered as before. ‖ KILL mid-batch; compare all other reads.
- S4-083 [U] Each build running at the kill ends ready or failed within 10 s of the first 200 from /health after restart (calls then answering within 1 s); none stays building. ‖ poll from first health (H-12).
- S4-084 [U] If it ends failed it leaves the fields as they were. ‖ ready dossier, KILL during refresh.
- S4-085 [U] It is one build across the restart: calls before and after together ≤ 80 units; a batch's builds together ≤ budget_units. ‖ KILL with high spend; sum LOG.
- S4-086 [U] EVERY unit a provider billed, before and after, is in the dossier's spent_units and, for a batch build, the batch's, including calls in flight at the kill that were billed; unbilled in-flight calls may be counted too (H-13). ‖ delay fault on every method, KILL mid-call: LOG sum ≤ spent_units.
- S4-087 [U] The batch of interrupted builds ends done after the restart, and its replay still answers. ‖ KILL mid-batch.
- S4-088 [U] After the restart a refresh of each such dossier starts a new build as usual. ‖ REFRESH → new calls.

## Upgrades
- S4-089 [U] Import accepts the same team's stage-1, stage-2 and stage-3 exports and its own. ‖ IMP1..3 from the frozen images.
- S4-090 [U] Dossiers, candidates, history, feed (same seq) and completed idempotent responses survive (replays return stored bodies unchanged), with tokens and accounts. ‖ compare.
- S4-091 [U] From a stage-3 export the builds are kept: as_of and /values answer as stage 3 did, plus the investors field and the new keys. ‖ grid before (stage 3) and after.
- S4-092 [U] Imported candidates with no recorded origin take their URL's normalised host, lookalikes included; their kind stays as recorded (H-14). ‖ IMP3.
- S4-093 [U] origins, corroborated and corroborated_since of imported state follow from those origins and S4-029. ‖ two hosts with one value → corroborated.
- S4-094 [U] From earlier exports investors is unknown with no candidates, in the current state and every kept build, with no history entry; the first ready build with a value adds change (from null), or initial when it is the dossier's first ready build. ‖ IMP3 then REFRESH; both cases.
- S4-095 [U] The stage-4 export is complete (candidate origins, batches with owner, budget, spend and domains, investor history) and round-trips: every read answers the same, including as_of, /values and GET /batches. ‖ export, import, compare, twice (H-15).
- S4-096 [U] Invalid stage-4 state → 422, nothing changes, never 5xx; format_version stays 1; import calls no provider and leaves the clock alone. ‖ damaged-export fuzz.
- S4-097 [U] Import or reset during a batch cancels its builds, which change nothing afterwards (spend included). ‖ reset mid-batch.

## Limits and delivery
- S4-098 [U] Earlier limits hold with the new work: requests ≤ 5 s with 50 in flight, builds ≤ 10 s in the fast regime (originals included), reset/import ≤ 10 s, start ≤ 60 s. ‖ loads of 50, statuses compared.
- S4-099 [U] stage-4/ has its own Dockerfile, RUN.md, complete source, no .git or state; stages 1–3 unchanged. ‖ isolated build; git diff.

## CARRY-OVER

Confirmed unless listed: all rulings and entries as amended for stage 3 (D-02, D-03, D-05, D-07, D-08, D-10, R3-1, C-01, C-02, G-01..G-13, A-/R- items). Changes for stage-4/ (confirmed by C-04):

| item | change |
|---|---|
| **C-02 and G-09 (and the G-09 clarification)** | **Replaced for stage 4 by H-12 and H-13.** An interrupted build ends `failed`, and the dossier shows it. |
| S2-003, B-12 (default kind) | Now also requires registrant = company domain (S4-009). |
| S2-035, S2-044 (status) | investors is known exactly when it has a member (S4-045). |
| S2-031, S2-043 | For investors: S4-046, S4-048. |
| S2-024 (evidence) | Unchanged. Originals fetched only for origin are not evidence (H-04). |
| B-03, B-04, B-05 | Unchanged: only browser text makes candidates. H-09 keeps a batch from buying claims it cannot read. |
| B-19 (finish on budget) | Also for the batch budget. |
| G-12 (/values) | Unchanged: exactly value, true_from, citations per field; "the keys this stage adds" is the investors entry there. |
| G-10, H1 order | Unchanged. |
| C-03 (N1..N4) | In the first stage-4 work item: N1 slow-kernel timeout must not lose a higher-priority page's budget; N2 no new open for 1.1 s after a 429; N3 failed BEGIN exits 70; N4 render for kernel statuses other than 404 and 410. |
| Stage-3 acceptance notes | S3-KQ (R3-2), X1–X4 and N5, with N1–N4, are in the first stage-4 work item as the producer lists it; their texts are below. "200 builds at 0.95 s exceed 10 s" is listed there too. |
| Gaps that remain | S3-UPG (stage-2 export has no build history) and S2-116. A stage-3 export is complete, so stage 4 adds no upgrade gap. |

## RULINGS (H-01..H-15: confirmed, see C-04 at the end)

- H-01 Header validity. A domain value is valid when, normalised as §4, it is a valid host name. A Canonical is valid when it is an absolute http or https URL whose host is valid; "not the page's own URL" is exact string inequality. Invalid values count as absent. Duplicate lines: the first of a name counts, valid or not (B-11).
- H-02 Default kind. `own` needs registrant = company domain in every case. A page with no Kind line is `own` only when its URL host AND its registrant are the company domain; otherwise `aggregator`. A page with another host, Kind own and Registrant = company domain is `own` (it states own and the registrant matches), though it is also a lookalike by the definition, with origin the company domain either way.
- H-03 Obtaining originals. Only for pages that hold candidates, and their chains (no other page's origin is observable). An original already obtained in THIS build is reused; earlier builds' texts are not. Otherwise the cheapest read that serves the header: a plain Nimble extract (1 unit), since an original needs no browser text. Reserve its unit as soon as the need is seen, ahead of further ordinary reads. On an error, retry or use another provider. Only an answered "no page" means unserved. If budget or time still prevents the read, use the URL's host and log it: a known risk, since it can count one source twice.
- H-04 An original fetched only for origin makes no candidate, version or citation.
- H-05 corroborated_since for multi-member fields = the latest, in build order, of the current members' first qualifying builds. Why: "the earliest build after which every member has had two or more". A removal can therefore move it earlier, to when the remaining members qualified.
- H-06 A name only in the earlier value never counts as a correction (the definition covers only new names), so any removal makes `change`.
- H-07 Batch input types. budget_units is an integer only as a JSON integer literal (1.0 and 1e2 are 422). domains of the wrong type, or non-string entries, are 400 (§5); when domains has the wrong type AND budget_units is bad, 400 first (type checks precede values, A-13). Idempotency identity compares JSON types strictly, also for the two older write paths. Note: in Python True == 1.
- H-08 "The budget would be exceeded by a further call": a call whose price exceeds what remains (after reservations) is not sent; a cheaper call that still fits may be. Collecting an already-paid research run (free) is allowed.
- H-09 Claims under a tight budget. B-04 stays (a claim makes a candidate only through its cited page's browser text). So that "known exactly when the obtained pages and claims support a value" holds on either reading, a build submits research only when, after the 25 units, it can still afford to read the pages research cites (reserve at least 6 reads at the route's real price). Otherwise it skips research and spends on search and reads. Cited pages are read first. Residual risk: provider errors can still leave a claim's page unread.
- H-10 A batch build left with no budget for any call ends failed (§8, none of its calls succeeded). The batch should therefore split its budget so that every build can make its domain search and some reads before any build buys research.
- H-11 Batch state comes from its own builds. dossiers[].state is each dossier's current state, even when another client's refresh makes it building after the batch is done.
- H-12 (replaces C-02/G-09 for stage 4) At startup every build that was running is ended `failed` at once: the dossier's state is failed, and fields, researched_at, history, feed and versions are as they were. The build is logged with its own time and units. Why: stage 4 allows exactly "may end failed … leaves the fields as they were (§8)", and showing `ready` would claim the interrupted build ended ready although nothing of it was published. It needs no calls after the restart, so S4-083 and the "one build" limits hold at once. Resuming is allowed by the spec but not asked for.
- H-13 Billed units across a kill. A call's units are saved durably BEFORE it is sent (as outstanding), and settled on the answer (charged, or released if refused or answered free). While running, spent_units shows settled units only, so it never falls. At restart, settled plus outstanding are counted in the dossier and the batch. Outstanding units count against both budgets from the moment they are reserved. This replaces saving at the charge (1637b53..8e7eedf), which loses calls billed but unanswered at the kill. It covers kernel loads (counted before goto) and research submission.
- H-14 Imported kinds are kept as exported: no export holds Registrant lines, so lookalikes cannot be recomputed. Imported origins are URL hosts, even for pages that had lineage lines.
- H-15 The stage-4 export is told apart from stage-3's by an explicit member in `state`. A stage-3 shape never has origins or batches.

## ECONOMY
- Economy is scored on a stage-4 workload (units per correct field). New costs: originals (1 unit each, only where a candidate page names another URL as Canonical); investor discovery needs its phrases in snippet signals and queries (investor, investors, led by, backed by, participated); batches must share a budget well (H-09, H-10).
- Floor: economy-floor-stage4.md (follows).

## RECEIVED FROM THE PRODUCER (texts as given; the test results in them are the editor's and were not measured by this seat)

- R3-2 (binding). With 12 builds at once on the kernel route, kernel queue overflow sends reads to the 3-unit render until the 80-unit cap stops reading, so a supported field ends unknown: brightwater-labs funding_total was known (42500000) one at a time, and unknown in 6 of 8 rounds of 12 simultaneous refreshes (probe_together.py) and in 2 of 2 runs of probe_r04 "refresh delay 0.95 12 at once". Builds stayed within 10 s; the render route had no such loss. Ruled: accepted for stage 3 as a budget-limited outcome under B-19 (known gap S3-KQ). The fix is the FIRST stage-4 work item: wait for kernel while the projected wait keeps the build inside its time bound, and prefer waiting over overflow when the budget is tight. Acceptance test: those two probes, with statuses equal to one-at-a-time and builds within 10 s.
  - Supervisor's notes. It bears on S4-098 (statuses compared, not only times), S4-066 and S4-068 (batches run many builds at once, up to 50) and N1. A test at 12 builds does not show the result at 50.
- X1–X4 (the editor's stage-3 design notes, design-notes-stage3.md; none blocking): X1 the evidence screen of a failed first build says no source supports or names a value, although no source was reached; X2 the contested executives card does not mark which title is contested; X3 inconsistent wording, "Not found yet" against "Not found in the sources read"; X4 no gap under the Executives row.
- N5 (stage 2, minor, open): /login with a revoked token still shows "Signed in as" until the next request reveals the 401.

## PRODUCER DECISIONS (binding)

- C-04 (producer). H-01 through H-15 are CONFIRMED as proposed, and so is the carry-over table. Points the producer stressed for the build: valid header values, an absolute http(s) Canonical, an exact-string self test, the first line wins (H-01); default kind own needs URL host AND registrant (H-02); originals only for candidate pages and their chains, reused within the build, read the cheapest way (a plain Nimble extract at 1 unit), their unit reserved early, errors retried, and only an answered "no page" means unserved (H-03); an original read only for origin makes no candidate, version or citation (H-04); multi-member corroborated_since is the latest, in build order, of the current members' first qualifying builds (H-05); a removed investor never counts as a correction (H-06); budget_units only as a JSON integer literal, wrong-typed domains or entries 400 with type checks first, replay identity type-strict on all three write paths (H-07); a call that doesn't fit the batch budget is not sent, a cheaper one may be (H-08); research only if its cited pages can then be afforded, at least 6 reads at the real route price (H-09); every build of a batch gets its domain search and some reads before any buys research, and a build with no budget for any call ends failed (H-10); batch state from its own builds (H-11); at startup every running build ends failed at once, the dossier shows failed with fields unchanged, and the build is logged with time and units (H-12, replacing C-02 for stage 4); each call's units saved durably BEFORE sending, settled on the answer, settled plus outstanding counted at restart, outstanding counting against both budgets (H-13); imported kinds kept and imported origins = URL hosts (H-14); the stage-4 export marked explicitly in state (H-15). Economy: originals cost 1 each only where a candidate page names another URL as Canonical; the investor phrases go into snippet signals and queries.
  - A later-delivered, narrower message confirmed H-02, H-07, H-09, H-12 and H-13 and said the rest would follow. It appears to have crossed with the complete decision, which covers all fifteen.
- C-05 (producer). R3-2, X1..X4 and N5 BIND stage 4, as items of the first stage-4 work item:
  - R3-2 / S3-KQ: the fix is time-based overflow (wait for kernel while the projected wait keeps the build inside its cut-off). Acceptance test: probe_together.py and probe_r04 "refresh delay 0.95 12 at once", with statuses equal to one-at-a-time and builds within 10 s.
  - X1: the evidence screen of a failed first build must not say no source supports a value when none was reached.
  - X2: the contested executives card marks which title is contested.
  - X3: consistent "Not found" wording.
  - X4: a gap under the Executives row.
  - N5: /login with a revoked token still shows "Signed in as"; minor and OPTIONAL.
  - The oracle and floor at 9bdd4c4 are accepted (96/96 key "4" values; kernel floor 536/543, about 5.8 per field).
- C-06 (producer). The audit ACCEPT of the WI-4.0 rework at e3c0ca5 is noted. Two limits of the page-read priority rule (N1) are ACCEPTED KNOWN LIMITS; no fix is required, because claiming 3 units for every kernel read would cut queueing and work against the economy goal. WI-4.0 acceptance still waits for the editor's runs at e3c0ca5: statuses AND times at 50 builds, and the ferncliff/tidemark single-candidate question.
  - **P4-01, rejected kernel text** (research/gateway.py at e3c0ca5, the claim at line 392 and the charge at 447). A served load costs its 1 unit; if the text is rejected or read() fails, the render needs 3 NEW units, but only 2 are claimed, so a lower-priority render can take the third. Measured by this seat with a fake kernel: a later page was rendered after an earlier one went unread for lack of budget in 3 of 1,500 mixed-failure runs, 62 of 1,500 with rejected text common, and 0 of 1,500 without rejected text. Needs a tight budget. Bears on N1 and R3-1's budget order.
  - **P4-02, later kernel reads.** Each kernel read reserves its 1 unit before anyone knows that an earlier read will fail, and claims do not block it. So after a 403 or a dead session a later page can be read by kernel while an earlier one lacks 3 units (278 of 1,500 runs without rejected text). Intended under S3-KQ; not a breach of C-03's N1, which concerns overflow renders.
  - Supervisor's note. These runs do not show S3-KQ solved at 50 builds (S4-068, S4-098).
- C-07 (producer; stage-4 budget priority).
  1. WI-4.0 at e3c0ca5 is ACCEPTED for its scope. This is item-level acceptance only: stage 4 is accepted only at the final revision, after a full re-verification. Basis as reported by the producer, not measured by this seat: the supervisor's audit ACCEPT; the editor's single REJECT point (after a kernel failure on a tight budget, later pages are read by kernel while earlier ones go unread) falls under P4-02, which the editor said turns that verdict into ACCEPT; and the editor's evidence (B1 12/12, B2 10/10, wake at 1.10 s, probe_together 0 wrong, probe_r04 six rows, 50-at-once 4/4 identical on both routes, stage-3 meter 84/84, harness stages 1-3 in checks/s4-3-e3c0ca5-clone-host).
  2. **P4-02 is NARROWED** (replaces its text in C-06). Basis, the editor's probe_kernel_regime.py at aeb0ee9, as reported: 24 reads, 24 units, u0 and u1 time out after 1.0 s, result "--KKKKKKKKKKKKKKKKKKKKKK"; when they timed out, 14 of the 22 later reads were still queued, each holding 1 unit. From now on:
     - (a) a read that has not started loading (queued, not sent) MUST give up its reserved unit to an earlier ticket's need, lowest priority first. Earlier needs are a render after a kernel failure, a timeout or rejected text (this also covers **P4-01**), and an original's fetch (WI-4.1 F1/R3).
     - (b) units already charged, or held by a load already sent, stay with that read. Only this part remains an ACCEPTED KNOWN LIMIT.
  - It goes into the same commit as WI-4.1 rework 2, whose design holds nothing in advance and takes units back from unsent reads, lowest priority first. To be shown there: probe_kernel_regime.py has u0 and u1 rendered and the lowest-priority pages giving way, for the timeout case and the session-death and 503 variants; the B2 24/30-unit probe and the supervisor's R3 cases pass.
  - Supervisor's notes. (1) The part of P4-01 that (a) covers must now be met when units sit with unsent reads; P4-01 or P4-02 remain limits only for units charged or held by a sent load. (2) "An earlier ticket's need" is read, for an original's fetch, as the need of the page that requires it: it may take from unsent reads of lower priority than that page. (3) A read that gives up its unit while still queued must leave the queue, or reserve again before it loads, so that no load is ever sent without its unit reserved (80-unit limit).
  - Confirmed by the producer after recording: both readings in notes (2) and (3) of C-07 are BINDING for WI-4.1 rework 2, and the director is to add a test for each. (1) An original's fetch may take units only from unsent reads ranked below the page that needs the original, lowest priority first. (2) A queued read that gives up its unit must leave the queue, or reserve a unit again before it loads; nothing is ever sent without a reserved unit, so the 80 cap and the batch budget hold at every moment.
- C-08 (producer; the original's unit when reads are sent together; F1/R3, S4-017, H-03; after the audit of 2df7202).
  - Finding (this seat's audit of 2df7202): with nothing held in advance, a round's renders are all sent at once, so no unsent read is left to take from. One copy of a hidden original, render, 9 units: all 3 renders ran, the original got no unit, and its origin was hidden.test (true wire.test); kernel with 3 units the same.
  - RULING: when a read round would leave less than 1 unit of the build's budget (or of its batch share) after its reads, hold back 1 unit from that round, dropping its lowest-priority read if need be. The unit is for an original. It is released the moment the round's texts show no copy that needs one. Nothing is held when the round does not bind, so the six-plain-pages and ferncliff results must stay as on 2df7202 (R4).
  - Supervisor's notes. (1) The held unit is a reservation in the build budget AND the batch pool, so it must leave both when released, once. (2) It must not be a take-back target for a later need of the same round. (3) "Binds" is judged with the real price of the route (kernel 1, render 3), as H-09 does.
- P4-03 (producer; ACCEPTED KNOWN LIMIT, from C-08). Two or more copies, or a chain of two or more originals, inside one binding round may still lack units. The origin then falls back to the host, as the spec allows for a page no provider serves. P4-01 and P4-02 are unchanged (C-06, C-07).
- C-09 (producer; remaining work split after the third rejection of WI-4.1). Order: E1, then E2, then C1 (WI-4.3 S1 and S2), then D (screens D1-D9); each a new commit with tests.
  - E1a, overspend: in every exit of _kernel_attempts and _kernel_read, test evicted.is_set() and return _EVICTED, so each unit is settled once; take-back and the read share ONE record of who owns the unit; invariant tests (spent + reserved never above the budget, reserved never below 0, at every step) in single builds and in a tight two-build batch.
  - E1b, session leak: when a read is cancelled with a finished acquire task, give its session back; cancel and await the other task on every exit; a test of 300 rounds of random cancellation, then all 4 sessions usable.
  - E2a: an origin is produced through the SAME rule the loader checks (one function), never null for a candidate; loading the service's own journal never fails on a value the service wrote; tests with a 3,000-character host and "https:///p" across export, import and restart.
  - E2b: C-08.
  - Supervisor's notes on E1/E2 (to be checked in the audit): (a) the cancellation race: a read evicted and then cancelled before it leaves _kernel_read must not settle again (gone is set only from the return value); (b) for E2a, lengthening or dropping the cap is safer than truncating, because truncating can merge two distinct hosts into one origin; (c) for a page whose URL has no host, a fallback origin must be stated (this seat suggests the company's domain, which cannot corroborate anything by itself); (d) the E1 probes must also run with a batch pool in the round (S4-065).
- C-10 (producer; binding additions to E1/E2, replacing this seat's suggestion on hostless pages). All five additions in C-09's supervisor notes are binding and go into the same commits, with these rulings: the shared ownership record is the only thing that settles a unit, with a test that evicts a read and then cancels it; invariant tests run with the batch pool, and the pool's used count equals spent; origins are NOT truncated, and the length cap is raised or dropped on both sides through one shared rule; the held unit of C-08 leaves the build budget and the batch pool together exactly once, a later need of the same round cannot take it back, and "binds" is judged at the route's real price (kernel 1, render 3).
  - **Hostless URL, RULING:** a URL with no host (for example "https:///p") is not a usable page. It makes no candidate and no citation, and is never read as an original; as a Canonical it is invalid (H-01). This replaces this seat's suggestion of the company's domain as its origin. A test is required.
  - Supervisor's notes. (1) Such a page makes no page version either (G-01: a version needs browser text the build obtained for a usable page). (2) A search hit with no host is skipped without a charge. (3) The rule covers every field, executives and investors included, and imports: a candidate whose URL has no host in an imported state is refused with 422, not given an origin. (4) Without a host there can be no registrant (lineage rule 4), so no origin can exist for it.
- C-11 (producer; E1 after this seat's audit of 5aff6ac and 17a70b9).
  - ACCEPTED in 5aff6ac: B1 whitespace hosts; S1 batch ids; S2 (a refused call costs 0, nothing left outstanding); the three deterministic C-07 race cases. REJECTED: 17a70b9 (it breaks B2/N1: at 24 units KKKKKKKKnnnn with 4 units unspent; at 30 units a later page rendered while pages 14-18 were unread; 2 sessions lost after 60 rounds).
  - STILL OPEN in E1: E1a overspend, partly fixed (budget violations in 1,500 mixed-failure trials: 4 at 5aff6ac, seeds 663, 980, 1423, 544; 6 at 17a70b9, seeds 195, 518, 529, 688, 802); E1b session leak, not fixed (cause: _acquire_unless_evicted does not give back a session that finished while the outer read was cancelled; 35 of 3,000 trials ended with open > idle); a new N1 regression (16 of 1,500 all-success trials rendered a later page after an earlier one went unread; e3c0ca5 and 2df7202: 0); S2 notes (an exception before anything is sent is charged 3 units; the restart cap in journal.py hides billed units, which spec Restarts forbids: count in full, log loudly, make the loader tolerate it). E2a stays open (a 3,000-character host and "https:///p" give origin null).
  - ACCEPTANCE BAR FOR E1 (one commit): the seeds above clean; probe_kernel_regime fuzz at 0 violations, with the batch pool; 0 sessions lost after 300 rounds of random cancellation; B2/N1 back to 5aff6ac's patterns (KKKKKKKKnnnnn at 24 units, KKKKKKKKnnnnnnn at 30); 0 N1 violations in the all-success trials; B1, wake, N2 and C-07 (u0 and u1 render) still met.
  - **FALLBACK RULING:** if the next E1 commit still breaks any of these, the kernel scheduling and budget paths of e3c0ca5 are restored in a NEW commit (e3c0ca5 was accepted: 0 overspend, 0 leaks, B2 met), keeping only what later items need: the batch pool hooks, H-13 outstanding units, and the C-08 hold for originals. C-07(a) (queued reads yielding to earlier needs) is then an UNMET requirement, recorded with its probe numbers, and P4-02 returns to its C-06 form. The director may take the fallback at once.
  - Supervisor's notes. (1) After a fallback, S4-065/066 still need the invariant tests with the pool, and C-07 reading 2 no longer applies since nothing is taken back. (2) The unmet C-07(a) would leave the editor's u0/u1 case ("--KKKK..." with 14 queued reads holding units) as a known failure, and the final report must say so. (3) The restored paths must still pass this seat's stress, leak and double-release probes: e3c0ca5 had 0 leaks in 300 rounds, 0 budget violations, and B2 met, but its all-success N1 count and the originals' hold (C-08) are to be re-measured on the new commit.
- C-12 (this seat, asked by the producer; a batch counted past its budget, export and import; final audit at 001aa22).
  - QUESTION: after an S2b restart that counts a batch past its budget, the service's own export is refused by import with 422. Is that allowed under H-12/H-13, or a gap against S4-089 / S4-095?
  - RULING: H-12 and H-13 do not permit it, and S4-089 is not relaxed: every export of a state the service can reach by its own operation must import. A batch past its budget is NOT such a state while accounting is correct: H-13 counts settled plus outstanding units, and every outstanding unit was reserved within the build and batch budgets before it was sent. It arises only from an accounting defect (as F1 at c2a07ff) or an edited journal.
  - So: (1) any path where the service's own operation yields such a state fails S4-064, S4-089 and S4-095; (2) a probe that builds it by editing the journal or lowering a stored budget passes when the restart loads it, counts every unit and logs it, and its refused import is not a failure; (3) the final report lists it as a known limit, K-S2B: "if accounting ever failed, import would refuse the whole export".
  - Not required: accepting such a batch at import, with a log, would remove the limit.
- C-13 (this seat, asked by the producer; the C-08 deferred read).
  - QUESTION: before research answers, a round's binding is judged on the room minus the 6-read cited reserve, while the deferred read judges room without it; the deferred read is also serial and is not started after the time cut-off. Ledger breach or known gap?
  - RULING (from reading the code at 001aa22; not timed): a known gap, K-E2B, not a breach by itself. At most one read per round is deferred, so the round starts no more ordinary reads than before C-08. The cited reserve can lose about one unit more, to the original, which H-03 already puts ahead of ordinary reads. Holding on the reduced room only delays a read.
  - It BECOMES a breach, for the editor's timing on the final revision to check, if the serial read makes a fast-regime build pass 10 s (S4-068, S4-098), or if in the fast regime a deferred read is dropped by the cut-off with units free and a field, candidate or origin then differs.
- C-14 (this seat, asked by the producer; editor's step 15 (A); a lone surrogate in an imported token answers 400 malformed_request).
  - RULING: 422 validation_failed is required (S4-096; stage-1 spec §10 "an invalid state give 422"; §5 keeps 400 for a body that does not parse or a field of the wrong type). The body parses and the field is a string; the value in it is what cannot be accepted. The 400 is the last-line guard answering an unexpected UnicodeEncodeError. The other halves are met: no 5xx, nothing changes, and a later write still commits. Same on 8e7eedf and 86091d0, so not new in stage 4.
  - Binding on the fix: refuse only a string the service cannot store as written (those the journal binds directly: tokens, user ids, batch ids and any other key column). Do NOT refuse surrogates in general: signup can put one in email or display_name, and the service's own export holding it must still import (S4-089).
- C-15 (this seat, asked by the producer; editor's step 15 (B); stage-2 corpus case long-unnamed leaves searchable pages unread with units left).
  - CAUSE: the cap of 3 blind reads (Settings.max_blind_reads, engine._to_read): pages whose URL, title and snippet do not name the company. Not an originals defect. Reproduced with the cap on both readers at 001aa22 and 8e7eedf (4 of 5 pages in this seat's fake), all 5 with the cap lifted.
  - RULING, render route: not a new breach. It is the departure from S2-022 that B-07 records and D-09 and D-10 keep for the render route. It is listed as known gap K-B07, even with units left.
  - RULING, kernel route (stage-3/ and stage-4/): the cap BREACHES B-07 and D-02 as kept by D-10 ("with kernel, every returned page is read while budget remains"), and so S2-022 and "known exactly when the evidence supports a value" for those pages. It is in accepted stage-3 8e7eedf: this seat missed it at that acceptance. stage-3/ stays frozen.
  - Cost, measured by this seat with fake providers at 001aa22: lifting the cap on the kernel route takes the sample from 711/751 to 914/914 units with the same 192/192 results (7.61 to 9.52 units per field), and some build reaches 80. So the fix is small in code and not cheap in units. Fixing it or accepting it as known gap K-B07K, with this cause and cost stated, is the producer's decision; either way the final report must name it.
- C-14 and C-15, producer's decisions.
  - C-14: fix in this round, within the limits above. Tests: a surrogate token is 422 and changes nothing; the service's own export with a surrogate display_name imports with 204.
  - C-15: ACCEPTED as known gap K-B07K, no code change; max_blind_reads is not touched. Reasons given: the sample cost for no gain (711/751 to 914/914 units, 192/192 unchanged, builds reaching 80), a scheduling change would reopen the budget, 80-cap and 10 s audits, and render already records the same departure. The final report states it as NOT MET on kernel, with cause, cost and effect (on pages that do not name the company a field can come out wrong). stage-3/ stays frozen with the same gap. The whole-ledger verdict lists S2-022 on kernel as this named exception.

- C-16 (this seat; the render turn of an evicted read; 133893c; C-07, C-03 N1).
  - RULING: allowed. A queued kernel read that gave its unit up never loads. It may then ask for a render in its own turn, as a failed kernel read does: its request holds back lower-ranked renders, and it may take units from lower-ranked unsent reads. This reads that render as the page's own need, in N1 order, and extends the list of earlier needs in C-07 (a).
  - C-07 (a) holds (from reading): an evicted read returns before goto, also when evicted while waiting for a slot. C-07 note (3) holds: it leaves the queue and reserves the render's 3 units before sending.

## FINAL WHOLE-LEDGER AUDIT (script-supervisor), R = 133893c39841e42b8c038d91dde749fc925ababe

Verdict: ACCEPT

No failing id. Producer: stage 4 is accepted at this revision on both verdicts, and stage-4/ is frozen (as reported to this seat).

### Basis and limits
Clean extract of R, fake providers and fake kernel sessions, stand-ins for Starlette and WebRouter. This seat used no HTTP service, mock web server, Chromium or image, did not run the test suite, and ran no CPU load loop. It used the mock's sample corpus and ranking code in-process for the oracle and batch runs. The editor's results are not part of this seat's evidence.

### S4 ids (99)
- MET, with runs at R (some only in part): 001-027, 030, 031, 033, 037-040, 043, 044, 051, 052, 055-067, 069-072, 074-077, 079-081, 083, 085-089, 090 (kept replay only), 091-096.
- MET by reading or earlier runs only: 028, 029, 032, 034-036, 041, 042, 045-050, 053, 073, 078, 082, 084, 097. Routes, timeline, builds and store are unchanged since 6d3282d.
- CANNOT TELL by this seat, resting on the editor's runs: 054, 068, 098, 099.
- Stage folders 1-3 are unchanged since their last commits (0315574, fda5df3, 8e7eedf); their suites were not rerun here.
- Closed since the item audits: S4-017, 022-025, 074, 081, 083, 095, 096.

### Runs at R
- Originals: late.py 4 of 4 rows read wire as evidence (F6 closed); w_blind, w and twowait origins right in every row; chains, cycles and unserved originals right.
- Charging (F4): an unsent call charges 0, a sent call that fails unforeseen charges 3, refusals charge 0.
- Engine fuzz, on each route: 1500 with about 20% cancelled, 800 with none, 1500 all cancelled: 0 problems (cancel leak closed).
- Oracle: kernel 711/751 units, 0 differences in 192 fields; render 958/932, only brightwater-labs funding_total in epoch 1 unread.
- Batches, both routes: no over-budget moment in the budget table; 60 faulty batches clean. At budget 960: kernel spent 711, render 958, both 93/93 valued fields; with research failing 85 (the other 8 need research-only pages).
- SIGKILL, 100 per route: 0 problems; 102 / 188 builds cut off; billed at most counted (9412/9608, 7226/7329).
- Also passed: corroboration and investor typing, 40 header and kind checks, investor names over 200,000 sentences, 27 batch request rows, 10 identical POSTs giving one batch, upgrades and damaged exports.
- Short kernel probes: N1 patterns at 24 and 30 units, N2 waiter served at 1.06 s, N3 exit 70 on failed BEGIN and COMMIT, no session lost after 300 cancel rounds, evicted-read settles right.
- C-14: a surrogate token, token user_id, user id or batch id gives 422, changes nothing, and the journal reopens (accepted control for each); the service's own export with a surrogate email and display_name imports.
- 133893c: the new test's body, run without pytest, fails on e7f26c8 (kkn-n) and passes on R. Gateway stress, 1500 per row, 0 broken invariants; a later page rendered after an earlier one went unread: all loads succeed 16 (e7f26c8) to 0, mixed failures 38 to 19. In the second stress: 0 without rejected text, 74 with rejected text common (74 at e7f26c8, 70 at 4d8a0d1). With renders succeeding, runs leaving a page unread with 3 or more units free fell 47 to 0 and 75 to 0; with 1 or more free, 72 to 54 and 461 to 428.

### Known gaps for the final report
- S2-022 on the kernel route: NOT MET, named exception K-B07K (C-15). The 3-blind-read cap is unchanged. Measured at 001aa22, not R: 4 of 5 pages read in the fake case; lifting the cap costs 711/751 to 914/914 units with the same 192/192.
- K-S2B (C-12): an export holding an over-budget batch is refused with 422 (rerun at R); the journal's load-and-log is from reading. No run reached that state through the service's own operation.
- K-E2B (C-13): not timed by this seat. It is a breach only under the condition in C-13.
- P4-03: accepted limit; not rerun at R.
- C-07 (b): a later kernel read can still pass an earlier unread page (96 of 1500 without rejected text, 134 with mixed failures). The remaining later renders appeared only in mixes with rejected text; the seeds were not classified one by one.
- rate_limit rows and the 200-build burst over 10 s: not measured by this seat, so not graded here. B-09 excludes only the 429 waits.

### Not run at R
A kill during a READY dossier's refresh (S4-084), P4-03, and the long-unnamed repro (K-B07K).

### Shared machine
This seat posted "supervisor runs done" at about 01:38. Its last stress pass probably overlapped the editor's heavy runs from 01:37, and a few checks lasting seconds ran after the post.
