# Final stage-4 acceptance: the editor's run list

One named revision R, one job at a time, in this order. A failure that needs a new commit
ends the pass; the new revision starts again at step 0 (probes that the fix cannot reach
may be carried over only if the verdict says which and why). Times are estimates in
minutes, from this session's stage-3 and WI-4.0 runs where a run exists.

New = never run to completion against a stage-4 build with these features, so a first
failure may be the probe's own fault and is checked against the spec before it is reported.

| # | Job | Probe or command | min |
|---|---|---|---|
| 0 | Gate: R is the shared HEAD (except factory/-only commits, named); clean clone at R; stage-1..3 unchanged against 0315574, fda5df3, 8e7eedf; no secrets or symlinks; sample-term scan; diff review since 86091d0; `docker build --no-cache` by RUN.md only | git, sampleterms.py | 30 |
| 1 | Harness, host, shared repo; expect claimed stage 4 | `harness run --track dossier --repo result --stage 4 --out checks/<new>` ; HEAD recorded before and after | 8 |
| 2 | Harness, isolated | same with `--mode isolated`, new folder | 8 |
| 3 | Stage-4 oracle meter: kernel and render, each e0, e1, epoch switch (units, correct fields, units per correct field, units per build, largest share) | `meter.py --stage 4 [--epoch 1 or --epoch-switch] --json` (New) | 12 |
| 4 | Stage-3 oracle meter, same six runs; injected kernel error and rate limit; weather and throttle | `meter.py --stage 3 ...` , `--kernel-fault`, `--weather`, `--throttle` | 15 |
| 5 | Batch meter, whole corpus, budget 100000 / 600 / 400 / 300, both routes | `meter_batch.py --budget N --json` (New) | 8 |
| 6 | Lineage, origins, corroboration, investors against my own oracle: crafted (render and kernel) and sample epochs 0, 1, 0 | `probe_s4.py gen / crafted / sample` (New) | 20 |
| 7 | Batches and provider failure, including every provider failing (time to failed) and one failing | `probe_s4_batch.py` (2 of 6 rows run once, at bdf5c99) | 12 |
| 8 | Dropped and slow connections, calls sent after 8.8 s | `probe_drop.py IMAGE`, `--slow` | 10 |
| 9 | probe_together x2, probe_r04, probe_waits | as before | 14 |
| 10 | 50 at once, mixed, 0.95 s, status, value, candidates and origins, 4 runs per route; lost URLs named; plain load 12 and 50 with units | `probe_load.py burst 50 --mixed --delay 0.95` (origin comparison New), `probe_plain_load.py` | 15 |
| 11 | Scheduler: B1, B2, wake, C-07 (u0 and u1 rendered for timeout, dead session, 503); kernel pool after reset and import | `probe_kernel_regime.py`, `probe_kernel_pool.py [--via import]` | 8 |
| 12 | Restart and SIGKILL: stage-4 rows (running builds, billed = counted, batches) and the stage-3 set with H-12; failed BEGIN exits 70 | `probe_s4_restart.py` (New), `probe_s3_restart.py --stage 4` (New mode) | 20 |
| 13 | Upgrades from REAL exports of running stage-1/2/3 images, stage-4 round trip; large and fuzzed imports | `probe_s4_upgrade.py` (New), `probe_s3_large.py`, `probe_s3_fuzz.py` | 15 |
| 14 | Odd hosts (underscore, whitespace, upper case, trailing dot, www, IP, invalid) through build, export, import into a second service, restart | **to be written before the pass** (about 40 min of preparation, not counted) | 8 |
| 15 | Earlier increments' own probes: API, auth and idempotency (stage 1, 2), 200-build burst reported as a measurement | `probe_stage1.py --stage 2`, `probe_upgrade_api.py`, `probe_s2_corpus.py`, `probe_s3.py`, `probe_load.py burst 200 --delay 0.95` | 20 |
| 16 | Screens at 375 and 1440 against design-notes-stage4.md D1-D9: crafted, comparison with stage 3, review set, UI behaviour and upgrade screens; I look at the shots | `screens_s4.py shoot/compare`, `screens_exec.py`, `screens_review.py`, `probe_ui*.py` (wording expectations follow the D fixes) | 30 |
| 17 | Logs: scan every saved container log for unhandled errors and credentials; remove my containers and superseded images; commit probe changes; verdict | | 15 |

Sum: about 270 minutes (4.5 h) of running and reading. Allow **5 to 6 hours** wall clock:
long jobs overrun, and the New probes will probably need corrections. This excludes the
40 minutes for step 14's probe and any fix round.

Needs from others: during steps 8-12 (timing) no other seat runs containers or load on this
machine, or the timings are marked as taken under load.

The shared HEAD must stay at R during steps 1-2. Everything else runs from my clean clone.

## Ledger coverage by job (from stage-4-audit-prep.md, 09c24fe)

Cheap additions are marked +. "None" means no job covers it by a run; it stays read-only.

| Job | S4 ids and rulings covered by a real-service run |
|---|---|
| 1, 2 | 099 (isolated image), 098 (loads, as far as the shipped tests go) |
| 3, 5, 6 | 002, 004, 009, 010, 018 (lineage and own pages, crafted corpus), 034, 035, 036, 042, 046, 047, 048, 050, 053 (origins, corroboration, investors), 006, 008, 014, 028, 029, 032, 041, 045, 049 (partly run) |
| 5, 7 | 055, 057, 058, 060, 061, 062 (batch validation and budget), 069, 070, 072, 078 (batch state, ownership, failure), 056, 066, 071, 073 (+ 071 fixed refresh case) |
| 7, 8 | provider failure and S4-098 timing |
| 10 | 068 (50-build batch: + add a 50-domain POST /batches run with the same status/value/candidate/origin comparison), 098, R3-2 at 50 (status, value, candidates, origins) |
| 11 | C-07, both readings: renders after kernel failure for u0/u1 (timeout, death, 503), and the unsent-read take-back |
| 12 | 081, 082, 083, 084, 087 (restarts), 097 (+ reset or import mid-batch, to be added to probe_s4_restart) |
| 13 | 089-096, 090 (upgrades) |
| 14 | 081-095 for odd hosts |
| 16 | 054 (screens) |
| None | none known; any id of the 25 read-only list not named above (all are named) is covered only where its row says so |
