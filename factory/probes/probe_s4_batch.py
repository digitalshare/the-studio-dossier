"""Stage 4: batches and provider failure.

    python probe_s4_batch.py [--service URL] [--mock URL] [-k NAME]

READING Q5: "pages it has obtained" means pages whose browser text the build read; research
claims count through their cited page's browser text (ruling B-04/05).
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from common import Mock, Service, args_parser, fixture, key
from stage3 import read_routes
from stage4 import FIELDS4, Corpus4, choose4

METHODS = ["search", "extract", "research"]
PROBES = []


def probe(fn):
    PROBES.append(fn)
    return fn


class X:
    def __init__(self, a):
        self.a = a
        self.svc, self.mock = Service(a.service, timeout=30), Mock(a.mock, a.token)
        self.corpus = Corpus4(a.corpus)
        self.domains = sorted(self.corpus.companies)
        self.bad = []

    def start(self):
        self.mock.reset()
        self.svc.reset(fixture())
        self.token = self.svc.login()

    def ok(self, cond, what):
        if not cond:
            self.bad.append(what)

    def batch(self, domains, budget, idem=None, token=None, raw=None):
        return self.svc.post("/batches", token or self.token, idem=idem or key(),
                             json=raw if raw is not None else {"domains": domains, "budget_units": budget})

    def done(self, batch_id, seconds=300, token=None, others=False):
        end = time.monotonic() + seconds
        while True:
            r = self.svc.get(f"/batches/{batch_id}", token or self.token)
            assert r.status_code == 200, f"get batch {r.status_code} {r.text[:200]}"
            body = r.json()
            self.shape(body, others)
            if body["state"] != "running" or time.monotonic() > end:
                return body
            time.sleep(0.15)

    def shape(self, body, others=False):
        """``others``: other clients also build the listed domains, so a batch may be done
        while a listed dossier is building (S4-071, H-11: state follows its own builds)."""
        self.ok(set(body) >= {"batch_id", "state", "budget_units", "spent_units", "dossiers"}, f"batch shape {sorted(body)}")
        self.ok(body["spent_units"] <= body["budget_units"], f"spent over budget {body}")
        building = any(d["state"] == "building" for d in body["dossiers"])
        allowed = ({"running", "done"} if building else {"done"}) if others else \
            {"running" if building else "done"}
        self.ok(body["state"] in allowed, f"state {body['state']} with {body['dossiers']}")

    def obtained_check(self, domain, body, log, label):
        """known exactly when the pages read support a value (single-build attribution)."""
        read = set(read_routes(log))
        cands = [c for u, v in self.corpus.versions(domain, 0).items() if u in read for c in v["candidates"]]
        for f in FIELDS4:
            want = choose4(f, [c for c in cands if c["field"] == f])
            got = body["fields"][f]
            if (got["status"] == "unknown") != (want["status"] == "unknown"):
                self.bad.append(f"{label} {domain} {f}: {got['status']} but the pages read give {want['status']} ({want['value']})")


@probe
def validation(x):
    x.start()
    d = x.domains[0]
    cases = [("no domains", {"budget_units": 100}), ("empty", {"domains": [], "budget_units": 100}),
             ("51", {"domains": [f"d{i}.test" for i in range(51)], "budget_units": 100}),
             ("bad entry", {"domains": [d, "not a domain"], "budget_units": 100}),
             ("same after normalisation", {"domains": [d, "WWW." + d.upper() + "."], "budget_units": 100}),
             ("no budget", {"domains": [d]})]
    for budget in (0, -1, 100001, "5", "100", True, False, 1.5, 100.0, None, [], {}, 10**30):
        cases.append((f"budget {budget!r}", {"domains": [d], "budget_units": budget}))
    reuse = key()
    for name, raw in cases:
        r = x.batch(None, None, idem=reuse, raw=raw)
        x.ok(r.status_code == 422 and r.json().get("error", {}).get("code") == "validation_failed",
             f"{name}: {r.status_code} {r.text[:150]}")
    for name, raw in (("domains string", {"domains": d, "budget_units": 100}),
                      ("domains number", {"domains": 5, "budget_units": 100}),
                      ("domains object", {"domains": {"a": d}, "budget_units": 100}),
                      ("entry not a string", {"domains": [d, 1], "budget_units": 100}),
                      ("bad types both", {"domains": "x", "budget_units": "y"})):
        r = x.batch(None, None, idem=reuse, raw=raw)
        x.ok(r.status_code == 400, f"H-07 {name}: {r.status_code} {r.text[:120]}")
    r = x.batch(None, None, idem=reuse, raw={"domains": [d], "budget_units": 100.0})
    x.ok(r.status_code == 422, f"H-07 100.0: {r.status_code}")
    r = x.svc.post("/batches", x.token, idem=reuse, content=b'{"domains": ["%s"], "budget_units": 1e2}' % d.encode(),
                   headers={"Content-Type": "application/json"})
    x.ok(r.status_code == 422, f"H-07 1e2: {r.status_code}")
    r = x.svc.post("/batches", x.token, json={"domains": [d], "budget_units": 100})
    x.ok(r.status_code == 400 and r.json()["error"]["code"] == "missing_idempotency_key", f"no key: {r.status_code} {r.text[:120]}")
    x.ok(x.svc.post("/batches", idem=key(), json={"domains": [d], "budget_units": 100}).status_code == 401, "no token")
    r = x.svc.post("/batches", x.token, idem=key(), content=b"[1]", headers={"Content-Type": "application/json"})
    x.ok(r.status_code == 400, f"non-object body: {r.status_code}")
    x.ok(x.mock.log() == [], "rejected requests made provider calls")
    r = x.batch([d], 100, idem=reuse)
    x.ok(r.status_code == 202, f"a key whose requests all failed is reusable: {r.status_code} {r.text[:150]}")
    x.done(r.json()["batch_id"])
    fifty = [f"ghost-{i}.test" for i in range(50)]
    r = x.batch(fifty, 100000)
    x.ok(r.status_code == 202, f"50 domains: {r.status_code}")


@probe
def shape_order_idempotency_ownership(x):
    x.start()
    first = x.domains[0]
    x.svc.create(x.token, first)
    x.svc.settle(x.token, first, 60)
    x.mock.reset()
    given = [x.domains[2], "WWW." + x.domains[1].upper() + ".", first]
    idem = key()
    r = x.batch(given, 500, idem=idem)
    x.ok(r.status_code == 202, f"202: {r.status_code} {r.text[:200]}")
    created = r.json()
    x.shape(created)
    want = [x.domains[2], x.domains[1], first]
    x.ok([d["domain"] for d in created["dossiers"]] == want, f"order {created['dossiers']}")
    x.ok([d["state"] for d in created["dossiers"]] == ["building", "building", "ready"] and created["spent_units"] >= 0
         and created["state"] == "running", f"created {created}")
    done = x.done(created["batch_id"])
    log = x.mock.log()
    x.ok(done["spent_units"] == sum(c["cost"] for c in log), f"spent {done['spent_units']} vs log {sum(c['cost'] for c in log)}")
    x.ok(not any(c["method"] in ("search", "research") and first in (c["query"] or "") for c in log),
         "the existing dossier was researched")
    spent = sum(x.svc.dossier(x.token, d)["spent_units"] for d in want[:2])
    x.ok(spent == done["spent_units"], f"dossier spends {spent} != batch {done['spent_units']}")
    before = len(log)
    again = x.batch(given, 500, idem=idem)
    x.ok(again.status_code == 200 and again.json() == created, f"replay {again.status_code} {again.text[:200]} (S1-099/100)")
    x.ok(x.batch(given, 501, idem=idem).status_code == 409, "same key, other body is not 409")
    x.ok(len(x.mock.log()) == before, "replay or conflict made calls")
    bob = x.svc.login("bob@example.com")
    r = x.svc.get(f"/batches/{created['batch_id']}", bob)
    x.ok(r.status_code == 404 and r.json()["error"]["code"] == "not_found", f"other user {r.status_code}")
    x.ok(x.svc.get("/batches/b_nope", x.token).status_code == 404, "unknown batch")
    x.ok(x.svc.get(f"/batches/{created['batch_id']}").status_code == 401, "no token on GET")
    r = x.batch([first, x.domains[1]], 7)
    body = r.json()
    x.ok(r.status_code == 202 and body["state"] == "done" and body["spent_units"] == 0,
         f"all existing: {r.status_code} {body}")
    # H-11: another client's refresh does not make a batch that started nothing run
    x.mock.fault("nimble", METHODS, "delay", 2)
    assert x.svc.refresh(x.token, first).status_code == 202
    r = x.batch([first], 7)
    body = r.json()
    x.ok(r.status_code == 202 and body["state"] == "done" and body["spent_units"] == 0
         and [d["state"] for d in body["dossiers"]] == ["building"], f"existing, being refreshed: {body}")
    x.svc.settle(x.token, first, 90)
    x.mock.reset()


@probe
def budget_is_never_exceeded(x):
    for budget in (1, 2, 5, 9, 25, 26, 33, 40, 60, 80):
        x.start()
        d = "tidemark-energy.test"
        r = x.batch([d], budget)
        x.ok(r.status_code == 202, f"budget {budget}: {r.status_code}")
        done = x.done(r.json()["batch_id"])
        log = x.mock.log()
        units = sum(c["cost"] for c in log)
        x.ok(units <= budget and done["spent_units"] == units, f"budget {budget}: log {units}, spent {done['spent_units']}")
        body = x.svc.dossier(x.token, d)
        x.ok(body["spent_units"] == units, f"budget {budget}: dossier {body['spent_units']} vs {units}")
        x.ok(body["state"] in ("ready", "failed"), f"budget {budget}: state {body['state']}")
        if body["state"] == "ready":
            x.obtained_check(d, body, log, f"budget {budget}")
        known = sum(v["value"] is not None for v in body["fields"].values())
        print(f"     budget {budget:3}: spent {units:3}, {body['state']}, {known} of 8 fields known")
    for budget in (50, 200, 400):
        x.start()
        r = x.batch(x.domains, budget)
        done = x.done(r.json()["batch_id"])
        units = sum(c["cost"] for c in x.mock.log())
        spends = [x.svc.dossier(x.token, d) for d in x.domains]
        x.ok(units <= budget and done["spent_units"] == units == sum(b["spent_units"] for b in spends),
             f"12 domains budget {budget}: log {units} spent {done['spent_units']} dossiers {sum(b['spent_units'] for b in spends)}")
        x.ok(all(b["spent_units"] <= 80 for b in spends), "a build over 80")
        print(f"     12 domains, budget {budget}: spent {units}; states {[d['state'] for d in done['dossiers']].count('ready')} ready; "
              f"known fields {sum(v['value'] is not None for b in spends for v in b['fields'].values())}")


@probe
def concurrent_batches_and_creates_run_one_build(x):
    x.start()
    x.mock.fault("nimble", METHODS, "delay", 0.5)
    ds = x.domains[:6]
    with ThreadPoolExecutor(14) as pool:
        batches = [pool.submit(x.batch, ds, 1000) for _ in range(4)]
        singles = [pool.submit(x.svc.create, x.token, d) for d in ds]
    results = [f.result() for f in batches]
    x.ok(all(r.status_code == 202 for r in results), f"batch codes {[r.status_code for r in results]}")
    x.ok(all(f.result().status_code in (200, 202) for f in singles), "create codes")
    done = [x.done(r.json()["batch_id"], others=True) for r in results if r.status_code == 202]
    for d in ds:
        x.svc.settle(x.token, d, 90)
    log = x.mock.log()
    for d in ds:
        n = sum(c["method"] == "search" and c["query"] == d and c["status"] == 200 for c in log)
        x.ok(n == 1, f"{d}: {n} builds (domain searches)")
    total = sum(x.svc.dossier(x.token, d)["spent_units"] for d in ds)
    x.ok(total == sum(c["cost"] for c in log), f"dossier spends {total} vs log")
    x.ok(sum(b["spent_units"] for b in done) <= total, "batches were charged more than was spent")


def expected_without(x, domain, research):
    versions = x.corpus.versions(domain, 0)
    if not research:  # pages only research can reach are out of reach
        versions = {u: v for u, v in versions.items() if x.corpus.page_at(u, 0).get("searchable", True)}
    cands = [c for v in versions.values() for c in v["candidates"]]
    return {f: choose4(f, [c for c in cands if c["field"] == f]) for f in FIELDS4}


@probe
def one_provider_failing(x):
    cases = [(p, METHODS + (["session"] if p in ("kernel", "browserbase") else [])) for p in ("tavily", "kernel", "browserbase")]
    cases.append(("nimble", ["research"]))
    for mode in ("error", "rate_limit"):
        for provider, methods in cases:
            x.start()
            methods = [m for m in methods]
            x.mock.fault(provider, methods + (["browse"] if provider == "browserbase" else []), mode)
            for d in ("tidemark-energy.test", "larkspur-health.test", "mosaic-freight.test"):
                started = time.monotonic()
                x.svc.create(x.token, d)
                body = x.svc.settle(x.token, d, 90)
                took = time.monotonic() - started
                x.ok(body["state"] == "ready", f"{provider} {mode}: {d} ended {body['state']}")
                want = expected_without(x, d, research=not (provider == "nimble"))
                missing = [(f, want[f]["value"]) for f in FIELDS4 if want[f]["value"] is not None and body["fields"][f]["value"] is None]
                x.ok(not missing, f"{provider} {methods} {mode} {d}: reachable fields unknown {missing}")
                x.ok(mode == "rate_limit" or took <= 10, f"{provider} {mode} {d}: {took:.1f}s")
                print(f"     {provider:11} {mode:10} {d:22} {body['state']} in {took:.2f}s")
            log = x.mock.log()
            x.ok(all(c["cost"] == 0 for c in log if c["status"] in (429, 500)), f"{provider}: a refused call cost units")
            x.ok(sum(c["cost"] for c in log) == sum(x.svc.dossier(x.token, d)["spent_units"] for d in
                 ("tidemark-energy.test", "larkspur-health.test", "mosaic-freight.test")), f"{provider}: spend != log")


@probe
def every_provider_failing(x):
    for mode in ("error", "rate_limit"):
        x.start()
        d = x.domains[0]
        x.svc.create(x.token, d)
        good = x.svc.settle(x.token, d, 60)
        for provider in ("nimble", "tavily"):
            x.mock.fault(provider, METHODS, mode)
        for provider in ("kernel", "browserbase"):
            x.mock.fault(provider, ["session"] + (["browse"] if provider == "browserbase" else []), mode)
        if mode == "rate_limit":
            continue        # a permanent rate limit answers every fourth try: not "every call fails"
        started = time.monotonic()
        x.svc.refresh(x.token, d)
        body = x.svc.settle(x.token, d, 90)
        took = time.monotonic() - started
        x.ok(body["state"] == "failed" and took <= 10, f"refresh with all failing: {body['state']} in {took:.1f}s")
        print(f"     every provider {mode}: refresh {body['state']} in {took:.2f}s")
        x.ok(body["spent_units"] == good["spent_units"], "refused calls cost units")
        x.ok({f: v["value"] for f, v in body["fields"].items()} == {f: v["value"] for f, v in good["fields"].items()},
             "a failed build changed the fields")
        started = time.monotonic()
        r = x.batch(x.domains[1:6], 500)
        done = x.done(r.json()["batch_id"])
        took = time.monotonic() - started
        x.ok(done["spent_units"] == 0 and all(i["state"] == "failed" for i in done["dossiers"]) and took <= 10,
             f"batch with all failing: {done} in {took:.1f}s")
        print(f"     every provider {mode}: batch of 5 {done['state']} in {took:.2f}s")


def main():
    p = args_parser(__doc__)
    p.add_argument("-k", default="")
    a = p.parse_args()
    failed = passed = 0
    for fn in PROBES:
        if a.k not in fn.__name__:
            continue
        x = X(a)
        try:
            fn(x)
        except Exception as exc:  # noqa: BLE001
            x.bad.append(f"crashed: {type(exc).__name__}: {str(exc)[:400]}")
        x.bad += [f"5xx {line}" for line in x.svc.server_errors]
        failed += bool(x.bad)
        passed += not x.bad
        print(("FAIL " if x.bad else "PASS ") + fn.__name__, flush=True)
        for line in list(dict.fromkeys(x.bad))[:14]:
            print(f"     {line}"[:420])
    Mock(a.mock, a.token).reset()
    print(f"stage-4 batch and fault probes: {passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
