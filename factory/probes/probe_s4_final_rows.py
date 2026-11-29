"""Rows of the final run that no other probe covers.

    python probe_s4_final_rows.py CONTAINER SCRATCH_DIR [--service URL] [--mock URL]

S4-097  a reset or an import during a batch cancels its builds, which change nothing
        afterwards (spend included).
S2b     a journal whose running batch holds more billed units than its budget loads after
        a restart, counts them all and logs it; importing such an export is 422. The state
        is made by lowering budget_units in the stopped container's journal.
N3      a journal write that cannot begin stops the process with exit 70, and the
        unanswered request is not stored.
"""
import json
import sqlite3
import subprocess
import sys
import time
from pathlib import Path

import s3snapshot
from common import Mock, Service, args_parser, fixture, key
from appendixa import Corpus

METHODS = ["search", "extract", "research"]


def main():
    p = args_parser(__doc__)
    p.add_argument("container")
    p.add_argument("scratch")
    a = p.parse_args()
    svc, mock = Service(a.service, timeout=15), Mock(a.mock, a.token)
    domains = sorted(Corpus(a.corpus).companies)
    scratch = Path(a.scratch)
    scratch.mkdir(parents=True, exist_ok=False)
    failed = []

    def check(name, bad):
        print(("FAIL " if bad else "PASS ") + name, flush=True)
        for line in bad[:8]:
            print(f"     {str(line)[:300]}")
        if bad:
            failed.append(name)

    def docker(*args):
        return subprocess.run(["docker", *args], capture_output=True, text=True)

    def healthy():
        for _ in range(150):
            try:
                if svc.get("/health").status_code == 200:
                    return True
            except Exception:  # noqa: BLE001
                pass
            time.sleep(0.2)
        return False

    def start_batch(budget):
        mock.reset(0)
        svc.reset(fixture())
        token = svc.login()
        for provider in ("nimble", "tavily"):
            mock.fault(provider, METHODS, "delay", 0.8)
        r = svc.post("/batches", token, idem=key(),
                     json={"domains": domains, "budget_units": budget})
        assert r.status_code == 202, r.text
        return token, r.json()["batch_id"]

    # S4-097
    mock.reset(0)
    svc.reset(fixture())
    token = svc.login()
    empty = svc.get("/_test/export").json()
    for how in ("reset", "import"):
        token, batch = start_batch(100000)
        time.sleep(1.5)
        billed = sum(c["cost"] for c in mock.log())
        if how == "reset":
            assert svc.post("/_test/reset", json=fixture()).status_code == 204
        else:
            assert svc.post("/_test/import", json=empty).status_code == 204
        time.sleep(2.0)
        settled = sum(c["cost"] for c in mock.log())
        before = svc.get("/_test/export").json()
        time.sleep(10)
        after = svc.get("/_test/export").json()
        later = sum(c["cost"] for c in mock.log())
        token = svc.login()
        bad = []
        if before != after:
            bad.append("state still changing after the " + how)
        if before["state"].get("batches"):
            bad.append(f"batches left: {before['state']['batches']}")
        if svc.get("/dossiers", token).json()["dossiers"]:
            bad.append("dossiers appeared in the new state")
        if svc.get(f"/batches/{batch}", token).status_code != 404:
            bad.append("the old batch still answers")
        if later != settled:
            bad.append(f"calls billed after the cancel: {settled} -> {later}")
        print(f"     {how}: billed {billed} before it, {settled} 2 s after, {later} 12 s after")
        check(f"S4-097 {how} during a batch cancels its builds", bad)

    # S2b
    token, batch = start_batch(100000)
    time.sleep(2.2)
    docker("kill", a.container)
    time.sleep(1.5)  # calls in flight at the kill reach the mock's log
    billed = sum(c["cost"] for c in mock.log())
    data = scratch / "data"
    assert docker("cp", f"{a.container}:/app/data", str(data)).returncode == 0
    db = sqlite3.connect(data / "dossier.db")
    rows = db.execute("SELECT rowid, doc FROM batches").fetchall()
    for rowid, doc in rows:
        d = json.loads(doc)
        d["budget_units"] = 5
        db.execute("UPDATE batches SET doc = ? WHERE rowid = ?", (json.dumps(d), rowid))
    db.commit()
    db.execute("PRAGMA wal_checkpoint(TRUNCATE)")
    db.close()
    # the container's own -wal and -shm would be replayed over the edit: overwrite them empty
    for suffix in ("-wal", "-shm"):
        (data / f"dossier.db{suffix}").write_bytes(b"")
    assert docker("cp", f"{data}/.", f"{a.container}:/app/data").returncode == 0
    docker("start", a.container)
    mock.reset(0)
    if not healthy():
        check("S2b an over-budget journal loads after a restart",
              ["not healthy: " + docker("logs", "--tail", "5", a.container).stderr])
    else:
        r = svc.get(f"/batches/{batch}", token)
        bad = []
        body = r.json() if r.status_code == 200 else {}
        if body.get("spent_units") != billed or body.get("state") != "done":
            bad.append(f"batch {r.status_code} {body.get('state')} spent {body.get('spent_units')} "
                       f"billed {billed}")
        if "against a budget of 5" not in docker("logs", a.container).stderr:
            bad.append("nothing logged about the budget")
        docker("restart", "-t", "0", a.container)
        if not healthy() or svc.get(f"/batches/{batch}", token).json() != body:
            bad.append("a second restart does not keep it")
        print(f"     billed {billed}, counted {body.get('spent_units')}, budget {body.get('budget_units')}")
        check("S2b an over-budget journal loads, counts every billed unit and logs it", bad)
        export = svc.get("/_test/export").json()
        keep = s3snapshot.take(svc, token)
        r = svc.post("/_test/import", json=export)
        bad = [] if r.status_code == 422 else [f"import {r.status_code} {r.text[:200]}"]
        bad += s3snapshot.differences(keep, s3snapshot.take(svc, token))
        check("S2b importing an over-budget batch is 422 and changes nothing", bad)

    # N3
    mock.reset(0)
    svc.reset(fixture())

    def signup(name):
        try:
            return svc.post("/auth/signup", json={"email": f"{name}@probe.test",
                            "password": "correct-horse-battery", "display_name": name}).status_code
        except Exception:  # noqa: BLE001
            return "no response"

    first = signup("first")
    docker("exec", "-d", a.container, "python", "-c",
           "import sqlite3,time; d=sqlite3.connect('/app/data/dossier.db',isolation_level=None); "
           "d.execute('BEGIN IMMEDIATE'); time.sleep(20)")
    time.sleep(1)
    second = signup("second")
    time.sleep(1)
    state = docker("inspect", "-f", "{{.State.Status}} {{.State.ExitCode}}", a.container).stdout.strip()
    docker("start", a.container)
    ok = healthy()
    again = (signup("second"), signup("first")) if ok else None
    bad = [] if (first, second, state, again) == (201, "no response", "exited 70", (201, 409)) \
        else [f"first {first}, during lock {second}, container {state}, after restart {again}"]
    check("N3 a journal write that cannot begin exits 70 and stores nothing", bad)
    mock.reset()
    for line in svc.server_errors:
        check("no 5xx", [line])
    print(f"final-row probes: {len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
