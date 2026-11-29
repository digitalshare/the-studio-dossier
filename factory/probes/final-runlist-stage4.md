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
