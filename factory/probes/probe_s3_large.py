"""S3-123: with 200 dossiers with history held, 50 concurrent refreshes at 0.95 s still end
within 10 s, reads stay under 5 s, export/import/reset under 10 s, and a SIGKILL restart is
healthy quickly.

    python probe_s3_large.py CONTAINER [--service URL] [--mock URL]
"""
import subprocess
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from common import Mock, Service, args_parser, fixture
from stage3 import FIELDS3, Corpus3

METHODS = ["search", "extract", "research"]


def main():
    p = args_parser(__doc__)
    p.add_argument("container")
    a = p.parse_args()
    svc, mock = Service(a.service, timeout=60), Mock(a.mock, a.token)
    sample = sorted(Corpus3(a.corpus).companies)
    ghosts = [f"bulk-{i:03d}.test" for i in range(188)]
    mock.reset(0)
    svc.reset(fixture())
    token = svc.login()
    svc.clock("2026-03-01T09:00:00+00:00")

    def make(d):
        svc.create(token, d)
        svc.settle(token, d, 120)

    for d in sample:
        make(d)
    with ThreadPoolExecutor(20) as pool:
        list(pool.map(make, ghosts))
    mock.reset(1)
    svc.clock("2026-05-01T09:00:00+00:00")
    for d in sample:
        svc.refresh(token, d)
        svc.settle(token, d, 120)
    feed = len(svc.get("/changes?limit=200", token).json()["changes"])
    targets = sample + ghosts[:38]
    mock.reset(0)
    svc.clock("2026-07-01T09:00:00+00:00")
    for provider in ("nimble", "tavily"):
        mock.fault(provider, METHODS, "delay", 0.95)
    stop, reads = threading.Event(), []

    def reader():
        client = Service(a.service, timeout=30)
        paths = ["/health", "/dossiers?limit=200", "/changes?limit=200", f"/dossiers/{sample[0]}/history",
                 f"/dossiers/{sample[1]}/values?true_at=2026-01-01", f"/dossiers/{sample[2]}?as_of=2026-05-01T09:00:00Z"]
        i = 0
        while not stop.is_set():
            path = paths[i % len(paths)]
            i += 1
            started = time.monotonic()
            r = client.get(path, token)
            reads.append((time.monotonic() - started, path, r.status_code))
            time.sleep(0.02)

    watchers = [threading.Thread(target=reader) for _ in range(6)]
    for w in watchers:
        w.start()

    def refresh(d):
        started = time.monotonic()
        r = svc.refresh(token, d)
        assert r.status_code == 202, r.text
        body = svc.settle(token, d, 120)
        return time.monotonic() - started, d, body["state"]

    with ThreadPoolExecutor(50) as pool:
        done = list(pool.map(refresh, targets))
    stop.set()
    for w in watchers:
        w.join()
    mock.reset(0)
    bad = []
    slowest, worst_read = max(done), max(reads)
    if slowest[0] > 10:
        bad.append(f"build over 10 s: {sum(x[0] > 10 for x in done)} of {len(done)}")
    if worst_read[0] > 5 or any(r[2] != 200 for r in reads):
        bad.append(f"reads: slowest {worst_read}, non-200 {[r for r in reads if r[2] != 200][:3]}")
    if any(x[2] != "ready" for x in done):
        bad.append("a build did not end ready")
    timings = {}
    started = time.monotonic()
    export = svc.get("/_test/export")
    timings["export"] = time.monotonic() - started
    before = {d: svc.get(f"/dossiers/{d}/history", token).json() for d in sample}
    before["feed"] = svc.get("/changes?limit=200", token).json()
    subprocess.run(["docker", "kill", "--signal", "KILL", a.container], check=True, capture_output=True)
    started = time.monotonic()
    subprocess.run(["docker", "start", a.container], check=True, capture_output=True)
    while True:
        try:
            if httpx.get(a.service + "/health", timeout=2).status_code == 200:
                break
        except httpx.HTTPError:
            time.sleep(0.05)
        assert time.monotonic() - started < 60
    timings["restart to health"] = time.monotonic() - started
    svc.c = svc._client()
    after = {d: svc.get(f"/dossiers/{d}/history", token).json() for d in sample}
    after["feed"] = svc.get("/changes?limit=200", token).json()
    def differences(x, y, path=""):
        if type(x) is not type(y):
            return [f"{path}: {str(x)[:120]} -> {str(y)[:120]}"]
        if isinstance(x, dict):
            return [line for k in sorted(set(x) | set(y)) for line in differences(x.get(k), y.get(k), f"{path}.{k}")]
        if isinstance(x, list):
            if len(x) != len(y):
                return [f"{path}: {len(x)} items -> {len(y)}"]
            return [line for i, (m, n) in enumerate(zip(x, y)) for line in differences(m, n, f"{path}[{i}]")]
        return [] if x == y else [f"{path}: {str(x)[:120]} -> {str(y)[:120]}"]

    def unordered(document):
        """The export with its keyed lists sorted: their order carries no meaning."""
        state = document["state"]
        for name, order in (("dossiers", lambda d: d["domain"]), ("users", lambda u: u["id"]),
                            ("tokens", lambda t: t["token"]),
                            ("responses", lambda r: (r["user_id"], r["method"], r["path"], r["key"]))):
            state[name] = sorted(state[name], key=order)
        return document

    again = svc.get("/_test/export").json()
    moved = [n for n in ("dossiers", "users", "tokens", "responses") if export.json()["state"][n] != again["state"][n]]
    found = differences(before, after, "reads") + differences(unordered(export.json()), unordered(again), "export")
    if moved:
        print(f"     export lists in another order or changed: {moved}; compared with each sorted by its key")
    if found:
        print(f"     {len(found)} differences after restart, first ones:")
        for line in found[:12]:
            print(f"       {line[:300]}")
        bad.append("state differs after restart")
    for name, call in (("reset", lambda: svc.post("/_test/reset", json=fixture())),
                       ("import", lambda: svc.post("/_test/import", content=export.content,
                                                   headers={"Content-Type": "application/json"}))):
        started = time.monotonic()
        r = call()
        timings[name] = time.monotonic() - started
        if r.status_code != 204:
            bad.append(f"{name}: {r.status_code}")
    bad += [f"{k} took {v:.1f}s" for k, v in timings.items() if v > 10]
    print(f"200 dossiers ({feed} feed entries before the burst, export {len(export.content) / 1e6:.1f} MB): 50 refreshes at "
          f"0.95 s slowest {slowest[0]:.2f}s; {len(reads)} reads, slowest {worst_read[0]:.2f}s {worst_read[1]}; "
          + ", ".join(f"{k} {v:.2f}s" for k, v in timings.items()))
    mock.reset()
    for line in svc.server_errors:
        bad.append("5xx " + line)
    print(("FAIL " + "; ".join(bad[:6])) if bad else "PASS")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
