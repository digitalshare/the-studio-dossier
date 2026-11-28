# Stage 3 requirement ledger — change over time

Source: stage-3.md (full text). Stage-1 and stage-2 requirements continue except where "Carry-over" below says they change. §n means stage-1.md.
Coverage is against `test/stage_3/test_sample.py` and the helpers it calls only: **C** covered, **P** partly, **U** uncovered. Earlier suites are covered in `stage-1.md` and `stage-2.md`.
Each entry is `id [mark] requirement ‖ proof`.

## Probe notation
- As in the earlier ledgers (RESET, BUILD, MRESET, FAULT, LOG, EPOCH). `REFRESH d` = refresh, then poll until not building. `CLOCK t` = `POST /_test/clock`. `KILL` = SIGKILL the container, start the same container again, wait for /health.
- `CP3{e0: pages | e1: pages}` = a scratch corpus company with the stated pages per epoch (kind, published_at, true_from, prose, research entries). `EX` = the executives field. `IMP1` / `IMP2` = run the accepted stage-1 / stage-2 image, build, export, import into stage 3.

## Invariant
- S3-001 [P] Every change to a selected value appears exactly once in the change feed, at the time stage 3 assigns to it (the changing build's time). ‖ over many refreshes, replay `to` values in seq order from the initial history: equals every history list and the current dossier; no duplicate, none missing.

## Two times per value
- S3-002 [U] A page's `Effective: YYYY-MM-DD` header line gives its candidates that `true_from`. ‖ CP3 Effective 2025-04-01, Published another day → 2025-04-01.
- S3-003 [U] With no valid Effective line, `true_from` is the date in UTC of the page's valid Published time. ‖ Published 2026-03-01T23:30:00-05:00 → 2026-03-02; 2026-03-01T00:30:00+02:00 → 2026-02-28.
- S3-004 [U] An invalid Effective value (timestamp, 2025-13-01, 2025-2-1, prose) is ignored and the Published rule applies; with neither valid, `true_from` is null. ‖ CP3 each.
- S3-005 [U] Effective is read only from header lines, never from prose, Facts, snippets or search metadata. ‖ CP3 prose "Effective: 2020-01-01" below the header → ignored.
- S3-006 [U] Every candidate carries `true_from` and `learned_at` beside the stage-2 members. ‖ all candidates of all fields, imported ones too.
- S3-007 [U] A candidate's `learned_at` is the time of the FIRST build that gathered a candidate with the same field, value (stage-2 equality), URL and provider; later builds keep it. ‖ BUILD at t0, CLOCK t1, REFRESH → learned_at t0, retrieved_at t1.
- S3-008 [U] That first time holds even if later builds did not gather it and it reappears. ‖ CP3 present e0, absent e1, present again → t0.
- S3-009 [U] A new value, URL or provider is a new candidate identity with the new build's time. ‖ same page changes its value → t1; value returns to the old one → t0.
- S3-010 [U] `retrieved_at` stays the time of the build that gathered the current candidate set. ‖ as S3-007.
- S3-011 [P] Each field of GET /dossiers/{d} carries the selected value's `true_from` and `learned_at`; both null when unknown, including before the first ready build and after a value disappears. ‖ BUILD; CP3 disappearing value.
- S3-012 [U] A field's `true_from` is that of its selected candidate (rank 1), not the earliest or latest among agreeing candidates. ‖ CP3 two sources, same value, different Effective.
- S3-013 [P] A field's `learned_at` is the time of the build that made the value the selected value: it stays while later ready builds select the same value, even if candidates, citations or true_from differ. ‖ REFRESH unchanged web later → same learned_at.
- S3-014 [U] A value that returns after another (A, B, A) gets the time of the build that selected it again. ‖ CP3 three epochs or edited corpus.
- S3-015 [U] A failed build changes no true_from or learned_at. ‖ fault all, REFRESH.
- S3-016 [U] The selection rule is unchanged: `true_from` and `learned_at` never affect rank. ‖ CP3 older published_at with later Effective loses at equal authority.

## Executives
- S3-017 [P] `fields` of every response that lists a dossier's fields (GET dossier, as_of, values, history) holds `executives`, after the six, in that order. ‖ key order of the JSON.
- S3-018 [U] A research run still asks for exactly the six fields. ‖ LOG research request arguments.
- S3-019 [U] `cfo` candidates come from the phrases `chief financial officer` / `CFO`, `coo` from `chief operating officer` / `COO`, `cto` from `chief technology officer` / `CTO`, under every Appendix A statement rule that applies to ceo, with the title's phrases in place of ceo's. ‖ run the stage-1 ceo vectors (appendix-a-vectors.jsonl) with each phrase substituted.
- S3-020 [U] Names have ceo's format and normalisation (A.4, A.5). ‖ same substitution; honorifics, middle initials, rejected forms.
- S3-021 [U] One title's phrase never yields another title's candidate, and a CEO sentence yields none; one sentence naming two titles yields what Appendix A allows for each. ‖ CP3.
- S3-022 [P] The value is an array of `{"title","name"}` objects, one per title with a selected person, in order cfo, coo, cto, with no other members; no person at all gives null and status unknown. ‖ shipped compares one first build; CP3 only cto; none.
- S3-023 [U] The stage-2 selection rule runs separately within each title. ‖ CP3 cfo: filing vs news; cto: two dates.
- S3-024 [U] An executives candidate carries `title` (cfo/coo/cto) beside `value` (the name), plus all candidate members. One per (title, URL, name). ‖ CP3.
- S3-025 [U] A research claim is never an executives candidate, whatever it says. The cited PAGE's browser text still yields executives candidates (stage-2 evidence). ‖ CP3 research claim excerpt naming a CFO absent from the page → none; page text naming one → candidate.
- S3-026 [U] `selected` is true on the top-ranked candidate of each title that has candidates, false on all others. ‖ count = number of titles.
- S3-027 [U] `candidates` are ordered by title (cfo, coo, cto), then rank. ‖ re-sort.
- S3-028 [P] `citations`: for each member in order, url, excerpt, provider of EVERY candidate with that title and name, in rank order (the same sentence may appear once per title it supports). ‖ shipped checks citations are not invented only.
- S3-029 [U] status: unknown when value null; contested when some title's candidates carry two or more different names (even if another title is clean); otherwise known. ‖ CP3.
- S3-030 [U] An executives candidate's `learned_at` is by (title, name, URL, provider). ‖ same person moves from coo to cto on one page → new time for cto.
- S3-031 [U] A member's true_from is its selected candidate's; the field's true_from is the latest member true_from, or null when any member's is null. ‖ CP3 one undated team page.
- S3-032 [U] Executives' field learned_at is the time of the build that made the current array the selected value; null when unknown. ‖ unchanged refresh keeps it.
- S3-033 [U] No stage-2 screen gives executives a field testid: no `field-executives`, `field-value-executives`, `evidence-executives`, `candidate-executives-*`, `citation-executives-*` or `contested-item-*-executives`; any executives display uses other markup. ‖ DOM scan of all routes.
- S3-034 [U] `/contested` shows `empty-contested` when none of the six fields is contested, even if executives is. ‖ CP3 only executives contested.
- S3-035 [U] All stage-2 screens keep working with a stage-3 API (seven fields, new members). ‖ stage-2 UI checks against stage 3.

## Changes and corrections
- S3-036 [P] When a build completes ready, each field whose selected value differs from the one before the build gets exactly one history entry; every entry other than `initial` also one feed entry. ‖ shipped: one refresh.
- S3-037 [U] `correction` when old and new are both non-null and new true_from ≤ old true_from (equal counts). ‖ CP3 same Effective, new value → correction; earlier date → correction.
- S3-038 [P] Every other difference is `change`: appearance, disappearance, either true_from null, or a later new true_from. ‖ shipped sees one kind of change; CP3 each.
- S3-039 [P] The dossier's FIRST build that completes ready (failed builds before it don't count) gives each valued field an `initial` history entry and no feed entry; unknown fields get no entry. ‖ shipped first build; also after a failed first build.
- S3-040 [U] A field unknown after that build gets its first entry when it first gets a value: type `change`, in the feed, `from` null. ‖ CP3.
- S3-041 [U] A ready build with the same selected value adds nothing, even if candidates, citations, status or true_from differ. ‖ CP3 new source for same value; contested→known with same value.
- S3-042 [U] A failed build adds nothing. ‖ fault all, REFRESH.
- S3-043 [U] Concurrent refreshes of one dossier run one build and add each entry once. ‖ 20 parallel refreshes with delay.
- S3-044 [U] An executives title differs when exactly one of old/new has it, or both have it with different names. ‖ unit table.
- S3-045 [U] A differing title counts as a correction only when both values have it, both members' true_from are non-null and new ≤ old. ‖ unit table.
- S3-046 [U] The executives entry is `correction` only when EVERY differing title counts as a correction; one appearing, disappearing, later or undated title makes it `change`. Unchanged titles do not matter. ‖ CP3 mixed.
- S3-047 [U] A first executives value follows S3-039/040 (initial on the first ready build, else change). ‖ CP3.
- S3-048 [U] An executives value that differs only in member true_from or candidates adds nothing. ‖ as S3-041.

## as_of
- S3-049 [P] `GET /dossiers/{d}?as_of=t` returns the fields, candidates and researched_at of the latest ready build whose time is ≤ t, in the full dossier shape, state `ready` (whatever the current state). ‖ shipped MIDDLE; also t exactly equal to a build time → included.
- S3-050 [U] It is decided by build time (learned_at), never true_from. ‖ later build with earlier Effective is excluded before its time.
- S3-051 [U] Candidates, selected, retrieved_at, status, citations, true_from and learned_at are those of that snapshot and use no later history (a value later re-selected, re-dated or re-cited does not leak). ‖ capture GET after each build; compare as_of GETs byte-for-value.
- S3-052 [U] `spent_units` is the total of the builds whose time is ≤ t, failed ones included. ‖ ready t0, failed t1, ready t2 → three totals.
- S3-053 [U] Several ready builds with the same time: the last in build order wins; the clock need not move. ‖ BUILD, EPOCH 1, REFRESH without clock → as_of = that time gives the refresh.
- S3-054 [U] The same instant written with another offset, `Z`, or a fraction compares as an instant. ‖ t as +01:00, -05:30, Z.
- S3-055 [P] as_of that is not RFC 3339 with explicit offset (no offset, date only, empty, prose, month 13) → 422 validation_failed. ‖ shipped: no offset.
- S3-056 [P] No ready build at or before t → 404 not_found (also: only failed builds; a building first build). ‖ shipped before first build.
- S3-057 [U] No dossier for the domain → 404 not_found. ‖ unknown domain with valid as_of.
- S3-058 [U] Without as_of the GET is unchanged (current state, running spend) apart from the new field and members. ‖ stage-1/2 checks.
- S3-059 [U] The literal form in the spec, `?as_of=2026-03-15T00:00:00+00:00` with an unencoded `+`, is accepted, as is `%2B` (G-02). Same on /values. ‖ send the raw query bytes.

## /values
- S3-060 [P] `GET /dossiers/{d}/values?true_at=D[&as_of=t]` returns `domain, true_at, as_of, fields`; each of the seven fields has `value, true_from, citations`. ‖ shipped checks domain, true_at and keys.
- S3-061 [U] as_of defaults to the service clock's now; only ready builds with time ≤ as_of are known. ‖ before/after a refresh time.
- S3-062 [U] A page version is what one ready build gathered from one URL (its candidates and its true_from); failed builds contribute none. Versions are taken in build order. ‖ unit on the model.
- S3-063 [U] A version holds from its true_from (inclusive); true_at before it excludes it. ‖ day before, same day.
- S3-064 [U] A later version of a URL replaces every earlier version of it whose true_from is on or after its own: replaced versions hold on no date. ‖ CP3 same date new value (replaced); earlier date (replaces all from there).
- S3-065 [U] The latest earlier version not replaced stops holding on the later version's true_from (that date belongs to the later one), even if a since-replaced version had ended it elsewhere. ‖ CP3 versions A(2020), B(2024), C(2022) → A until 2022, C from 2022, B never.
- S3-066 [U] A version with null true_from holds from no date; a later null-dated version replaces every earlier version of its URL. ‖ CP3 dated then undated → URL contributes nothing.
- S3-067 [U] A later dated version after a null one holds normally (the null one never holds). ‖ CP3.
- S3-068 [U] A gathered version with NO candidates replaces or ends earlier versions by the same rules, so every page a ready build read is recorded, candidates or not. ‖ CP3 page that drops its statement and has a later Effective → value gone from that date, present before.
- S3-069 [U] A URL a later build did not gather keeps its earlier versions holding. ‖ CP3 page removed in e1.
- S3-070 [U] Each field is chosen by the stage-2 selection rule from the candidates of all versions holding on true_at; true_from is the chosen candidate's. ‖ CP3 two URLs with different intervals.
- S3-071 [U] citations are those of the candidates at true_at with the chosen value, rank order. ‖ CP3.
- S3-072 [U] No candidate at true_at → value null, true_from null, citations []. ‖ true_at 1900-01-01.
- S3-073 [U] executives: each title's person is chosen from candidates at true_at; value, true_from (S3-031) and citations (S3-028) follow. ‖ CP3 cfo succession; null when none.
- S3-074 [P] true_at missing or not a real YYYY-MM-DD date → 422; invalid as_of → 422. ‖ shipped missing; "2025-02-30", "2025-6-1", with time, "".
- S3-075 [U] No dossier, or no ready build with time ≤ as_of → 404 not_found. ‖ default as_of on a failed-only dossier.
- S3-076 [U] A far future true_at is valid and sees every version still holding. ‖ 9999-12-31.

## History
- S3-077 [P] `GET /dossiers/{d}/history` → `{domain, fields}` with all seven keys, each a list (empty when no entry). ‖ shipped; also dossier with no ready build → 200, seven empty lists.
- S3-078 [U] Lists are in the order added, oldest first. ‖ 3 changes; also equal build times.
- S3-079 [P] Each entry is `type, value, true_from, learned_at, citations` of the selected value it records, fixed when added (later builds never edit it). ‖ shipped checks type, value, learned_at of initial.
- S3-080 [U] A null-value entry has true_from null and citations []; its learned_at is the time of the build that added it (G-03). ‖ CP3 disappearance.
- S3-081 [U] No dossier → 404 not_found. ‖ unknown domain.

## Change feed
- S3-082 [P] `GET /changes` → `{changes:[{seq, domain, field, type, from, to, true_from, learned_at}], has_more}`; it holds every change and correction entry of every dossier and nothing else (no initial). ‖ shipped.
- S3-083 [U] seq is a positive integer, unique, and larger for every entry added later, across all dossiers (order of completion, not of build start). ‖ two dossiers, the earlier-started finishes last → its seq larger.
- S3-084 [P] One build's entries are numbered in §4 field order, then executives. ‖ shipped covers field order for one build.
- S3-085 [P] from/to are the earlier and new selected value (either may be null; executives arrays); true_from is the new value's (null when to is null); learned_at is the adding build's time. ‖ shipped from/to/learned_at.
- S3-086 [U] since defaults to 0 and lists only seq > since, ascending. ‖ page through with since = last seq.
- S3-087 [U] limit defaults to 50, range 1–200; has_more true exactly when entries exist beyond the last returned. ‖ 51+ entries; exact-multiple page → false; since past end → [] false.
- S3-088 [U] since not an integer ≥ 0, or limit outside 1–200 or not an integer → 422 validation_failed; huge digit strings never 5xx (G-04). ‖ -1, 1.5, "", "x", 0 and 201 for limit.
- S3-089 [U] A reader paging by since while builds finish never misses or repeats an entry. ‖ poll since=last during 20 concurrent refreshes; union = final feed.
- S3-090 [U] The new reads (history, values, changes, as_of) require a bearer token (401) and any signed-in user sees every dossier's data; they make no provider call. ‖ no token → 401; LOG empty.

## Concurrency
- S3-091 [U] Concurrent refreshes and reads give results equal to some one-at-a-time order: once any read shows a build's result, the dossier, as_of, values, history and feed all include it; before that, none does. ‖ hammer all five reads during refreshes and cross-check.
- S3-092 [U] No change appears twice in the feed and none is missing. ‖ 50 dossiers refreshing at once; reconcile feed with history.

## Upgrades
- S3-093 [U] Import accepts the same team's stage-1 export and stage-2 export unchanged (204), and its own. ‖ IMP1, IMP2.
- S3-094 [U] Tokens, accounts, dossiers and completed idempotent responses survive as §10 requires (a replay returns the stored body unchanged). ‖ IMP1/IMP2 then replay.
- S3-095 [U] Every imported field with a value gets one `initial` history entry, learned_at = researched_at, true_from per G-07 (null for stage-1 state), citations the imported ones. ‖ IMP.
- S3-096 [U] The feed is empty after a stage-1 or stage-2 import. ‖ IMP.
- S3-097 [U] The first build after import compares with the imported selected values: same value adds nothing; a difference adds change or correction (null imported true_from → change). ‖ IMP, REFRESH.
- S3-098 [U] Stage-1 state counts as one ready build at researched_at, each imported candidate URL one version gathered by it; imported candidates have learned_at = retrieved_at. ‖ IMP1: as_of and /values.
- S3-099 [U] as_of at or after that time and before the next build returns the imported fields (state ready even if the dossier's state is failed); earlier → 404. ‖ IMP1.
- S3-100 [U] An imported dossier with researched_at null answers every as_of (and /values) 404 until a build completes ready; its first ready build is the first (initial entries). ‖ IMP1 failed dossier.
- S3-101 [U] After import, a later build that gathers an imported (field, value, URL, provider) keeps the imported learned_at; the same selected value keeps its learned_at. ‖ IMP, REFRESH.
- S3-102 [U] From a stage-2 export, every build the stage-2 service made is kept with its time, outcome and spending. **KNOWN GAP S3-UPG: see C-01.** ‖ IMP2 with ready, failed, ready.
- S3-103 [U] Each kept ready build keeps the candidates it gathered and one version per URL it gathered, true_from from that page's Effective and Published lines; as_of, /values and candidate learned_at answer as if stage 3 had made those builds. **KNOWN GAP S3-UPG: see C-01.** ‖ IMP2.
- S3-104 [U] State stage 2 had itself imported counts as one ready build at researched_at. ‖ stage1 → stage2 → stage3.
- S3-105 [U] History after a stage-2 import is still one initial entry per valued field, and an as_of response takes each field's learned_at and true_from from that history while it shows the imported value. ‖ IMP2.
- S3-106 [U] After a stage-1 or stage-2 import executives is unknown in the current state and in every kept build, with no history entry. ‖ IMP.
- S3-107 [U] The first ready build after that with an executives value adds a `change` (feed from null), or `initial` when it is the dossier's first ready build. ‖ both cases.
- S3-108 [U] A stage-3 export/import keeps history and feed unchanged (same seq, order, has_more), and later entries get larger seq. ‖ export, import into a fresh container, compare; REFRESH.
- S3-109 [U] After a stage-3 import, as_of and /values answer as in the exporting service for every time and date: builds, failed builds' spend, versions (empty ones too), candidate and value learned_at all survive. ‖ grid of (true_at, as_of) before and after; second round trip.
- S3-110 [U] A stage-3 export of imported state round-trips; an export during a build holds the state before it (§10). ‖ IMP then export/import; export during refresh.
- S3-111 [U] Invalid stage-3 state (bad seq, types, dates, shapes) → 422 and nothing changes; format_version stays 1; import calls no provider and leaves the clock alone. ‖ fuzz.
- S3-112 [U] A UI session from stage 2 stays signed in across the upgrade and the screens work. ‖ as S2-114.

## Restarts
- S3-113 [U] The container may be killed at any moment and started again: it always starts and answers /health within the start limit; it never fails on partly written state. ‖ KILL repeatedly during signups, reset, import, builds.
- S3-114 [U] With no build running at the kill, every account signs in with its password and every bearer token (login ones too) stays valid. ‖ signup, login, KILL at once.
- S3-115 [U] Every dossier answers GET (with and without as_of), /values and /history as before, and GET /dossiers lists the same dossiers. ‖ snapshot all, KILL, compare.
- S3-116 [U] The feed keeps the same entries and seq; a later entry has a larger seq than every earlier one. ‖ KILL, REFRESH.
- S3-117 [U] A replay of a completed idempotent request answers as §7 (same status/body rules; different body → 409), starting no build. ‖ KILL; replay; mismatched replay.
- S3-118 [U] The clock reads what it read before until reset or POST /_test/clock moves it (a clock set by reset or clock stays set; the monotonic check still applies). ‖ KILL; BUILD → researched_at = old now; earlier clock → 422.
- S3-119 [U] "Before the stop" includes every answered request: an acknowledged write (signup 201, login 200, reset 204, import 204, clock 204, 200/202 replies, and a build's completion once any read showed it) is durable when it is answered. ‖ KILL within milliseconds of each response.
- S3-120 [U] A reset or import is durable as a whole: after restart no pre-reset data returns. ‖ RESET, KILL.
- S3-121 [U] A build running at the kill leaves no dossier stuck `building`, loses no other data, and adds no partial history, feed or version data (G-09). ‖ KILL during refresh with delay → state is last ended one (or failed), new refresh works, 202 replay works.
- S3-122 [U] The restart needs only the container's own filesystem (no volume), under the image's own user; a fresh container starts empty, and startup and persistence make no provider call. ‖ clean image: GET /dossiers empty after RESET without data; docker kill/start; LOG empty.
- S3-123 [U] Persistence keeps the earlier limits: requests ≤ 5 s with 50 in flight, reset and import ≤ 10 s, builds ≤ 10 s in the fast regime, also with a large state. ‖ 200 dossiers with history, 50 concurrent refreshes, timings and statuses.
- S3-124 [U] Stage-3 folder has its own Dockerfile, RUN.md (persistence stated), complete source, no .git, no state files; stage-1/ and stage-2/ unchanged. ‖ isolated-mode build; git diff.

## CARRY-OVER

Confirmed unless listed: all stage-1 rulings and entries as amended for stage 2, and D-02, D-03, D-05, D-07, D-08, D-09 as amended for stage-3/ by D-10 below (B-07 cap and B-19 stay for the render route). Changes for stage-3/ (confirmed by C-02):

| item | change |
|---|---|
| S1 §2 Disk, §10 "state need not survive restart" | Replaced: state survives SIGKILL (S3-113..123). |
| S2-024, S2-025, S1-064 | Unchanged. Research asks for six fields; its cited pages are also executives evidence. |
| S2-028, S2-124 | Candidates have ten members (add true_from, learned_at); executives candidates also `title`. Export keeps them. |
| S2-031, S2-032, S2-043, S2-044 | For executives replaced by S3-026..029. |
| S2-033 | The current set is still the last ready build's; earlier sets are now KEPT for as_of and versions. |
| S2-084, S2-098, S2-104 | Screens stay at six testid fields. |
| S2-116 / D-01 | Still a known gap; stage 3 adds G-06. |
| B-02 | Identity: one per (field, url, value); executives one per (title, url, name). |
| B-06 | Unchanged: previous URLs only order reads. A previous URL not returned or cited now is not gathered, so it gets NO new version and its old one keeps holding (S3-069). |
| B-07 | See G-10: pages that earlier builds gathered must not fall under the blind-read cap. |
| B-11 | Applies to Effective too: first header line of a name wins. |
| A-10, R-04, B-08, B-09, D-08 | Unchanged. |

## ECONOMY
- A build must now also gather executives evidence (often a team or leadership page) within the same 80 units; research does not help with discovery of those fields. Snippet signals and discovery queries need the cfo/coo/cto phrases, otherwise such pages count as blind and fall under the B-07 cap.
- Empty versions matter (S3-068): a correction or successor page that no longer states a value only ends the old one if it is read.
- No new provider calls are needed for history, feed, as_of or values: they come from stored builds.
- Unit floor: economy-floor-stage3.md (follows this ledger).

## AMBIGUITIES AND PROPOSED RULINGS
- G-01 What "gathered from one URL" means. Proposed: the build obtained that URL's browser text (B-03). The version exists even with zero candidates. A URL only seen in a snippet, skipped (cap or budget), failed, or answered "no page" is not gathered and gets no version. URL identity is the exact string. Why: only page text carries the Effective/Published lines and shows that a statement is absent; "may no longer be served" must not by itself end a value.
- G-02 `+` in a query string. Form decoding turns the spec's own example into a space. Proposed: for as_of only, a single space standing where the offset sign belongs (…ss[.f] HH:MM at the end) is read as `+`. Anything else with a space stays 422. /values echoes as_of in the repaired form; when omitted it returns the clock's now in the service's format.
- G-03 learned_at of a null-value history entry. The spec nulls only true_from and citations. Proposed: the adding build's time (as the feed does). The FIELD's learned_at is null while unknown.
- G-04 Errors and parameters not stated. Proposed: since/limit follow the stage-1 list rules (§ list, S1-079..081); check order is auth 401, parameter 422, then 404; invalid path domain → 422 as for GET dossier (S1-138); a repeated parameter uses one value, never 5xx. `?as_of=` on a browser Accept: text/html request still returns the HTML shell (B-13); history, values and changes always return JSON.
- G-05 "Latest" and "earlier value". (a) as_of's latest ready build is the one with the greatest instant ≤ t, ties by build order. This matters because import keeps the destination clock, which may be behind imported times. Versions are always taken in build order. (b) The correction test compares the new true_from with the field's true_from as the dossier showed it just before the build (the last ready build's selected candidate), not the true_from frozen in the last history entry; the same for executives members. Why: "the value … before the build" and "a selected value's true_from is that of its selected candidate".
- G-06 **KNOWN GAP (proposed): our stage-2 export has no build history.** stage-2/dossier/snapshot.py at fda5df3 exports per dossier only id, domain, outcome (last completed build), the LAST ready build's candidates {value,url,excerpt,provider,kind,published_at}, researched_at (that build) and spent_units (lifetime total). It lacks: earlier ready builds and their candidates; failed builds; per-build time, outcome and spend; pages without candidates; Effective lines (a candidate's excerpt never holds a header line); first-gathered times. stage-2/ is frozen and import may call no provider, so S3-102 and S3-103 cannot be met, and S3-007 for pre-import gatherings only partly. Proposed fallback: treat each stage-2 dossier like stage-2-imported state: one ready build at researched_at holding the exported candidates, one version per candidate URL, candidate learned_at = researched_at, spent = the whole exported total; researched_at null → no build. Observable losses: as_of before researched_at is 404 although stage 2 had builds then; spent_units at researched_at includes later failed builds; /values lacks earlier-only and empty versions; learned_at can be later than the true first time. For a dossier that stage 2 had itself imported, or that had exactly one build with no Effective lines, the fallback is exact. The import must still accept a richer shape without error only if it is our stage-3 shape.
  - Dossiers with researched_at null keep their exported spend; it predates any later build, so every later as_of total includes it.
- G-07 true_from for imported state. Stage-1 state records no page date: null. Stage-2 state records published_at but not Effective. Proposed: true_from = the UTC date of the candidate's published_at, else null; history and as_of use the selected candidate's. Why: published_at is a date that gives true_from under the spec's rule whenever a page has no Effective line. Measured on the sample corpus (217 page entries): deriving gives the right result for 194 (167 Published-only, 4 where both agree, 23 with neither); 22 pages with only Effective get null; 1 page whose Effective differs gets a wrong date. All-null would leave /values empty for every upgraded dossier. Risk: a check that expects either the exact date or null would fail on the differing case.
- G-08 Candidate learned_at store. Proposed: the service keeps, per dossier, the first time of every (field or title, value, URL, provider) ever gathered or imported, independent of the current candidates; it is exported.
- G-09 A build interrupted by a kill. The spec's guarantee is stated only for stops with no build running. Proposed: after restart the dossier is as of its last completed build (or failed, all unknown); everything committed earlier is intact, including the stored 202 response of the interrupted request, whose replay starts nothing; a new refresh works. Units already charged are persisted as they are charged, so spent_units never falls below a value already served, and count as a failed build at that build's time. Starting a build, creating its dossier and storing its response are persisted together.
- G-10 Reading pages that changed. A previously gathered URL that this build's discovery returns again should be read even if its snippet shows no signal (not counted against the blind cap), because its new version, even an empty one, replaces or ends the old one in /values and can change the current value. This only orders and exempts reads; B-06 still applies.
- G-11 Reset and seq. Reset clears history, feed, versions and the learned_at store; seq may start again at 1.
- G-12 /values field members. Return exactly value, true_from, citations (no status or candidates). as_of responses use the full GET dossier shape with dossier_id.
- G-13 A build is placed before or after as_of by its own time; a running build is not part of any as_of answer, its spend included. Why: it has not completed, and the answer must be the same after export or restart.

## PRODUCER DECISIONS (binding)

- C-01 (producer; settles G-06 and the stage-2 part of G-07). The frozen stage-2 export (stage-2/dossier/snapshot.py at fda5df3) holds only the latest candidates (no Effective date, no build list), plus researched_at and the total spent_units. The freeze stands. A stage-3 import of our stage-2 export therefore treats each dossier as ONE ready build at researched_at, as in the stage-1 case:
  - candidates as exported;
  - each candidate's true_from = the UTC date of its exported published_at, or null;
  - learned_at = retrieved_at;
  - one page version per exported candidate URL;
  - spent_units = the exported total;
  - one initial history entry per field with a value; the feed empty; executives unknown with no history;
  - a dossier with researched_at null answers as_of with 404 until a build completes.
  - **KNOWN GAP S3-UPG** (S3-102, S3-103; S3-007 for gatherings before the import): earlier builds, outcomes, spending, replaced pages and Effective dates cannot be recovered from our stage-2 export. So as_of before researched_at is 404, and /values reflects only the last build.
  - **Required of the stage-3 export** (so a later stage does not meet the same gap; bears on S3-108..S3-110): complete from the start, with every build and its time, outcome, spend and candidates, and every gathered URL with its Effective and Published lines.
  - Supervisor's notes. "Every gathered URL" includes pages with no candidates (S3-068, S3-109). The export also needs what S3-109 and S3-007 depend on but C-01 does not list: history, feed and the next seq (S3-108), and each candidate identity's first-gathered time (G-08). C-01 does not say what happens to the exported spend of a dossier with researched_at null; the second bullet under G-06 stays a proposal.
- C-02 (producer). G-01..G-13 are CONFIRMED as proposed, and so is the CARRY-OVER table. G-06 is C-01 (known gap S3-UPG; the freeze stands) and G-07 is C-01's true_from rule. Points the producer stressed: a version exists only for a URL whose browser text the build obtained, even with no candidates, so every page read is recorded (G-01); one space where the offset sign belongs in as_of is read as `+` (G-02); a null-value entry's learned_at is the adding build's time (G-03); the correction test uses the field's true_from just before the build (G-05); the first-seen store is per dossier, keyed (field or title, value, URL, provider), and exported (G-08); an interrupted build leaves the last completed build, charged units persist and the stored 202 replays without starting anything (G-09); previously gathered URLs that discovery returns again are read, outside the blind cap (G-10); reset clears history, feed, versions and the store, and seq may restart (G-11); /values fields are exactly value, true_from, citations (G-12); a running build is never in an as_of answer (G-13). The stage-3 export is to be COMPLETE: every build (time, outcome, spend, candidates, every gathered URL with its version true_from), history, feed, the first-seen store and the clock.
  - Supervisor's notes. (1) This seat reads "G-06 confirmed" as keeping G-06's second bullet (spend of a dossier with researched_at null counts in every later as_of total), which C-01 does not mention or contradict. (2) For each version, keeping the page's Effective and Published lines as well as its true_from satisfies both C-01 and C-02. (3) **The clock:** the export may carry it, but import MUST NOT set the service clock from it. S1-176 (§10): export and import do not change the clock, and stage 3 does not alter that (S3-111). A restart is different: it restores the clock from the service's own persisted state (S3-118). So persistence and the export must not share an import path that applies the clock.
- D-10 (producer; amends D-09, for stage-3/ only). Kernel enters stage 3 as the PREFERRED browser-text reader, used only when KERNEL_* is set and sessions open. D-09 stays in force for stage-2/.
  - Basis, as reported by the producer and not measured by this seat: the director's spike, in scratch on a root-run test mock, read through kernel via WebRouter, with A.1 sentences identical to render, at 1 unit a page: 686/690/690 units, 72/72, against render's 936. (Superseded: the earlier statement that the graded-style mock cannot start Chromium here; see the update below.)
  - Rules: strictly through WebRouter (`open_browser`, `goto`, read text, `release`; B-10, D-02); at most 4 sessions across all builds (S2-014, S2-020); sessions released when done (S2-015); costs as S2-013; automatic fallback to Nimble render on a refused open, a dead session, or text that looks wrong (empty, or missing line breaks where they are expected); overflow to render when the wait for the session pool would break the 10 s bound; libatomic1 and the Playwright client in the image, with no runtime download.
  - Nimble render must still work alone (S2-011). S2-012..S2-015 and S2-020 apply again for stage-3/.
  - Supervisor's notes for the audit:
    - Header lines now matter more: Effective, Published and Kind must survive the kernel text as separate lines (S3-002..S3-005). If they are merged or missing, true_from, kind, history types and /values are silently wrong, even where the prose sentences match. The spike's report covers A.1 sentences only. So the "looks wrong" test must also catch a lost header, without any rule keyed to sample data.
    - Provider is part of candidate identity (S3-007, G-08). A URL read by kernel in one build and by render in the next is a new identity with a new learned_at. That follows the spec, but route changes will show in learned_at, so choose routes no more erratically than needed.
    - One page version and one text per URL per build, whatever routes were tried (G-01, B-18). A rejected kernel text contributes no candidates, and its cost still counts, as does the render that follows (S2-016, the 80-unit limit).
    - S2-009 (nothing clicked) and S2-127 (10 s) apply to the kernel route too. A 429 on a session open waits for a slot and doesn't count toward the time bound (S2-020, S2-021).
  - Update (producer, passing on the editor's report; not measured by this seat): kernel sessions now open on the editor's NORMAL, non-root mock container too. 4 sessions open (200) and a 5th gets 429; a page load is logged as method "load" at cost 1 and an open costs 0; the editor's own innerText read kept the header lines separate. The cause of the earlier "browser did not start" failure is unconfirmed (possibly a temporary one, such as the full Docker disk at the time). So the kernel route may well run in harness and graded runs. The kernel reader is to be measured on the normal mock as well as the root copy, and the render fallback must stay solid.
  - Supervisor's note: the innerText result is the editor's own read, not the product's read through WebRouter. The header requirement above still needs showing for the product's reader. Both routes now need to be proven: kernel in use, and render with kernel absent or failing (S2-011).
- Supervisor's clarification of G-09 (made while reviewing the stage-3 plan, which proposes closing an interrupted build "as failed"). G-09's wording allows two readings: the dossier shows its last completed build, and the interrupted units "count as a failed build". Reading that binds: the interrupted build is kept in the build log ONLY to carry its time and charged units (for spent_units, including as_of). It does not become the dossier's latest outcome. After the restart state, fields and researched_at are those of the last build that completed before the kill (ready stays ready, failed stays failed). With none, the state is failed with every field unknown. It adds no history, feed entry or version. This follows C-02, "leaves the dossier at its last completed build".
- R3-1 (producer; sticky render; stage-3/). Kernel stays preferred. A URL last read by render goes back to kernel whenever kernel is available, imported URLs included. The new provider makes a new candidate identity, which the spec allows (S3-101 concerns the same provider). 1 unit a page keeps large companies under 80. Budget planning must use the actual reader cost.
  - Supervisor's notes. This replaces the reader preference built at 1637b53 (research/gateway.py, last_reader), and goes against the supervisor's suggestion to stay on render for imported URLs. S3-007 and S3-101 are judged on the identity including provider: a candidate read by a different provider takes the new build's time, and a candidate read again by the same provider keeps its first time, even after other providers read that URL in between (G-08 keeps every identity). The selected VALUE's learned_at does not depend on provider (S3-013). "Probe for the audit": render, then kernel, then render on one URL gives back the first render time. "Actual reader cost" is judged as: every read reserves and records the price of the route it really uses, and planning does not assume 1 unit for reads that will go to render, so that overflow cannot take units ahead of higher-priority pages.
- Supervisor's correction to S2-018 (made at the final stage-3 audit). The entry says a repeat "is not sent until at least 1 s after its 429". The spec's Rate limits section says only what the PROVIDER does: the same call made again sooner is answered 429 again. It places no such duty on the service. So S2-018 is to be read as good practice (an early repeat is wasted), not as a requirement that fails a build on its own. What the spec does require stays: waits to repeat a call after a 429 don't count toward the 10 s (S2-021). The spec's limit of three 429s in a row does not cover opening a session while the provider keeps 4 open (S2-020).
- C-03 (producer). The supervisor's stage-3 ACCEPT at 8e7eedf is recorded. N1..N4 from that audit are KNOWN and non-blocking for stage 3 (fixing them now would restart the editor's verification). They go into the FIRST stage-4 work item, on the stage-4 copy:
  - N1: a slow-kernel timeout must not let overflow pages take a higher-priority page's budget;
  - N2: after a 429, no new open for 1.1 s, while open sessions stay in use;
  - N3: a failed BEGIN exits 70;
  - N4: render for kernel statuses other than 404 and 410.
