# Dossier — stage 1

## Build and start

From this folder:

```sh
docker build -t dossier-stage1 . && docker run --rm -e PORT=8080 -p 8080:8080 dossier-stage1
```

`GET http://localhost:8080/health` answers `{"status": "ok"}` within a couple of seconds.
No manual setup: every dependency is installed during `docker build`, and all state is in
memory inside the container.

### Beside the mock web

Start the mock web (see the kickoff repository's `challenges/dossier/web/README.md`) on a
Docker network, then point the provider variables at it:

```sh
docker run --rm --network dossier -p 8080:8080 \
  -e PORT=8080 \
  -e NIMBLE_API_KEY=local -e NIMBLE_BASE_URL=http://web:8080/nimble \
  -e TAVILY_API_KEY=local -e TAVILY_BASE_URL=http://web:8080/tavily \
  dossier-stage1
```

Against the live providers, pass a real `NIMBLE_API_KEY` and leave `NIMBLE_BASE_URL` unset
(never set it to an empty string).

## Stack and why

- **Python 3.12.** The service may reach providers only through WebRouter (`web_router`),
  which is a Python package. Calling it in-process (`AsyncWebRouter`) avoids running and
  supervising a second helper process and a cross-process protocol.
- **Starlette on uvicorn (uvloop, httptools), one process, one event loop.** Up to 50
  requests in flight are served concurrently by asyncio; CPU-heavy work (password hashing)
  runs in worker threads so the loop stays responsive inside the 5 s request timeout.
- **In-memory state.** The spec requires no persistence across restarts. One process with one
  event loop makes every mutation between two `await`s atomic, which gives the
  one-at-a-time semantics of spec §11 without a database or locks around plain reads.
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
| `dossier/routes/dossiers.py` | `/dossiers…` endpoints and their order of checks |
| `dossier/idempotency.py` | Replay / key-reuse decisions for the two idempotent write paths |
| `dossier/builds.py` | Background builds: one task per build, spend charged as calls are made |
| `dossier/research/__init__.py` | The engine interface (`ResearchEngine`, `BuildJob`) and result types |
| `dossier/research/support.py` | Appendix A: sentences, formats, and when an excerpt supports a value |
| `dossier/research/pages.py` | Page texts: header vs prose, which sentences of a cut snippet are whole |
| `dossier/research/evidence.py` | Supported excerpts gathered by a build; value choice; research-claim checks |
| `dossier/research/gateway.py` | Every provider call: WebRouter, pricing, the 80-unit budget, retries |
| `dossier/research/engine.py` | The research strategy: which call to make next, cheapest first |
| `dossier/snapshot.py` | Export/import of the whole state |
| `dossier/store.py` | The in-memory `State` (users, tokens, dossiers, stored responses) and the `Store` that swaps it |
| `dossier/domains.py` | Domain normalisation and validation |
| `dossier/clock.py` | The test-controlled clock and strict RFC 3339 parsing/formatting |
| `dossier/inputs.py` | JSON body, typed fields, query integers, bearer token, `Idempotency-Key` |
| `dossier/errors.py`, `dossier/responses.py` | Error envelope and JSON responses |
| `dossier/passwords.py` | scrypt hashing |
| `tests/` | In-process API tests with a fake research engine (not part of the image) |

Reset and import build a fresh `State`, swap it in and cancel the builds of the old one;
work that started before keeps a reference to the old state, so nothing it writes
afterwards is visible. A dossier tracks the outcome and fields of its last completed build
separately from the running build, which is what export snapshots.

Tests: `pip install -r requirements.txt pytest httpx` then `python -m pytest -q tests`
from this folder.

## Research

A build reaches providers only through WebRouter (`web_router`, in process), Nimble by
default; Tavily is used only as a fallback for the domain search when `TAVILY_API_KEY` is
set and Nimble cannot answer. The order of calls, cheapest first, is documented at the top
of `dossier/research/engine.py`; a build stops as soon as every field is supported.

Strategy knobs (environment variables; the defaults are the measured best):

| Variable | Default | Meaning |
|---|---|---|
| `DOSSIER_COMBINED_SEARCH` | `1` | With the domain search, one search naming every field's key word |
| `DOSSIER_FIELD_SEARCHES` | `1` | One search aimed at each still-unsupported field |
| `DOSSIER_EXTRACT_PER_FIELD` | `1` | Pages read in full per unsupported field before research |
| `DOSSIER_SHORT_SNIPPET_IS_WHOLE` | `0` | Treat a lite snippet under 300 characters as the whole prose (the mock's rule; not true of the live provider) |
| `DOSSIER_TAVILY_FALLBACK` | `1` | Domain search via Tavily when Nimble refuses it |
| `DOSSIER_MAX_CITATIONS` | `1` | Excerpts cited per field (fewer cited pages make a refresh's re-read cheaper) |
| `DOSSIER_REREAD_AFTER_SEARCH` | `1` | On a refresh, re-read cited pages only for fields the domain search leaves unsupported (at once with it when the provider is slow; ruling R-02b) |
| `DOSSIER_MERGED_FIELD_SEARCH` | `0` | One search for all unsupported fields instead of one each (measured worse) |
| `DOSSIER_WIDEN_UNTIL_DRY` | `1` | Phrase-by-phrase widening of a field stops, after at least two answered searches, at an answered search that adds no unread page |
| `DOSSIER_CALL_TIMEOUT` | `40` | Seconds per provider request (at least 30) |
| `DOSSIER_BUILD_SECONDS` | `270` | The engine's own end for a build (125 to 280) |
