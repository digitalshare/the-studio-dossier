"""Stage 3 restarts: SIGKILL the service container, start it again on the same filesystem.

    python probe_s3_restart.py CONTAINER [--service URL] [--mock URL] [--rounds N]

CONTAINER is a running container this seat started (docker kill, then docker start).
1. Idle after builds: every read, sign-in, token, replay and the clock are as before; a feed
   entry added afterwards has a larger seq than all earlier ones.
2. Killed the instant a write is acknowledged (signup, login, reset, clock, import, a build
   seen ready): the write is still there.
3. Killed while builds run, at several moments: the service comes back healthy, answers every
   read without a 5xx, keeps earlier builds' answers, and can build again.
"""
import json
import subprocess
import sys
import threading
import time

import httpx

import s3snapshot
from common import PASSWORD, Mock, Service, args_parser, fixture, key

DOMAINS = ["ashgrove-solar.test", "mosaic-freight.test", "quillmate.test", "ostrava-mobility.test",
           "brightwater-labs.test"]
T0, T1, T2 = "2026-03-01T09:00:00+00:00", "2026-05-01T09:00:00+00:00", "2026-07-01T09:00:00+00:00"
METHODS = ["search", "extract", "research"]


def docker(*args):
    subprocess.run(["docker", *args], check=True, capture_output=True, timeout=60)


def send_quietly(service, what, export):
    try:
        if what == "import":
            httpx.post(service + "/_test/import", json=export, timeout=20)
        else:
            httpx.post(service + "/_test/reset", json=fixture(), timeout=20)
    except httpx.HTTPError:
        pass


def all_domains(svc, token):
    out, offset = [], 0
    while True:
        body = svc.get(f"/dossiers?limit=200&offset={offset}", token).json()
        out += [d["domain"] for d in body["dossiers"]]
        if not body["has_more"]:
            return out
        offset += 200


def main():
    p = args_parser(__doc__)
    p.add_argument("container")
    p.add_argument("--rounds", type=int, default=8)
    p.add_argument("--stage", type=int, default=3, choices=(3, 4))
    a = p.parse_args()
    svc, mock = Service(a.service, timeout=20), Mock(a.mock, a.token)
    failed = []
    restarts = []

    def check(name, bad):
        print(("FAIL " if bad else "PASS ") + name, flush=True)
        for line in bad[:8]:
            print(f"     {line[:420]}")
        if bad:
            failed.append(name)

    def kill_and_start():
        docker("kill", "--signal", "KILL", a.container)
        started = time.monotonic()
        docker("start", a.container)
        while True:
            try:
                if httpx.get(a.service + "/health", timeout=2).status_code == 200:
                    break
            except httpx.HTTPError:
                pass
            assert time.monotonic() - started < 60, "not healthy 60 s after docker start"
            time.sleep(0.1)
        restarts.append(time.monotonic() - started)
        svc.c = svc._client()

    def build(token, domain, first=False):
        r = svc.create(token, domain) if first else svc.refresh(token, domain)
        assert r.status_code == 202, f"{domain} {r.status_code} {r.text[:200]}"
        return svc.settle(token, domain, 120)

    # ---- 1: idle after builds -------------------------------------------------------
    mock.reset(0)
    svc.reset(fixture())
    token = svc.login()
    r = svc.post("/auth/signup", json={"email": "new@example.com", "password": "long enough",
                                       "display_name": "Nia"})
    new_token = r.json()["token"]
    svc.clock(T0)
    idem = key()
    first = svc.req("POST", "/dossiers", token, idem=idem, json={"domain": DOMAINS[0]})
    svc.settle(token, DOMAINS[0], 120)
    for d in DOMAINS[1:]:
        build(token, d, True)
    mock.reset(1)
    svc.clock(T1)
    for d in DOMAINS:
        build(token, d)
    for provider in ("nimble", "tavily"):
        mock.fault(provider, METHODS, "error")
    build(token, DOMAINS[1])                       # a failed build: spend and state persist
    svc.create(token, "never-built.test")
    svc.settle(token, "never-built.test", 120)
    mock.reset(1)
    svc.clock(T2)
    before = s3snapshot.take(svc, token)
    feed_before = svc.get("/changes?limit=200", token).json().get("changes", [])
    kill_and_start()
    bad = s3snapshot.differences(before, s3snapshot.take(svc, token))
    for who, tok in (("fixture", token), ("signup", new_token)):
        if svc.get("/dossiers", tok).status_code != 200:
            bad.append(f"{who} token no longer works")
    for email, password in (("ada@example.com", PASSWORD), ("new@example.com", "long enough")):
        r = svc.post("/auth/login", json={"email": email, "password": password})
        if r.status_code != 200:
            bad.append(f"sign-in of {email}: {r.status_code}")
    mock.reset(0)
    again = svc.req("POST", "/dossiers", token, idem=idem, json={"domain": DOMAINS[0]})
    if (again.status_code, again.json()) != (200, first.json()):  # S1-099
        bad.append(f"replay {again.status_code} {again.text[:150]} != {first.status_code} {first.text[:150]}")
    reuse = svc.req("POST", "/dossiers", token, idem=idem, json={"domain": "other.test"})
    if reuse.status_code != 409:
        bad.append(f"key reused with another body after restart: {reuse.status_code}")
    if mock.log():
        bad.append("replay or reads made provider calls")
    changed = build(token, DOMAINS[1])
    if changed["researched_at"] != T2:
        bad.append(f"clock after restart: a new build is at {changed['researched_at']}, want {T2}")
    feed_after = svc.get("/changes?limit=200", token).json().get("changes", [])
    added = feed_after[len(feed_before):]
    if feed_after[:len(feed_before)] != feed_before or not added:
        bad.append(f"feed after restart: old entries changed or no new entry ({len(added)} new)")
    elif min(e["seq"] for e in added) <= max((e["seq"] for e in feed_before), default=0):
        bad.append("a new entry's seq is not larger than every earlier one")
    print(f"     snapshot: {len(before)} read answers, {len(feed_before)} feed entries before the kill")
    check("idle restart keeps every answer, account, token, replay, feed seq and the clock", bad)

    # ---- 2: killed the instant a write is acknowledged ------------------------------
    bad = []
    for i in range(a.rounds):
        email = f"r{i}@example.com"
        r = svc.post("/auth/signup", json={"email": email, "password": "long enough", "display_name": "R"})
        assert r.status_code in (200, 201), r.text
        kill_and_start()
        if svc.get("/dossiers", r.json()["token"]).status_code != 200:
            bad.append(f"round {i}: signup token lost")
        login = svc.post("/auth/login", json={"email": email, "password": "long enough"})
        if login.status_code != 200:
            bad.append(f"round {i}: signed-up account lost")
        else:
            kill_and_start()
            if svc.get("/dossiers", login.json()["token"]).status_code != 200:
                bad.append(f"round {i}: login token lost")
    check(f"kill right after signup and login, {a.rounds} rounds", bad)
    bad = []
    for i in range(a.rounds):
        mock.reset(i % 2)
        stamp = f"2026-08-{i + 1:02d}T09:00:00+00:00"
        assert svc.clock(stamp).status_code == 204
        kill_and_start()
        idem = key()
        r = svc.req("POST", f"/dossiers/{DOMAINS[2]}/refresh", token, idem=idem)
        assert r.status_code == 202, r.text
        body = svc.settle(token, DOMAINS[2], 120)
        feed = svc.get("/changes?limit=200", token).json()
        history = svc.get(f"/dossiers/{DOMAINS[2]}/history", token).json()
        kill_and_start()
        if body["researched_at"] != stamp:
            bad.append(f"round {i}: clock set just before the kill was lost ({body['researched_at']})")
        if svc.dossier(token, DOMAINS[2]) != body:
            bad.append(f"round {i}: a build seen ready is lost or changed")
        if svc.get("/changes?limit=200", token).json() != feed:
            bad.append(f"round {i}: feed changed")
        if svc.get(f"/dossiers/{DOMAINS[2]}/history", token).json() != history:
            bad.append(f"round {i}: history changed")
        replay = svc.req("POST", f"/dossiers/{DOMAINS[2]}/refresh", token, idem=idem)
        if (replay.status_code, replay.json()) != (200, r.json()):
            bad.append(f"round {i}: replay {replay.status_code} {replay.text[:120]}")
    check(f"kill right after clock and after a build is seen ready, {a.rounds} rounds", bad)
    bad = []
    export = svc.get("/_test/export").json()
    state = s3snapshot.take(svc, token)
    svc.reset(fixture())
    kill_and_start()
    fresh = svc.login()
    if svc.get("/dossiers", fresh).json()["dossiers"] or svc.get("/dossiers", token).status_code != 401 \
            or svc.get("/changes", fresh).json().get("changes", []):
        bad.append("state from before the reset came back after a kill")
    assert svc.post("/_test/import", json=export).status_code == 204
    kill_and_start()
    bad += s3snapshot.differences(state, s3snapshot.take(svc, token))
    check("kill right after reset and after import", bad)

    # ---- 3: killed while builds run ---------------------------------------------------
    bad = []
    for i, pause in enumerate((0.0, 0.05, 0.2, 0.5, 1.0, 2.0, 3.0, 4.5)[:a.rounds]):
        mock.reset(i % 2)
        for provider in ("nimble", "tavily"):
            mock.fault(provider, METHODS, "delay", 0.8)
        svc.clock(f"2026-09-{i + 1:02d}T09:00:00+00:00")
        kept = {d: svc.get(f"/dossiers/{d}/history", token).json() for d in DOMAINS}
        feed = svc.get("/changes?limit=200", token).json().get("changes", [])
        sent = {}
        for d in DOMAINS:
            idem = key()
            r = svc.req("POST", f"/dossiers/{d}/refresh", token, idem=idem)
            sent[d] = (idem, r.status_code, r.json())
        time.sleep(pause)
        served = {d: svc.dossier(token, d)["spent_units"] for d in DOMAINS}
        was_building = {d for d in DOMAINS if svc.dossier(token, d)["state"] == "building"}
        kill_and_start()
        time.sleep(1.5)  # calls the killed process had sent are answered (0.8 s delay) and logged
        before_replays = len(mock.log())
        time.sleep(0.5)
        restarted_calls = len(mock.log()) - before_replays
        if restarted_calls:
            bad.append(f"pause {pause}: {restarted_calls} provider calls from the restarted service by itself")
        mock.reset(i % 2)
        for d, (idem, status, answer) in sent.items():
            r = svc.req("POST", f"/dossiers/{d}/refresh", token, idem=idem)
            if (r.status_code, r.json()) != (200, answer):
                bad.append(f"pause {pause} {d}: replay of the interrupted request {r.status_code} {r.text[:150]}")
            now_spent = svc.dossier(token, d)["spent_units"]
            if now_spent < served[d]:
                bad.append(f"pause {pause} {d}: spent_units fell {served[d]} -> {now_spent} (G-09)")
        time.sleep(0.3)
        if mock.log():
            bad.append(f"pause {pause}: a replay or the restart made provider calls: {len(mock.log())}")
        now = svc.get("/changes?limit=200", token).json().get("changes", [])
        if now[:len(feed)] != feed:
            bad.append(f"pause {pause}: earlier feed entries changed")
        seqs = [e["seq"] for e in now]
        if seqs != sorted(set(seqs)):
            bad.append(f"pause {pause}: seq not unique ascending {seqs[-6:]}")
        for d in DOMAINS:
            history = svc.get(f"/dossiers/{d}/history", token).json().get("fields", {})
            for f, entries in kept[d].get("fields", {}).items():
                if history[f][:len(entries)] != entries:
                    bad.append(f"pause {pause} {d} {f}: earlier history changed")
        for d in DOMAINS:
            try:
                body = svc.settle(token, d, 60)
            except AssertionError as exc:
                bad.append(f"pause {pause}: {exc}")
                continue
            want = "failed" if a.stage == 4 and d in was_building else "ready"
            if body["state"] != want and not (a.stage == 4 and body["state"] == "ready"):  # H-12 replaces G-09
                bad.append(f"pause {pause} {d}: state {body['state']}, want ready (it was ready before)")
            after = build(token, d)
            if after["state"] != "ready":
                bad.append(f"pause {pause} {d}: cannot build after the restart ({after['state']})")
        entries = svc.get("/changes?limit=200", token).json().get("changes", [])
        changes = [(e["domain"], e["field"], e["learned_at"]) for e in entries]
        if len(changes) != len(set(changes)):
            bad.append(f"pause {pause}: a change appears twice in the feed")
    check("kill while builds run, then rebuild", bad)

    # ---- 4: kills during startup, and in the middle of an import or reset -------------
    bad = []
    mock.reset()
    svc.clock("2026-10-01T09:00:00+00:00")
    state = s3snapshot.take(svc, token)
    for pause in (0.0, 0.05, 0.1, 0.15, 0.2, 0.25, 0.3, 0.4):
        docker("kill", "--signal", "KILL", a.container)
        docker("start", a.container)
        time.sleep(pause)
    kill_and_start()
    bad += [f"after kills during startup: {x}" for x in s3snapshot.differences(state, s3snapshot.take(svc, token))]
    check("repeated kills during startup keep every answer", bad)
    bad = []
    big = svc.get("/_test/export").json()
    template = next(d for d in big["state"]["dossiers"] if d["domain"] == DOMAINS[0])
    padded = json.loads(json.dumps(big))
    for i in range(300):
        clone = json.loads(json.dumps(template))
        clone["id"], clone["domain"] = f"d_pad_{i:03d}", f"pad-{i:03d}.test"
        padded["state"]["dossiers"].append(clone)
    r = svc.post("/_test/import", json=padded)
    if r.status_code != 204:
        print(f"     (padded export not accepted: {r.status_code} {r.text[:200]}; importing the plain one)")
        padded = big
        assert svc.post("/_test/import", json=padded).status_code == 204
    outcomes = {}
    for pause in (0.005, 0.02, 0.04, 0.06, 0.09, 0.13, 0.2, 0.3):
        for what in ("import", "reset"):
            assert svc.post("/_test/import", json=padded).status_code == 204
            token_ok = svc.get("/dossiers?limit=1", token).status_code == 200
            assert token_ok
            sender = threading.Thread(target=send_quietly, args=(a.service, what, padded))
            sender.start()
            time.sleep(pause)
            kill_and_start()
            sender.join(30)
            listing = svc.get("/dossiers?limit=1", token)
            if what == "import":
                whole = listing.status_code == 200 and svc.get(f"/dossiers/{DOMAINS[0]}/history", token).status_code == 200
                if not whole:
                    bad.append(f"kill {pause}s into an import: neither old nor new state ({listing.status_code})")
                count = len(all_domains(svc, token))
                if count != len(padded["state"]["dossiers"]):
                    bad.append(f"kill {pause}s into an import of the same state: {count} dossiers")
                outcomes.setdefault(what, set()).add(listing.status_code)
            else:
                old_state = listing.status_code == 200 and len(all_domains(svc, token)) == len(padded["state"]["dossiers"])
                fresh_token = svc.post("/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
                new_state = listing.status_code == 401 and fresh_token.status_code == 200 \
                    and svc.get("/dossiers", fresh_token.json()["token"]).json()["dossiers"] == []
                if not (old_state or new_state):
                    bad.append(f"kill {pause}s into a reset: half a state (list {listing.status_code})")
                outcomes.setdefault(what, set()).add("old" if old_state else "new")
    print(f"     {len(padded['state']['dossiers'])} dossiers; outcomes seen: { {k: sorted(map(str, v)) for k, v in outcomes.items()} }")
    check("kill in the middle of an import or a reset leaves one whole state", bad)

    mock.reset()
    for line in svc.server_errors:
        check("no 5xx", [line])
    print(f"restarts: {len(restarts)}, slowest return to health {max(restarts):.1f}s")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
