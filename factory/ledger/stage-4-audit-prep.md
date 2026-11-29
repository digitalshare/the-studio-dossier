# Stage 4: preparation for the final whole-ledger audit

Owner: script-supervisor. Written before any final revision exists (HEAD 6d3282d).

## What the classes mean
- "Run" means a run **by this seat**, at an item revision (4d2b20a, f8a1a20, bdf5c99 or fde764d), using fake providers and fake kernel sessions, with stand-ins for Starlette and WebRouter. **No run by this seat has used the HTTP service, the mock web, Chromium or an image.** So not one S4 id is verified against the real service by this seat.
- The editor's and director's runs are not counted: this seat has seen only summaries of some. The editor's run list should say which ids each job covers.
- Nothing carries over by itself. Rework changes the code these runs saw, so the final audit repeats them on the named final revision.

## Partition of S4-001..S4-099 (checked: each id once)

| class | count |
|---|---|
| Open failures from item audits | 10 |
| Not verified by this seat at all (reading can't settle them) | 4 |
| Verified by reading only | 25 |
| Partly run; the rest by reading only | 17 |
| Run (as defined above), no open failure | 43 |

### Open failures
- S4-017: R2, R3 (f8a1a20): origin left pending; one held unit is not enough. C-07 not yet built.
- S4-022: R4 (f8a1a20, render): the held unit loses a page, so corroboration is wrong on the sample.
- S4-023: R4, as S4-022.
- S4-024: R4, as S4-022.
- S4-025: R4, as S4-022.
- S4-074: B1 of WI-4.2 (bdf5c99): a dropped domain search no longer falls back to Tavily (also S1-064).
- S4-081: B1 of WI-4.3 (fde764d): a whitespace host makes the journal unloadable.
- S4-083: B1 of WI-4.3, as S4-081.
- S4-095: B1 of WI-4.3: the service's own export is refused. A round trip with batches was also never run.
- S4-096: S1 of WI-4.3: next_batch_seq may collide with an imported batch.

### Not verified at all by this seat
- S4-054: screens never rendered by this seat.
- S4-068: no 50-build batch run or timed by this seat.
- S4-098: no load or limit run by this seat.
- S4-099: no image or isolated build; only 'earlier stage folders unchanged' was checked (git diff).

### Reading only (25)
S4-002, S4-004, S4-009, S4-010, S4-018, S4-034, S4-035, S4-036, S4-042, S4-046, S4-047, S4-048, S4-050, S4-053, S4-055, S4-057, S4-058, S4-060, S4-061, S4-062, S4-069, S4-070, S4-072, S4-078, S4-097.

### Partly run: the part still resting on reading
- S4-006: invalid Canonical values.
- S4-008: a lookalike alone not making an investor a member.
- S4-014: the hop count for a middle page.
- S4-028: equal build times.
- S4-029: stage-1/2 imports as gathered at researched_at.
- S4-032: a member leaving and rejoining.
- S4-041: one candidate per page and name.
- S4-045: candidates still listed while unknown.
- S4-049: the field's true_from as the members' latest.
- S4-056: a replay returning the original body.
- S4-066: 'known exactly when what was obtained supports it'.
- S4-071: 'running' while its own builds run.
- S4-073: spend unchanged by later refreshes.
- S4-082: other reads identical to before the kill.
- S4-084: a READY dossier cut off during a refresh.
- S4-087: the replayed body after a restart.
- S4-090: replayed bodies unchanged after an upgrade.

### Run, no open failure (43)
S4-001, S4-003, S4-005, S4-007, S4-011, S4-012, S4-013, S4-015, S4-016, S4-019, S4-020, S4-021, S4-026, S4-027, S4-030, S4-031, S4-033, S4-037, S4-038, S4-039, S4-040, S4-043, S4-044, S4-051, S4-052, S4-059, S4-063, S4-064, S4-065, S4-067, S4-075, S4-076, S4-077, S4-079, S4-080, S4-085, S4-086, S4-088, S4-089, S4-091, S4-092, S4-093, S4-094.

## Also unverified, outside the S4 ids
- C-07 (unsent reads give up units; both binding readings): not built yet.
- R3-2 / S3-KQ with 50 builds at once: status, value, candidates and origins against one-at-a-time.
- N1..N4 and X1..X4 at the final revision (X screens are the editor's screenshots).

## Final audit plan
1. Rerun this seat's probes on the named revision: engine against the oracle on both readers; chains, corroboration, typing and investor names; originals and budget order (including C-07); odd hosts; batches by budget, with faults and with failure; SIGKILL with bills tagged by build; failing journal writes; stage-1..3 upgrades; damaged exports.
2. Add probes for the reading-only ids that need no network: the header and kind cases (002, 004, 009, 010, 018), response shapes and order (034..036, 042, 046..050, 053, 062, 070), batch requests (055, 057, 058, 060, 061, 069, 072) and 078, 097.
3. Take 054, 068, 098, 099 and everything that needs the real service from the editor's single-revision run list, and say so in the verdict.

## Economy (sample corpus, 12 companies, 96 fields a pass)
"Correct" for the editor's and director's meters: value and status equal the stage-4 oracle, correct unknowns included. **Every measured figure below is as reported to this seat. It did not run those meters, and it doesn't know the revision for most of them.** No figure belongs to a final revision. All must be measured again there.

| strategy | units | correct | units per correct | source and status |
|---|---|---|---|---|
| FLOOR, kernel (hindsight, epoch 0 / 1) | 536 / 543 | 96 if all were reached | 5.58 / 5.66 | this seat's floor (9bdd4c4); no real build reaches it |
| FLOOR, render uncapped (hindsight) | 936 / 953 | 96 if all were reached | 9.75 / 9.93 | same; ignores the 80 cap |
| SHIPPED, one unconstrained batch | 723 | 96/96 | 7.53 | director's batch meter at bdf5c99, via the producer |
| batch budget 600 | not given | 96/96 | 6.14 | via the producer; with 12 strict candidate-level problems; revision not given |
| batch budget 400 | to measure | to measure | to measure | asked of the editor's run list |
| batch budget 300 | to measure | to measure | to measure | same |
| rejected: aimed investors search, and: no name searches | see the two-pass table below | | 7.88 and 6.17 | as reported by the director |
| render-only route, stage 4 | to measure | to measure | to measure | no real-mock stage-4 figure has reached this seat |
| (for context) render, STAGE 3 | 960 / 960 / 931 | 84/84 | 11.43 | producer at stage-3 acceptance; 84 fields, not comparable one to one |

This seat's own fake-provider counts. They check behaviour and are **not** the economy measure: no real mock, no weather. "Valued right" counts only non-null values, out of 93.

| run | units | valued right |
|---|---|---|
| single builds, kernel, epoch 0 / 1 (f8a1a20) | 711 / 751 | all 192 field results matched, both epochs |
| single builds, render, epoch 0 / 1 (4d2b20a) | 958 / 932 | 191 of 192 field results matched |
| one batch, kernel, budget 960 / 600 / 400 / 200 (bdf5c99, epoch 0) | 711 / 591 / 387 / 195 | 93 / 93 / 85 / 81 |
| one batch, render, same budgets | 927 / 586 / 391 / 198 | 93 / 85 / 83 / 68 |

What the final report must not claim: that 6.14 is the shipped single-build cost (it is a tight-batch figure, with candidate-level differences); that a floor is attainable; or that a stage-3 figure compares directly with stage 4.

### Two passes (epoch 0 + epoch 1, 192 fields), as sent by the producer after the table above

These replace "not given" for the rejected alternatives. The labels are the producer's wording: **as reported by the director at revision X**. This seat measured none of them.

| strategy | units e0 / e1 | correct of 192 | units per correct | revision | note |
|---|---|---|---|---|---|
| SHIPPED single builds, kernel | 711 / 751 | 192 | 7.61 | f8a1a20 and fde764d | |
| SHIPPED single builds, render | 927-958 / 912-932 | 191-192 | not given | f8a1a20 and fde764d (as sent for shipped builds) | budget-bound at brightwater |
| rejected: aimed investors lite search, against 712/753 shipped at 4d2b20a | 736 / 776 | 192 | 7.88 | 4d2b20a | +24 / +23 units for the same fields |
| SHIPPED single builds, kernel, the baseline for that row | 712 / 753 | 192 | 7.63 | 4d2b20a | director's WI-4.1 report, via the producer |
| rejected: no name searches | 587 / 591 | 191 | 6.17 | f8a1a20 | drops brightwater funding_total (e1); also loses 6 candidate sets and 13 /values rows |
| FLOOR kernel, hindsight (this seat) | 536 / 543 | 192 if all were reached | 5.62 | 9bdd4c4 | not reachable |
| FLOOR render uncapped, hindsight (this seat) | 936 / 953 | 192 if all were reached | 9.84 | 9bdd4c4 | ignores the 80 cap |

- Kernel units in epoch 0, as reported by the director: searches 192, research 300, kernel loads 218, originals 1, overflow renders 0 (total 711).
- Arithmetic checked by this seat: 7.61, 7.88 (1512/192) and 6.17 (1178/191, per CORRECT field, so over 191) agree with the units given, and the split adds to 711.
- **Baseline resolved:** the aimed search is compared with 712/753 shipped at 4d2b20a (7.63), so +24/+23 agrees (checked: 1465/192 = 7.63). The earlier mismatch came from comparing it with 711/751, which are f8a1a20 and fde764d. The editor is to remeasure the shipped strategy and this alternative on R in the final meters, if time allows.
- The 7.53 unconstrained-batch figure (723 units, one pass) is a batch run at bdf5c99; single builds in epoch 0 are given as 711. They are different runs.
- The final table is to come from the editor's meters on R (run-list steps 3 and 5). This table supplies the labels and the floor. Cautions adopted by the producer: 6.14 is a batch-600 figure, not the single-build cost; the floor is hindsight, not reachable; stage 3 is not comparable with stage 4.
