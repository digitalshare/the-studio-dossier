# Editor's probes (stage 1)

Independent of the service's code and of the shipped tests. `appendixa.py` is the editor's own
reading of Appendix A and is the oracle for support and evidence.

Stack (editor-only names and ports), from the workspace root:

```sh
docker build -t editor-mockweb sf-buildathon-2026/challenges/dossier/web
docker network create editor-net
docker run -d --name editor-web --network editor-net -e MOCK_ADMIN_TOKEN=editor-admin \
  -v "$PWD/sf-buildathon-2026/challenges/dossier/web/corpus/sample:/data/corpus:ro" \
  -p 127.0.0.1:18480:8080 editor-mockweb
docker build -t editor-dossier:REV <clean clone of REV>/stage-1
# one service on 18481 (and, for export/import across instances, a second on 18482)
docker run -d --name editor-svc-REV --network editor-net --cpus 2 --memory 3g -e PORT=8080 \
  -e NIMBLE_API_KEY=local -e NIMBLE_BASE_URL=http://editor-web:8080/nimble \
  -e TAVILY_API_KEY=local -e TAVILY_BASE_URL=http://editor-web:8080/tavily \
  -p 127.0.0.1:18481:8080 editor-dossier:REV
```

Run with the kickoff virtualenv (`sf-buildathon-2026/.venv/bin/python`):

```sh
python meter.py [--weather] [--epoch 1] [--json NEW_FILE]   # economy meter: build + refresh, 12 companies
python meter.py --epoch-switch    # epoch-0 build, epoch-1 refresh (S1-118/119, R-02 floor)
python probe_stage1.py --service2 http://127.0.0.1:18482 [-k NAME] [--slow]
```

Both exit non-zero on any failure. The meter also prints each company beside the floors B and
Bm of `../ledger/economy-floor-stage1.md`.

Corpus probes (one invented company per ledger case; needs a mock of its own):

```sh
python cp_corpus.py gen NEW_DIR          # refuses if appendixa.py disagrees with any case
docker run -d --name editor-web-cp --network editor-net -e MOCK_ADMIN_TOKEN=editor-admin \
  -v "NEW_DIR:/data/corpus:ro" -p 127.0.0.1:18490:8080 editor-mockweb
# start a service on 18491 with its provider base URLs pointing at editor-web-cp
python cp_corpus.py run NEW_DIR --service http://127.0.0.1:18491 --mock http://127.0.0.1:18490
```

Dropped, refused and never-answered calls (S1-122, 124, 155, 156); starts its own containers:

```sh
python probe_drop.py IMAGE [--slow]
```

`fake_engine.py` is a test double, never part of the product: it plugs into `create_app(engine)`
so the API layer could be checked with ready builds while the research engine was a placeholder.
In a scratch folder holding a copy of it, with this Dockerfile (`FROM editor-dossier:REV`,
`COPY fake_engine.py /app/`, `ENV PYTHONPATH=/app`, `CMD ["python","/app/fake_engine.py"]`),
build and run it with `NIMBLE_BASE_URL` pointing at the mock. Probes that judge research results
(`partial_faults`, `slow_calls`, `many_builds`, `unknown_company`) do not apply to it.

Further probes: `probe_r04.py` (ruling R-04: statuses with and without a 0.95 s delay, and a
permanent rate_limit on every method), `probe_cold.py CONTAINER` (first builds after a
container start), and `probe_stage1.py -k fifty_builds | rate_limited | extract_fault |
newline_in_path`.

Final-run probes: `probe_load.py burst N [--delay S] [--mixed] [--stub URL]` (builds under load,
read latency, call send times through `dropstub.py` with FAIL=none), `probe_plain_load.py`
(concurrent builds must cost what one-at-a-time builds cost), `probe_support.py` (runs inside the
image: the product's support checker against the vectors and `appendixa.py`),
`probe_drop.py IMAGE --slow --live-host` (the service sees the live Nimble host name, mapped to
the stub inside its container). The meter's refresh check follows ruling R-02b.

Known probe fragility: the two `F4` corpus cases depend on the mock's corpus-wide ranking
weights; adding cases can push their page out of reach of every sensible query.

## Stage 2

- `stage2.py`: the editor's candidate / selection-rule / status oracle (browser text; every
  research-cited page). Matches key.json `expected["2"]` (only that key is read).
- `meter.py --stage 2 [--epoch 1 | --epoch-switch]`: economy counts selected value AND status;
  the strict column also needs every candidate, order, kind, time and citation right.
  `--weather` / `--throttle` give the E1 comparison.
- `screens_review.py NEW_DIR`: screenshots of every route and state at 375x812 and 1440x900
  plus automated layout, naming, focus, contrast and other-origin checks. `--insecure-host`
  serves the UI over a non-secure origin.
- `probe_ui.py [--source STAGE1_URL]`: Accept negotiation, screen test ids, polling, latest
  read wins, lost responses retried with the same key and body, insecure origin, and the
  stage-1 export to stage-2 upgrade with a signed-in browser (API calls proxied to the stage-1
  service until the import).
- `probe_upgrade_api.py --source S1 --service S2 --service2 S2B`: stage-1 export to stage-2 import
  (ruling B-01) and the stage-2 round trip.
- `probe_s2_corpus.py gen|run`: long pages without field phrases in their first 300 characters
  (ruling R2-1) and a crowded company with hidden research-cited pages (F1), with research
  answered 429 once or delayed.

Stage-2 screens and final checks: `probe_ui.py --source STAGE1_URL`, `probe_ui_edges.py`
(231 dossiers, hostile text, failed reads, 401), `probe_ui_late.py` (stale read after a
202, `?next=`), `screens_review.py NEW_DIR` (then look at the screenshots; notes in
`design-notes-stage2.md`), `probe_waits.py` (S2-021: build time outside 429 waits).
Against stage 2, run `probe_stage1.py` with `--stage 2` so pages are judged by browser text.
`probe_ui_notes.py` checks design notes N1-N4 in the page.

## Stage 3

Oracle and model: `stage3.py` (executives, true_from, learned_at, history, feed, as_of, page
versions, /values). Open readings are marked R1-R4 in the file. Only key.json `expected["3"]`
and earlier were compared (84/84 for "3").

```sh
python meter.py --stage 3 [--epoch N | --epoch-switch | --throttle | --weather] --json NEW.json
python probe_s3.py gen NEW_DIR                      # crafted corpus
python probe_s3.py crafted NEW_DIR --service S --mock M      # mock must serve NEW_DIR
python probe_s3.py sample --service S --mock M      # sample, epochs 0, 1, 0
python probe_s3.py edges  --service S --mock M      # 422/404/401, paging, concurrency
python probe_s3_upgrade.py --source1 STAGE1 --source2 STAGE2 --service S --service2 S2
python probe_s3_restart.py CONTAINER --service S    # SIGKILL and start the same container
python probe_ui_s3.py NEW_DIR --service S --mock M  # executives on the screens
```

Kernel route (D-10). The meter and model take each page's provider from the call log. For a
test-only mock that runs its browser as root (producer, stage 3), use your own name and port:

```sh
docker run -d --name editor-web-root --user root --shm-size=1g --network editor-net \
  -e MOCK_ADMIN_TOKEN=editor-admin -v CORPUS_DIR:/data/corpus:ro -p 127.0.0.1:18492:8080 editor-mockweb
# service: add -e KERNEL_API_KEY=local -e KERNEL_BASE_URL=http://MOCK_NAME:8080/kernel
# render fallback with KERNEL_* set: mock fault kernel ["session"] or ["load"] "error"
```


Kernel session pool (release when idle and after cancelled builds): `probe_kernel_pool.py --service S --mock M` (service with KERNEL_* set).

More stage-3 probes: `probe_s3_extra.py` (invalid/prose Effective, title moves, read-only
reads), `probe_support_titles.py` (title vectors, inside the image), `probe_s3_fuzz.py`
(stage chain, damaged imports), `probe_s3_large.py` (200 dossiers, load, restart),
`probe_ui_s3_upgrade.py` (stage-2 browser session across the upgrade), `screens_exec.py`.
Concurrency on the kernel route: `probe_r04.py` and `probe_plain_load.py` (answers must not
depend on how many builds run).

## Stage 4

Oracle and model: `stage4.py` (lineage, own/lookalike kinds, origins, corroboration with
standing origins, investors); rulings H-01..H-06 applied. Sample: matches key.json
expected["4"] (96/96) and the supervisor's oracle-sample-s4.json.

```sh
python meter.py --stage 4 [--epoch N | --epoch-switch | --throttle | --weather] --json NEW.json
python meter_batch.py [--epoch N] [--budget U] --json NEW.json   # one batch over the sample
python probe_s4.py gen NEW_DIR; python probe_s4.py crafted NEW_DIR --service S --mock M
python probe_s4.py sample --service S --mock M
python probe_s4_batch.py --service S --mock M        # batches and provider failure
python probe_s4_restart.py CONTAINER --service S     # kills with builds and batches running
python probe_s4_upgrade.py --source1 U --source2 U --source3 U --service S --service2 S2
python probe_s3_restart.py CONTAINER --stage 4       # H-12: an interrupted build ends failed
```
S3-KQ: `probe_r04.py` and `probe_together.py` with KERNEL_* set.
