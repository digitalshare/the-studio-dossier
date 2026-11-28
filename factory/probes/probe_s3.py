"""Stage 3: change over time, checked against stage3.py's model.

    python probe_s3.py gen NEW_DIR                      write the crafted corpus
    python probe_s3.py crafted DIR --service --mock     mock must serve DIR
    python probe_s3.py sample --service --mock          the sample corpus, epochs 0, 1, 0
    python probe_s3.py edges --service --mock           errors, paging, concurrency (sample)

A timeline of steps (clock, epoch) is played, one build at a time. After every step each
dossier's current answer, history, the whole feed, ?as_of= at every earlier build time and
/values over every date the evidence ever named are compared with the model.
Exit 1 on any difference. `--keep` leaves the state in place (for restart and upgrade runs).
"""
import json
import sys
import threading
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from common import Mock, Service, args_parser, fixture, key
from stage3 import (FIELDS3, Corpus3, Model, dossier_problems, feed_problems, history_problems,
                    instant, routed, values_problems)

METHODS = ["search", "extract", "research"]


# ---- the crafted corpus ------------------------------------------------------------------

def page(url, text, epochs, kind=None, published=None, effective=None):
    return {"url": url, "kind": kind, "epochs": epochs, "searchable": True,
            "published_at": published, "true_from": effective, "title": "Page", "text": text,
            "facts": {}, "lineage": {"canonical": None, "first_published_by": None,
                                     "registrant": url.split("/")[2]}}


def alder():
    n, d = "Alder Quay", "alder-quay.test"
    own = f"https://{d}"
    return {"domain": d, "names": [n], "pages": [
        # one URL: later date (change), emptied version, then an undated version
        page(f"{own}/about", f"{n} CEO Dana Ruiz leads the company.", [0], "own", effective="2024-01-10"),
        page(f"{own}/about", f"{n} CEO Lee Park leads the company.", [1], "own", effective="2026-03-20"),
        page(f"{own}/about", f"{n} makes pumps.", [2], "own", effective="2026-04-01"),
        page(f"{own}/about", f"{n} CEO Noor Haddad leads the company.", [3], "own"),
        # corrections: same date, then an earlier date
        page("https://filings-hub.test/alder-quay", f"{n} is based in Lisbon.", [0], "filing", effective="2023-05-01"),
        page("https://filings-hub.test/alder-quay", f"{n} is based in Porto.", [1], "filing", effective="2023-05-01"),
        page("https://filings-hub.test/alder-quay", f"{n} is based in Braga.", [2, 3], "filing", effective="2022-01-01"),
        # no dates at all: every difference is a change
        page("https://tradewire.test/alder-quay-money", f"{n} has raised $5M.", [0], "news"),
        page("https://tradewire.test/alder-quay-money", f"{n} has raised $6M.", [1, 2, 3], "news"),
        # true_from from published_at, in UTC
        page("https://oldpaper.test/alder-quay", f"{n} was founded in 2014.", [0, 1, 2, 3], "news",
             published="2025-02-01T01:00:00+05:00"),
        page("https://newpaper.test/alder-quay", f"{n} was founded in 2013.", [1], "news",
             published="2026-01-01T10:00:00Z"),
        page("https://registry-room.test/alder-quay", f"{n} was founded in 2012.", [2, 3], "filing",
             published="2026-02-01T00:00:00Z", effective="2020-01-01"),
        # executives: initial two; then mixed (change); then both corrected; then a new title
        page(f"{own}/finance", f"Ana Silva is the chief financial officer of {n}.", [0], "own", effective="2025-09-01"),
        page(f"{own}/finance", f"Ivy Chen is the chief financial officer of {n}.", [1], "own", effective="2026-03-25"),
        page(f"{own}/finance", f"Ivy Chang is the chief financial officer of {n}.", [2, 3], "own", effective="2026-03-25"),
        page(f"{own}/tech", f"{n} CTO: Ben Okafor.", [0], "own", effective="2025-10-01"),
        page(f"{own}/tech", f"{n} CTO: Benji Okafor.", [1], "own", effective="2025-10-01"),
        page(f"{own}/tech", f"{n} CTO: Benjamin Okafor.", [2, 3], "own", effective="2025-09-15"),
        page("https://tradewire.test/alder-quay-people", f"{n} CTO: Rival Person.", [1, 2], "news",
             published="2026-03-01T00:00:00Z"),
        page(f"{own}/operations", f"{n} COO Cleo Marsh runs daily work.", [3], "own"),
    ]}


def birch():
    n, d = "Birch Harbor", "birch-harbor.test"
    own = f"https://{d}"
    return {"domain": d, "names": [n], "pages": [
        page(f"{own}/about", f"{n} was founded in 2011.", [0, 1, 2, 3], "own"),
        page(f"{own}/team", f"{n} CEO Omar Diaz spoke.", [1, 2], "own", published="2026-03-10T00:00:00Z"),
        page(f"{own}/ops", f"{n} COO Pia Lund spoke.", [1, 2], "own", published="2026-03-10T00:00:00Z"),
        page(f"{own}/jobs", f"{n} employs 75 people.", [2], "own", effective="2026-04-20"),
    ]}


def cedar():
    n, d = "Cedar Inlet", "cedar-inlet.test"
    url = f"https://{d}/leader"
    return {"domain": d, "names": [n], "pages": [
        page(url, f"{n} CEO Abe Stone spoke.", [0], "own", effective="2020-01-01"),
        page(url, f"{n} CEO Bea Flint spoke.", [1], "own", effective="2022-01-01"),
        page(url, f"{n} CEO Cyrus Brook spoke.", [2], "own", effective="2021-01-01"),
        page(url, f"{n} CEO Dee Marsh spoke.", [3], "own"),
    ]}


def dune():   # its first build fails, so its first ready build is a later one
    n, d = "Dune Ferry", "dune-ferry.test"
    return {"domain": d, "names": [n], "pages": [
        page(f"https://{d}/about", f"{n} is based in Leiden.", [0, 1, 2, 3], "own", effective="2019-06-01")]}


def elm():   # only the executives are contested: /contested must not list anything
    n, d = "Elm Wharf", "elm-wharf.test"
    return {"domain": d, "names": [n], "pages": [
        page(f"https://{d}/about", f"{n} was founded in 2015.", [0, 1, 2, 3], "own"),
        page(f"https://{d}/tech", f"{n} CTO: Kai Moreno.", [0, 1, 2, 3], "own"),
        page("https://tradewire.test/elm-wharf", f"{n} CTO: Lena Vogt.", [0, 1, 2, 3], "news")]}


CRAFTED = [alder, birch, cedar, dune, elm]
# (label, clock, epoch, {domain or "*": "fail"})
STEPS = [("s0", "2026-03-01T09:00:00+00:00", 0, {"dune-ferry.test": "fail"}),
         ("s1", "2026-04-01T09:00:00+00:00", 1, {}),
         ("failed", "2026-04-15T09:00:00+00:00", 1, {"*": "fail"}),
         ("s2", "2026-05-01T09:00:00+00:00", 2, {}),
         ("s3 same time", "2026-05-01T09:00:00+00:00", 3, {}),
         ("s4 back", "2026-06-01T09:00:00+00:00", 0, {})]
SAMPLE_STEPS = [("e0", "2026-03-01T09:00:00+00:00", 0, {}), ("e1", "2026-05-01T09:00:00+00:00", 1, {}),
                ("e0 again", "2026-07-01T09:00:00+00:00", 0, {})]


def shifted(stamp, hours=2):
    """The same instant written with another offset."""
    moment = instant(stamp)
    from datetime import timedelta, timezone
    return moment.astimezone(timezone(timedelta(hours=hours))).isoformat()


class Run:
    model_class = Model                                  # probe_s4 swaps these two
    compare = staticmethod(dossier_problems)

    def __init__(self, a, corpus):
        self.a, self.corpus = a, corpus
        self.svc, self.mock = Service(a.service, timeout=15), Mock(a.mock, a.token)
        self.model = self.model_class()
        self.bad = []
        self.reads = 0
        self.mock.reset()
        self.svc.reset(fixture())
        self.token = self.svc.login()
        self.times = []

    def get(self, path, **params):
        self.reads += 1
        return self.svc.get(path, self.token, params=params or None)

    def build(self, domain, clock, epoch, fail, first):
        self.mock.reset(epoch)
        if fail:
            for provider in ("nimble", "tavily"):
                self.mock.fault(provider, METHODS, "error")
        before = 0 if first else self.svc.dossier(self.token, domain)["spent_units"]
        r = self.svc.create(self.token, domain) if first else self.svc.refresh(self.token, domain)
        assert r.status_code == 202, f"{domain}: {r.status_code} {r.text[:200]}"
        body = self.svc.settle(self.token, domain, 120)
        calls = self.mock.log()
        spent = body["spent_units"] - before
        if spent != sum(c["cost"] for c in calls) or spent > 80:
            self.bad.append(f"{domain}: spent {spent}, log {sum(c['cost'] for c in calls)}")
        if (body["state"] == "failed") != fail:
            self.bad.append(f"{domain}: state {body['state']} when fail={fail}")
        self.model.add(domain, clock, spent,
                       None if fail else routed(self.corpus.versions(domain, epoch), calls))

    def feed(self):
        entries, since = [], 0
        while True:
            r = self.get("/changes", since=since, limit=200)
            if r.status_code != 200:
                self.bad.append(f"GET /changes {r.status_code} {r.text[:150]}")
                return entries
            page_ = r.json()
            entries += page_["changes"]
            if not page_["has_more"]:
                return entries
            since = entries[-1]["seq"]

    def check(self, label, domains, grid=True):
        bad = []
        for d in domains:
            current = self.model.current(d)
            builds = self.model.dossiers[d]["builds"]
            if current:
                body = self.svc.dossier(self.token, d)
                bad += self.compare(body, current, sum(b["spent"] for b in builds), f"{d} current: ")
            r = self.get(f"/dossiers/{d}/history")
            if r.status_code != 200:
                bad.append(f"{d} history {r.status_code} {r.text[:150]}")
            else:
                bad += [f"{d} {p}" for p in history_problems(r.json(), self.model, d)]
            stamps = ["2026-02-01T00:00:00+00:00"] + sorted(set(self.times)) + ["2027-01-01T00:00:00Z"]
            stamps += [shifted(t) for t in sorted(set(self.times))] + [shifted(t, -7) for t in self.times[-1:]]
            for stamp in stamps:
                want = self.model.as_of(d, stamp)
                r = self.get(f"/dossiers/{d}", as_of=stamp)
                if want is None:
                    if r.status_code != 404:
                        bad.append(f"{d} as_of={stamp}: {r.status_code}, want 404")
                elif r.status_code != 200:
                    bad.append(f"{d} as_of={stamp}: {r.status_code} {r.text[:150]}")
                else:
                    body = r.json()
                    if body.get("state") != "ready":
                        bad.append(f"{d} as_of={stamp}: state {body.get('state')}")
                    bad += self.compare(body, want[0], want[1], f"{d} as_of={stamp}: ")
            if grid:
                for as_of in sorted(set(self.times)) + [None]:
                    effective = as_of or self.now
                    for day in self.model.true_at_dates(d):
                        want = self.model.values(d, day, effective)
                        params = {"true_at": day, **({"as_of": as_of} if as_of else {})}
                        r = self.get(f"/dossiers/{d}/values", **params)
                        if want is None:
                            if r.status_code != 404:
                                bad.append(f"{d} values {params}: {r.status_code}, want 404")
                        elif r.status_code != 200:
                            bad.append(f"{d} values {params}: {r.status_code} {r.text[:150]}")
                        else:
                            bad += [f"{d} {p}" for p in values_problems(r.json(), want, d, day, as_of)]
        bad += feed_problems(self.feed(), self.model)
        print(f"{'FAIL' if bad else 'PASS'} after step {label}: feed {len(self.model.feed)} entries "
              f"{ {t: sum(e['type'] == t for e in self.model.feed) for t in ('change', 'correction')} }, "
              f"{len(bad)} problems", flush=True)
        for line in bad[:60]:
            print(f"     {line[:420]}")
        self.bad += bad

    def play(self, steps):
        domains = sorted(self.corpus.companies)
        for i, (label, clock, epoch, faults) in enumerate(steps):
            assert self.svc.clock(clock).status_code == 204
            self.now = clock
            for d in domains:
                fail = "fail" in (faults.get(d), faults.get("*"))
                self.build(d, clock, epoch, fail, first=i == 0)
            self.times.append(clock)
            self.check(label, domains, grid=True)

    def finish(self):
        self.mock.reset()
        for line in self.svc.server_errors:
            self.bad.append("5xx " + line)
        if getattr(self, "print_all", False):
            for line in self.bad[:40]:
                print(f"     {line[:600]}")
        print(f"{self.reads} reads compared; {len(self.bad)} problems")
        sys.exit(1 if self.bad else 0)


# ---- errors, paging, concurrency ------------------------------------------------------------

def edges(a):
    run = Run(a, Corpus3(a.corpus))
    run.print_all = True
    svc, token = run.svc, run.token
    domains = sorted(run.corpus.companies)

    def expect(name, r, status, code=None):
        got = (r.status_code, r.json().get("error", {}).get("code") if r.status_code >= 400 else None)
        if got != (status, code):
            run.bad.append(f"{name}: got {got} {r.text[:150]}, want {(status, code)}")

    t0, t1 = SAMPLE_STEPS[0][1], SAMPLE_STEPS[1][1]
    svc.clock(t0)
    for d in domains:
        run.build(d, t0, 0, False, True)
    d = domains[0]
    for bad in ("yesterday", "2026-03-01", "2026-03-01T09:00:00", "", "2026-13-01T00:00:00Z",
                "2026-03-01T09:00:00+25:00", "1700000000"):
        expect(f"as_of={bad!r}", run.get(f"/dossiers/{d}", as_of=bad), 422, "validation_failed")
        expect(f"values as_of={bad!r}", run.get(f"/dossiers/{d}/values", true_at="2026-01-01", as_of=bad),
               422, "validation_failed")
    for bad in (None, "", "2026-3-1", "2026-13-01", "2026-02-30", "2026-01-01T00:00:00Z", "20260101", "x"):
        params = {} if bad is None else {"true_at": bad}
        expect(f"true_at={bad!r}", run.get(f"/dossiers/{d}/values", **params), 422, "validation_failed")
    for path, params in ((f"/dossiers/nope.test", {"as_of": t0}), ("/dossiers/nope.test/history", {}),
                         ("/dossiers/nope.test/values", {"true_at": "2026-01-01"}),
                         (f"/dossiers/{d}", {"as_of": "2026-02-28T23:59:59+00:00"}),
                         (f"/dossiers/{d}/values", {"true_at": "2026-01-01", "as_of": "2026-02-01T00:00:00Z"})):
        expect(f"404 {path} {params}", run.get(path, **params), 404, "not_found")
    for path in ("/changes", f"/dossiers/{d}/history", f"/dossiers/{d}/values?true_at=2026-01-01"):
        expect(f"no token {path}", svc.get(path), 401, "unauthenticated")
    for params in ({"since": "-1"}, {"since": "a"}, {"since": "1.5"}, {"since": ""}, {"limit": "0"},
                   {"limit": "201"}, {"limit": "x"}, {"limit": "-5"}):
        expect(f"changes {params}", run.get("/changes", **params), 422, "validation_failed")
    for raw, status in (("2026-03-01T09:00:00+00:00", 200), ("2026-03-01T09:00:00%2B00:00", 200),
                        ("2026-03-01T11:00:00+02:00", 200), ("2026-03-01 09:00:00+00:00", None),
                        ("2026-03-01T09:00:00++00:00", 422)):
        raw = raw.replace(" ", "%20")
        for path in (f"/dossiers/{d}?as_of={raw}", f"/dossiers/{d}/values?true_at=2026-01-01&as_of={raw}"):
            r = svc.get(path, token)
            if status and r.status_code != status:
                run.bad.append(f"G-02 raw {path}: {r.status_code}, want {status}")
    if run.get("/changes").json() != {"changes": [], "has_more": False}:
        run.bad.append("the feed is not empty after first builds")

    # concurrent refreshes of every dossier, five each, with readers on the feed
    assert svc.clock(t1).status_code == 204
    run.mock.reset(1)
    run.mock.fault("nimble", METHODS, "delay", 0.3)
    run.now = t1
    before = {x: svc.dossier(token, x)["spent_units"] for x in domains}
    snapshots, stop = [], threading.Event()

    def reader():
        client = Service(a.service, timeout=15)
        while not stop.is_set():
            r = client.get("/changes?limit=200", token)
            if r.status_code == 200:
                snapshots.append(r.json()["changes"])
            else:
                run.bad.append(f"feed read during builds: {r.status_code}")
            stop.wait(0.02)

    thread = threading.Thread(target=reader)
    thread.start()
    with ThreadPoolExecutor(30) as pool:
        codes = list(pool.map(lambda x: svc.req("POST", f"/dossiers/{x}/refresh", token, idem=key()).status_code,
                              [x for x in domains for _ in range(5)]))
    bodies = {x: svc.settle(token, x, 120) for x in domains}
    stop.set()
    thread.join()
    if set(codes) - {200, 202}:
        run.bad.append(f"concurrent refresh codes {sorted(set(codes))}")
    log = run.mock.log()
    served_by = {}
    for c in log:
        if c["status"] == 200 and c["method"] in ("extract", "load"):
            for item in c["served"]:
                served_by.setdefault(item["url"], set()).add(c["provider"])
    for x in domains:
        # builds ran together, and other companies' builds also read this one's pages, so the
        # log cannot say which route was this build's: take the provider the service names,
        # and require that it served that page
        named = {c["url"]: c["provider"] for f in bodies[x]["fields"].values() for c in f["candidates"]}
        for url, provider in named.items():
            if provider not in served_by.get(url, set()):
                run.bad.append(f"{x}: candidate provider {provider} never served {url}")
        versions = run.corpus.versions(x, 1)
        versions = {u: {"true_from": v["true_from"],
                        "candidates": [dict(c, provider=named.get(u, "nimble")) for c in v["candidates"]]}
                    for u, v in versions.items()}
        run.model.add(x, t1, bodies[x]["spent_units"] - before[x], versions)
    run.times += [t0, t1]
    final = run.feed()
    for snap in snapshots:
        if snap != final[:len(snap)]:
            run.bad.append(f"a feed read during the builds is not a prefix of the final feed ({len(snap)})")
            break
    # builds finished in some order: group the model's entries the way the feed numbered them
    order = list(dict.fromkeys(e["domain"] for e in final))
    run.model.feed.sort(key=lambda e: order.index(e["domain"]) if e["domain"] in order else len(order))
    problems = feed_problems(final, run.model)
    run.bad += problems
    print(f"concurrency: {len(codes)} refreshes, {len(snapshots)} feed reads, {len(final)} entries; "
          f"problems {len(problems)}")
    # paging
    walked, since = [], 0
    for _ in range(len(final) + 2):
        body = run.get("/changes", since=since, limit=1).json()
        walked += body["changes"]
        if body["has_more"] != (len(walked) < len(final)):
            run.bad.append(f"has_more {body['has_more']} after {len(walked)} of {len(final)}")
            break
        if not body["has_more"]:
            break
        since = walked[-1]["seq"]
    if walked != final:
        run.bad.append("paging by 1 does not give the whole feed")
    if len(final) > 50:
        body = run.get("/changes").json()
        if len(body["changes"]) != 50 or not body["has_more"]:
            run.bad.append("default limit is not 50")
    if final and run.get("/changes", since=final[-1]["seq"]).json() != {"changes": [], "has_more": False}:
        run.bad.append("since=last seq is not empty")
    for x in domains:
        r = run.get(f"/dossiers/{x}/history")
        run.bad += [f"{x} {p}" for p in history_problems(r.json(), run.model, x)] if r.status_code == 200 \
            else [f"{x} history {r.status_code}"]
    run.finish()


def main():
    p = args_parser(__doc__)
    p.add_argument("command", choices=("gen", "crafted", "sample", "edges"))
    p.add_argument("corpus_dir", nargs="?")
    a = p.parse_args()
    if a.command == "gen":
        out = Path(a.corpus_dir)
        out.mkdir(parents=True, exist_ok=False)
        for make in CRAFTED:
            company = make()
            (out / f"{company['domain']}.json").write_text(json.dumps(company, indent=1), encoding="utf-8")
        corpus = Corpus3(out)
        model = Model()
        for label, clock, epoch, faults in STEPS:
            for d in sorted(corpus.companies):
                fail = "fail" in (faults.get(d), faults.get("*"))
                model.add(d, clock, 1, None if fail else corpus.versions(d, epoch))
        for d, row in sorted(model.dossiers.items()):
            print(d, {f: [e["type"] + ":" + str(e["value"] if f != "executives" or e["value"] is None else
                                                [m["title"] + "=" + m["name"] for m in e["value"]])
                          for e in h] for f, h in row["history"].items() if h})
        print("feed entries", len(model.feed))
    elif a.command == "crafted":
        run = Run(a, Corpus3(a.corpus_dir))
        run.play(STEPS)
        run.finish()
    elif a.command == "sample":
        run = Run(a, Corpus3(a.corpus))
        run.play(SAMPLE_STEPS)
        run.finish()
    else:
        edges(a)


if __name__ == "__main__":
    main()
