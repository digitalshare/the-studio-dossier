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
python probe_stage1.py --service2 http://127.0.0.1:18482 [-k NAME] [--slow]
```

Both exit non-zero on any failure. Not covered here yet: corpus probes on scratch companies
(Appendix A and evidence-reach ledger ids), live-endpoint timing and dropped connections.
