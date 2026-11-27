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
  n=2^15, r=8 (~32 MiB, tens of ms per hash).

`requirements.txt` is the dependency manifest (it lists `webrouter>=0.12.0`);
`constraints.txt` pins the exact versions the image was checked with.

## Layout

| Path | What it holds |
|---|---|
| `dossier/__main__.py` | Entry point: listens on `0.0.0.0:$PORT` (default 8080) |
| `dossier/app.py` | Route table and error handlers (every error uses the §5 envelope) |
| `dossier/routes/control.py` | `/health`, `/_test/reset`, `/_test/clock` |
| `dossier/routes/auth.py` | `/auth/signup`, `/auth/login` |
| `dossier/routes/dossiers.py` | `/dossiers…` endpoints |
| `dossier/store.py` | The in-memory `State` and the `Store` that swaps it on reset |
| `dossier/clock.py` | The test-controlled clock and RFC 3339 parsing/formatting |
| `dossier/inputs.py` | JSON body, typed fields, query integers, bearer token, `Idempotency-Key` |
| `dossier/errors.py`, `dossier/responses.py` | Error envelope and JSON responses |
| `dossier/passwords.py` | scrypt hashing |

Reset builds a fresh `State` and swaps it in; work that started before the reset keeps a
reference to the old state, so nothing it writes afterwards is visible.
