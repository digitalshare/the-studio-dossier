"""Stage 4 restarts with builds running, alone and inside a batch.

    python probe_s4_restart.py CONTAINER [--service URL] [--mock URL]

The mock keeps its log across the service's restart, so billed units are known. Every call
after the restart answers within 1 s (0.8 s delay).
"""
import subprocess
import sys
import time

import httpx

from common import Mock, Service, args_parser, fixture, key

METHODS = ["search", "extract", "research"]
DOMAINS = ["ashgrove-solar.test", "mosaic-freight.test", "quillmate.test", "tidemark-energy.test",
           "brightwater-labs.test", "larkspur-health.test"]
PAUSES = (0.0, 0.1, 0.4, 0.9, 1.6, 2.5, 3.5, 4.5)


def main():
    p = args_parser(__doc__)
    p.add_argument("container")
    a = p.parse_args()
    svc, mock = Service(a.service, timeout=20), Mock(a.mock, a.token)
    failed = []

    def check(name, bad):
        print(("FAIL " if bad else "PASS ") + name, flush=True)
        for line in list(dict.fromkeys(bad))[:12]:
            print(f"     {line[:420]}")
        if bad:
            failed.append(name)

    def kill_and_start():
        subprocess.run(["docker", "kill", "--signal", "KILL", a.container], check=True, capture_output=True)
        subprocess.run(["docker", "start", a.container], check=True, capture_output=True)
        started = time.monotonic()
        while True:
            try:
                if httpx.get(a.service + "/health", timeout=2).status_code == 200:
                    svc.c = svc._client()
                    return time.monotonic()
            except httpx.HTTPError:
                pass
            assert time.monotonic() - started < 60, "not healthy"
            time.sleep(0.05)

    for kind, budget in (("single builds", None), ("batch", 100000), ("tight batch", 150), ("tight batch", 60)):
        bad, notes = [], []
        for pause in PAUSES:
            mock.reset()
            svc.reset(fixture())
            token = svc.login()
            mock.fault("nimble", METHODS, "delay", 0.8)
            idem = key()
            if budget is None:
                batch = None
                for d in DOMAINS:
                    assert svc.create(token, d).status_code == 202
            else:
                r = svc.post("/batches", token, idem=idem, json={"domains": DOMAINS, "budget_units": budget})
                assert r.status_code == 202, r.text
                batch, created = r.json()["batch_id"], r.json()
            time.sleep(pause)
            seen_spent = {d: svc.dossier(token, d)["spent_units"] for d in DOMAINS}
            shown = {d: svc.dossier(token, d) for d in DOMAINS}
            healthy = kill_and_start()
            first = {d: svc.dossier(token, d) for d in DOMAINS}
            for d in DOMAINS:
                if first[d]["state"] == "building":
                    bad.append(f"pause {pause} {d}: still building right after the restart (H-12)")
                elif first[d]["state"] == "failed" and shown[d]["state"] == "building" \
                        and (first[d]["fields"] != shown[d]["fields"] or first[d]["researched_at"] != shown[d]["researched_at"]):
                    bad.append(f"pause {pause} {d}: an interrupted build published part of itself (H-12)")
            ended = {}
            while len(ended) < len(DOMAINS) and time.monotonic() - healthy < 20:
                for d in DOMAINS:
                    if d not in ended and svc.dossier(token, d)["state"] != "building":
                        ended[d] = time.monotonic() - healthy
                time.sleep(0.1)
            if len(ended) < len(DOMAINS) or max(ended.values()) > 10:
                bad.append(f"pause {pause}: builds still building or late after restart: "
                           f"{ {d: round(ended.get(d, 99), 1) for d in DOMAINS if ended.get(d, 99) > 10} }")
            time.sleep(1.2)      # calls in flight at the kill are billed and logged late
            log = mock.log()
            bodies = {d: svc.dossier(token, d) for d in DOMAINS}
            billed = sum(c["cost"] for c in log)
            counted = sum(b["spent_units"] for b in bodies.values())
            if counted < billed:
                bad.append(f"pause {pause}: dossiers count {counted} but the providers billed {billed}")
            over = {d: b["spent_units"] for d, b in bodies.items() if b["spent_units"] > 80}
            if over:
                bad.append(f"pause {pause}: a build spent over 80 across the restart {over}")
            for d, b in bodies.items():
                if b["spent_units"] < seen_spent[d]:
                    bad.append(f"pause {pause} {d}: spend fell {seen_spent[d]} -> {b['spent_units']}")
                exact = [c for c in log if c["query"] == d and c["method"] == "search" and c["status"] == 200]
                research = [c for c in log if c["method"] == "research" and d in c["query"] and c["cost"]]
                if len(research) > 2:
                    bad.append(f"pause {pause} {d}: {len(research)} paid research runs across one build")
            if batch:
                view = svc.get(f"/batches/{batch}", token).json()
                if view["state"] != "done" or view["spent_units"] > budget or billed > budget \
                        or view["spent_units"] < billed or view["spent_units"] != counted:
                    bad.append(f"pause {pause}: batch {view['state']} spent {view['spent_units']} (billed {billed}, "
                               f"dossiers {counted}, budget {budget})")
                r = svc.post("/batches", token, idem=idem, json={"domains": DOMAINS, "budget_units": budget})
                if r.status_code != 200 or r.json() != created:
                    bad.append(f"pause {pause}: replay of the batch {r.status_code} {r.text[:150]}")
            notes.append((pause, billed, counted, sorted({b["state"] for b in bodies.values()})))
            mock.reset()
            for d in DOMAINS:
                before = svc.dossier(token, d)["spent_units"]
                if svc.refresh(token, d).status_code != 202:
                    bad.append(f"pause {pause} {d}: refresh refused after the restart")
                    continue
                after = svc.settle(token, d, 60)
                if after["state"] != "ready" or after["spent_units"] <= before:
                    bad.append(f"pause {pause} {d}: refresh after restart {after['state']}")
        print(f"     {kind} budget {budget}: (pause, billed, counted, states) {notes}")
        check(f"kill while {kind} run" + (f" (budget {budget})" if budget else ""), bad)
    mock.reset()
    for line in svc.server_errors:
        check("no 5xx", [line])
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
