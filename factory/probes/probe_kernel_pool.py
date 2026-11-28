"""The shared kernel pool (S2-014, S2-015, S2-020): sessions are released when idle, and a
build cancelled while its pages load (reset, import, a deadline) does not keep its session.

    python probe_kernel_pool.py --service URL --mock URL      # service with KERNEL_* set

Open sessions are counted from outside: the mock allows four, so the number of extra
sessions this probe can open (and deletes at once) is 4 minus those the service holds.
"""
import sys
import time

import httpx

from common import Mock, Service, args_parser, fixture

DOMAINS = ["ashgrove-solar.test", "brightwater-labs.test", "corvid-security.test",
           "mosaic-freight.test"]


def main():
    p = args_parser(__doc__)
    p.add_argument("--via", choices=("reset", "import"), default="reset", help="what cancels the builds")
    a = p.parse_args()
    svc, mock = Service(a.service, timeout=20), Mock(a.mock, a.token)
    kernel = httpx.Client(base_url=a.mock + "/kernel", timeout=40)
    failed = 0

    def check(name, bad):
        nonlocal failed
        failed += bool(bad)
        print(("FAIL " if bad else "PASS ") + name, flush=True)

    def held():
        """How many of the four sessions somebody else holds."""
        mine = []
        for _ in range(4):
            r = kernel.post("/browsers", json={})
            if r.status_code != 200:
                break
            mine.append(r.json()["session_id"])
        for session in mine:
            kernel.delete(f"/browsers/{session}")
        return 4 - len(mine)

    def build(domain, wait=40):
        token = svc.login()
        started = time.monotonic()
        r = svc.create(token, domain)
        assert r.status_code == 202, r.text
        while True:
            body = svc.dossier(token, domain)
            took = time.monotonic() - started
            if body["state"] != "building" or took > wait:
                break
            time.sleep(0.2)
        calls = mock.log()
        loads = sum(c["method"] == "load" and c["status"] == 200 for c in calls)
        renders = sum(c["method"] == "extract" and c["status"] == 200 for c in calls)
        print(f"     {domain}: {body['state']} after {took:.1f}s, {body['spent_units']} units, "
              f"kernel loads {loads}, renders {renders}")
        return body, took, loads

    # control: normal builds, then idle
    mock.reset()
    svc.reset(fixture())
    _, _, loads = build(DOMAINS[0])
    check("a quiet build reads through kernel", [] if loads else ["no kernel load"])
    now = held()
    time.sleep(24)
    after = held()
    print(f"     sessions held right after the build: {now}; after 24 s idle: {after}")
    check("sessions are released after 20 s idle (S2-015)", [] if after == 0 else [after])

    # cancel builds while their pages are loading: reset once the first pages have loaded
    worst = 0
    for round_, loads_before in enumerate((1, 6, 12, 20, 30), 1):
        mock.reset()
        svc.reset(fixture())
        time.sleep(0.5)
        token = svc.login()
        for domain in DOMAINS:
            svc.create(token, domain)
        deadline = time.monotonic() + 10
        while time.monotonic() < deadline and sum(c["method"] == "load" for c in mock.log()) < loads_before:
            time.sleep(0.02)
        seen = sum(c["method"] == "load" for c in mock.log())
        if a.via == "import":
            empty = {"track": "dossier", "format_version": 1,
                     "state": {k: [] for k in ("users", "tokens", "dossiers", "responses")}}
            r = svc.post("/_test/import", json=empty)  # cancels the running builds
            assert r.status_code == 204, r.text
            time.sleep(0.2)
        else:
            svc.reset(fixture())  # cancels the running builds
        time.sleep(25)  # past the 20 s idle release, short of the vendor's 60 s timeout
        still = held()
        worst = max(worst, still)
        print(f"     round {round_}: reset after {seen} page loads; sessions still held 25 s later: {still}",
              flush=True)
    check("no session stays held after builds are cancelled mid-load (S2-015)",
          [] if worst == 0 else [worst])

    # afterwards the web is healthy again: a build must finish as before
    mock.reset()  # ends every session on the vendor's side and clears the faults
    svc.reset(fixture())
    body, took, loads = build(DOMAINS[0], wait=60)
    check("after cancelled builds, a new build with a healthy web ends ready within 10 s (S2-127)",
          [] if body["state"] == "ready" and took <= 10 else [body["state"], took])
    check("and it still reads through kernel", [] if loads else ["no kernel load"])
    if body["state"] == "building":  # how long does the damage last?
        token = svc.login()
        started = time.monotonic()
        body = svc.settle(token, DOMAINS[0], 320)
        print(f"     that build ended {body['state']} after {time.monotonic() - started + took:.0f}s, "
              f"{body['spent_units']} units")
        for domain in DOMAINS[1:3]:
            _, took, _ = build(domain, wait=30)
            check(f"a later build ({domain}) ends within 10 s", [] if took <= 10 else [took])
    mock.reset()
    for line in svc.server_errors:
        check("no 5xx " + line, [line])
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
