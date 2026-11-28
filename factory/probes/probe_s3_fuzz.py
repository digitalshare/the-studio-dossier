"""S3-111 and S3-104.

    python probe_s3_fuzz.py CONTAINER --service S3 --source1 S1 --source2 S2 [--cases N] [--seed K]

S3-104: stage-1 export -> stage-2 import -> stage-2 export -> stage-3: one build.
S3-111: single-leaf and structural damage to a real stage-3 export. Each import is 422 and
changes nothing, or 204; never a 5xx. After a 204 every read answers below 500, and the
container, killed and started, comes up and answers the same.
"""
import copy
import json
import random
import subprocess
import sys
import time

import httpx

from common import Mock, Service, args_parser, fixture

DOMAINS = ["mosaic-freight.test", "quillmate.test", "ferncliff-foods.test"]
T = ["2026-03-01T09:00:00+00:00", "2026-04-01T09:00:00+00:00"]
BAD_VALUES = [None, True, False, 0, -1, 1.5, 10**30, "", " ", "x", "2026-02-30", "2026-13-01T00:00:00Z",
              "0001-01-01T00:00:00+23:00", "9999-12-31T23:59:59-23:00", [], {}, [None], {"a": 1},
              "\u0000", "\ud800", "a" * 5000]


def leaves(node, path=()):
    yield path, node
    if isinstance(node, dict):
        for k, v in node.items():
            yield from leaves(v, path + (k,))
    elif isinstance(node, list):
        for i, v in enumerate(node):
            yield from leaves(v, path + (i,))


def put(root, path, value):
    node = root
    for k in path[:-1]:
        node = node[k]
    node[path[-1]] = value


def reads(svc, token):
    paths = ["/dossiers?limit=200", "/changes?limit=200", "/_test/export"]
    listing = svc.get("/dossiers?limit=200", token)
    domains = [d.get("domain") for d in listing.json().get("dossiers", [])] if listing.status_code == 200 else DOMAINS
    for d in domains[:6]:
        paths += [f"/dossiers/{d}", f"/dossiers/{d}/history", f"/dossiers/{d}?as_of={T[0].replace('+', '%2B')}",
                  f"/dossiers/{d}?as_of=2099-01-01T00:00:00Z", f"/dossiers/{d}/values?true_at=2026-03-01",
                  f"/dossiers/{d}/values?true_at=1900-01-01"]
    out = {}
    for path in paths:
        try:
            r = svc.get(path, token)
            out[path] = (r.status_code, r.content)
        except httpx.HTTPError as exc:
            out[path] = (599, str(exc).encode())
    return out


def main():
    p = args_parser(__doc__)
    p.add_argument("container")
    p.add_argument("--source1", required=True)
    p.add_argument("--source2", required=True)
    p.add_argument("--cases", type=int, default=700)
    p.add_argument("--seed", type=int, default=11)
    a = p.parse_args()
    rng = random.Random(a.seed)
    svc, mock = Service(a.service, timeout=20), Mock(a.mock, a.token)
    failed = []

    def check(name, bad):
        print(("FAIL " if bad else "PASS ") + name, flush=True)
        for line in list(dict.fromkeys(bad))[:12]:
            print(f"     {line[:500]}")
        if bad:
            failed.append(name)

    # ---- S3-104 ---------------------------------------------------------------------------
    one, two = Service(a.source1, timeout=20), Service(a.source2, timeout=20)
    mock.reset(0)
    one.reset(fixture())
    token = one.login()
    one.clock(T[0])
    for d in DOMAINS:
        one.create(token, d)
        one.settle(token, d, 120)
    two.reset(fixture())
    bad = []
    r = two.post("/_test/import", json=one.get("/_test/export").json())
    if r.status_code != 204:
        bad.append(f"stage 2 import {r.status_code}")
    chained = two.get("/_test/export").json()
    svc.reset(fixture())
    r = svc.post("/_test/import", json=chained)
    if r.status_code != 204:
        bad.append(f"stage 3 import {r.status_code} {r.text[:200]}")
    else:
        for d in DOMAINS:
            body = svc.dossier(token, d)
            history = svc.get(f"/dossiers/{d}/history", token).json()["fields"]
            for f, field in body["fields"].items():
                known = field["value"] is not None
                got = [(e["type"], e["true_from"]) for e in history[f]]
                if got != ([("initial", None)] if known else []):
                    bad.append(f"{d} {f}: history {got}")
                if field["true_from"] is not None or any(c["true_from"] is not None for c in field["candidates"]):
                    bad.append(f"{d} {f}: a true_from appeared from state that records no date")
            if svc.get(f"/dossiers/{d}", token, params={"as_of": T[0]}).status_code != 200 or \
                    svc.get(f"/dossiers/{d}", token, params={"as_of": "2026-03-01T08:59:59Z"}).status_code != 404:
                bad.append(f"{d}: as_of around the one build")
        if svc.get("/changes", token).json()["changes"]:
            bad.append("feed not empty")
    check("S3-104 stage 1 -> stage 2 -> stage 3 counts as one build", bad)

    # ---- S3-111 ---------------------------------------------------------------------------
    mock.reset(0)
    svc.reset(fixture())
    token = svc.login()
    for epoch, stamp in enumerate(T):
        mock.reset(epoch)
        svc.clock(stamp)
        for d in DOMAINS:
            (svc.create if epoch == 0 else svc.refresh)(token, d)
            svc.settle(token, d, 120)
    good = svc.get("/_test/export").json()
    spots = [path for path, _ in leaves(good) if path]
    shapes = {}  # one representative per shape first, then random ones
    for path in spots:
        shapes.setdefault(tuple("#" if isinstance(k, int) else k for k in path), []).append(path)
    plan = [(rng.choice(paths), value) for paths in shapes.values() for value in rng.sample(BAD_VALUES, 5)]
    rng.shuffle(plan)
    plan = plan[:a.cases]
    while len(plan) < a.cases:
        plan.append((rng.choice(spots), rng.choice(BAD_VALUES)))
    assert svc.post("/_test/import", json=good).status_code == 204
    baseline = reads(svc, token)
    counts, bad, accepted = {}, [], []
    for n, (path, value) in enumerate(plan):
        case = copy.deepcopy(good)
        kind = rng.random()
        if kind < 0.08:                                   # delete instead of replace
            node = case
            for k in path[:-1]:
                node = node[k]
            del node[path[-1]]
            label = f"delete {'.'.join(map(str, path))}"
        elif kind < 0.12 and isinstance(path[-1], int):   # duplicate a list item
            node = case
            for k in path[:-1]:
                node = node[k]
            node.append(copy.deepcopy(node[path[-1]]))
            label = f"duplicate {'.'.join(map(str, path))}"
        else:
            put(case, path, value)
            label = f"{'.'.join(map(str, path))} = {str(value)[:40]!r}"
        try:
            r = svc.post("/_test/import", content=json.dumps(case).encode(), headers={"Content-Type": "application/json"})
        except httpx.HTTPError as exc:
            bad.append(f"{label}: transport error {exc}")
            continue
        counts[r.status_code] = counts.get(r.status_code, 0) + 1
        if r.status_code >= 500:
            bad.append(f"{label}: import {r.status_code}")
        elif r.status_code == 204:
            after = reads(svc, token if svc.get("/dossiers", token).status_code == 200 else None)
            broken = {k: v[0] for k, v in after.items() if v[0] >= 500}
            if broken:
                bad.append(f"{label}: accepted (204), then {broken}")
            accepted.append((label, case))
            assert svc.post("/_test/import", json=good).status_code == 204, "cannot restore"
        elif r.status_code not in (400, 422):
            bad.append(f"{label}: {r.status_code}")
        elif n % 25 == 0 and reads(svc, token) != baseline:
            bad.append(f"{label}: refused import changed an answer")
    if reads(svc, token) != baseline:
        bad.append("after all cases the answers differ from before")
    check(f"S3-111 {len(plan)} damaged imports: {dict(sorted(counts.items()))}; never 5xx, refused ones change nothing", bad)

    groups = {}
    for label, _ in accepted:
        where, _, what = label.partition(" = ")
        shape = ".".join("#" if part.isdigit() else part for part in where.split("."))
        groups.setdefault(shape, set()).add(what[:18] if what else "(deleted/duplicated)")
    print(f"     accepted (204) by damaged place, {len(groups)} places:")
    for shape in sorted(groups):
        print(f"       {shape}: {sorted(groups[shape])[:7]}")

    # accepted damaged states must also take writes: sign-in, sign-up, a refresh, export, re-import
    bad, tried = [], 0
    for label, case in accepted:
        body = json.dumps(case).encode()
        assert svc.post("/_test/import", content=body, headers={"Content-Type": "application/json"}).status_code == 204
        tried += 1
        seen = len(svc.server_errors)
        mock.reset(0)
        try:
            login = svc.post("/auth/login", json={"email": "ada@example.com", "password": "correct horse"})
            svc.post("/auth/signup", json={"email": "z@example.com", "password": "long enough", "display_name": "Z"})
            use = login.json()["token"] if login.status_code == 200 else token
            listing = svc.get("/dossiers?limit=200", use)
            if listing.status_code == 200 and listing.json()["dossiers"]:
                domain = listing.json()["dossiers"][0]["domain"]
                r = svc.refresh(use, domain)
                if r.status_code == 202:
                    state = svc.settle(use, domain, 30)["state"]
                    if state != "ready":
                        bad.append(f"{label}: accepted, then a refresh of {domain} ended {state}")
            exported = svc.get("/_test/export")
            if exported.status_code == 200:
                again = svc.post("/_test/import", content=exported.content, headers={"Content-Type": "application/json"})
                if again.status_code != 204:
                    bad.append(f"{label}: accepted, but the service's own export of it is refused "
                               f"({again.status_code} {again.text[:160]})")
        except (httpx.HTTPError, AssertionError, KeyError, ValueError) as exc:
            bad.append(f"{label}: accepted, then {type(exc).__name__}: {str(exc)[:200]}")
        for line in svc.server_errors[seen:]:
            bad.append(f"{label}: accepted, then {line}")
    check(f"{tried} accepted damaged states take sign-in, sign-up, refresh, export and re-import", bad)

    # accepted damaged states must survive a kill: the service starts and answers the same
    bad = []
    sample = rng.sample(accepted, min(25, len(accepted)))
    for label, case in sample:
        assert svc.post("/_test/import", content=json.dumps(case).encode(),
                        headers={"Content-Type": "application/json"}).status_code == 204
        use = token if svc.get("/dossiers", token).status_code == 200 else None
        before = reads(svc, use)
        subprocess.run(["docker", "kill", "--signal", "KILL", a.container], check=True, capture_output=True)
        subprocess.run(["docker", "start", a.container], check=True, capture_output=True)
        started = time.monotonic()
        up = False
        while time.monotonic() - started < 30:
            try:
                if httpx.get(a.service + "/health", timeout=2).status_code == 200:
                    up = True
                    break
            except httpx.HTTPError:
                time.sleep(0.2)
        if not up:
            bad.append(f"{label}: accepted, then the container did not start again (S3-113)")
            break
        svc.c = svc._client()
        after = reads(svc, use)
        changed = [k for k in before if before[k] != after.get(k)]
        if changed:
            bad.append(f"{label}: answers differ after restart: {changed[:3]} "
                       f"{before[changed[0]][0]}->{after[changed[0]][0]}")
    check(f"accepted damaged states survive a kill ({len(sample)} of {len(accepted)} accepted cases)", bad)
    mock.reset()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
