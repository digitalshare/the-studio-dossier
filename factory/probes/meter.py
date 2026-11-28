"""Economy meter: build and refresh every sample company, one at a time, against the mock.

"Correct" for a field, decided by appendixa.py (not by the service, not by the tests):
  * the evidence is every whole sentence of every searchable corpus page in the epoch, plus
    each nimble research claim whose excerpt supports the claimed value;
  * evidence supports some value  -> correct = known AND value among them AND every citation
    acceptable (appendixa.citation_problems);
  * evidence supports no value    -> correct = unknown with no citations.
"correct known" (the economy denominator reported first) counts only the first kind.
Every build must also satisfy: log units == spent_units delta, <= 80 units, exactly one
successful search whose query is the domain, and reads make no provider call.

    python meter.py [--service URL] [--mock URL] [--weather] [--epoch N] [--json OUT]
Exit status 1 when any rule above is broken or any field is not correct.
"""
import json
import sys
import time

from appendixa import FIELDS, Corpus, citation_problems, sentences, supported_value
from stage2 import Corpus2, parse_published, rank_key
from stage3 import FIELDS3, Corpus3, Model, dossier_problems, routed
from stage4 import Corpus4, Model4, dossier_problems4
from common import HERE, Mock, Service, args_parser, kinds


def judge(corpus, body, domain, calls, epoch):
    evidence = corpus.evidence(domain, epoch)
    rows, problems = {}, []
    if set(body["fields"]) != set(FIELDS):
        problems.append(f"fields are {sorted(body['fields'])}")
    for f in FIELDS:
        got = body["fields"].get(f, {})
        value, cites = got.get("value"), got.get("citations")
        bad = []
        if got.get("status") != ("unknown" if value is None else "known"):
            bad.append(f"status {got.get('status')!r} with value {value!r}")
        if value is None:
            if cites != []:
                bad.append(f"unknown with citations {cites}")
            if evidence[f]:
                bad.append(f"MISSED: evidence supports {list(evidence[f])}")
        else:
            if not cites:
                bad.append("known without citation")
            if value not in evidence[f] or (f in ("founded_year", "funding_total")
                                             and type(value) is not int):
                bad.append(f"WRONG: {value!r} not among supported {list(evidence[f])}")
            for cite in cites or []:
                for p in citation_problems(corpus, calls, domain, f, value, cite, (epoch,)):
                    bad.append(f"CITATION {cite.get('url')} {cite.get('excerpt')!r}: {p}")
        rows[f] = {"value": value, "cites": len(cites or []), "correct": not bad,
                   "known": value is not None, "problems": bad}
        problems += [f"{f}: {b}" for b in bad]
    return rows, problems


def judge2(corpus, body, domain, calls, epoch):
    """Stage 2. "correct" = selected value AND status right (the economy denominator);
    problems also list every candidate, order, selection and citation fault (strict)."""
    expected, truth = corpus.expected(domain, epoch), corpus.candidates(domain, epoch)
    rows, problems = {}, []
    if set(body["fields"]) != set(FIELDS):
        problems.append(f"fields are {sorted(body['fields'])}")
    for f in FIELDS:
        got = body["fields"].get(f, {})
        value, status, cites = got.get("value"), got.get("status"), got.get("citations")
        cands = got.get("candidates")
        bad = []
        right = (value, status) == expected[f] and type(value) is type(expected[f][0])
        if not right:
            bad.append(f"SELECTED/STATUS: got {(value, status)}, expected {expected[f]}")
        if not isinstance(cands, list):
            bad.append("no candidates list")
            cands = []
        mine = [(c["value"], c["url"]) for c in truth[f]]
        theirs = [(c.get("value"), c.get("url")) for c in cands]
        if set(mine) - set(theirs):
            bad.append(f"MISSING candidates {sorted(set(mine) - set(theirs), key=str)}")
        if set(theirs) - set(mine):
            bad.append(f"EXTRA candidates {sorted(set(theirs) - set(mine), key=str)}")
        if len(theirs) != len(set(theirs)):
            bad.append("a (value, page) candidate listed twice")
        try:
            if cands != sorted(cands, key=rank_key):
                bad.append("candidates are not in rank order of their own kind/time/url/provider/value")
        except (KeyError, TypeError) as exc:
            bad.append(f"candidate lacks a rank key: {exc!r}")
        if [c.get("selected") for c in cands] != ([True] + [False] * (len(cands) - 1) if cands else []):
            bad.append(f"selected flags {[c.get('selected') for c in cands]}")
        if cands and cands[0].get("value") != value:
            bad.append("value is not the first candidate's")
        want_cites = [(c.get("url"), c.get("excerpt"), c.get("provider")) for c in cands
                      if c.get("value") == value]
        if [(c.get("url"), c.get("excerpt"), c.get("provider")) for c in cites or []] != want_cites:
            bad.append("citations are not the selected value's candidates in rank order")
        by_key = {(c["value"], c["url"]): c for c in truth[f]}
        for c in cands:
            ref = by_key.get((c.get("value"), c.get("url")))
            if ref:
                if c.get("kind") != ref["kind"]:
                    bad.append(f"kind {c.get('kind')} != {ref['kind']} for {c['url']}")
                if parse_published(c.get("published_at")) != parse_published(ref["published_at"]):
                    bad.append(f"published_at {c.get('published_at')} != {ref['published_at']} for {c['url']}")
            if parse_published(c.get("retrieved_at")) != parse_published(body["researched_at"]):
                bad.append(f"retrieved_at {c.get('retrieved_at')} != researched_at {body['researched_at']}")
            for p in citation_problems(corpus, calls, domain, f, c.get("value"), c, (epoch,)):
                bad.append(f"CITATION {c.get('url')} {str(c.get('excerpt'))[:100]!r}: {p}")
        rows[f] = {"value": value, "status": status, "cites": len(cites or []), "known": value is not None,
                   "correct": right, "candidates": len(cands), "expected_candidates": len(mine),
                   "keys": sorted(f"{v}|{u}" for v, u in theirs),
                   "problems": bad}
        problems += [f"{f}: {b}" for b in bad]
    return rows, problems


def judge3(corpus, body, domain, calls, epoch, model, spent):
    """Stage 3. "correct" = selected value AND status right, over seven fields; problems also
    list every strict fault: candidates and order, titles, true_from, learned_at, citations."""
    versions = routed(corpus.versions(domain, epoch), calls)
    model.add(domain, body["researched_at"], spent, versions)
    build = model.current(domain)
    total = sum(b["spent"] for b in model.dossiers[domain]["builds"])
    four = isinstance(model, Model4)
    problems = (dossier_problems4 if four else dossier_problems)(body, build, total)
    for f in FIELDS:  # S1-118: each excerpt was served to this build by the provider it names
        for c in body["fields"].get(f, {}).get("candidates", []):
            problems += [f"{f}: CITATION {c.get('url')} {p}"
                         for p in citation_problems(corpus, calls, domain, f, c.get("value"), c, (epoch,))]
    rows = {}
    for f in model.FIELDS:
        got, want = body["fields"].get(f, {}), build["fields"][f]
        value, status = got.get("value"), got.get("status")
        keys = sorted("|".join(str(c.get(k)) for k in ("title", "value", "url")) for c in got.get("candidates", []))
        rows[f] = {"value": value, "status": status, "cites": len(got.get("citations", [])),
                   "known": value is not None, "correct": (value, status) == (want["value"], want["status"]),
                   "candidates": len(got.get("candidates", [])), "expected_candidates": len(want["candidates"]),
                   "keys": keys, "problems": [p for p in problems if p.startswith(f)]}
    return rows, problems


def reread_problems(domain, calls, previous):
    """Ruling R-02b: after the domain lite search, a refresh re-reads a cited URL for each
    previously known field that the domain search's own texts leave unsupported."""
    out = []
    first = [c for c in calls if c["method"] == "search" and c["query"] == domain
             and c["depth"] == "lite" and c["status"] == 200]
    if not first:
        return ["R-02b: refresh made no lite search for the domain"]
    texts = [item["text"] for c in first for item in c["served"]]
    asked = [u for c in calls if c["method"] == "extract" and c["status"] == 200 for u in c["urls"]]
    for name, field in previous["fields"].items():
        if field["status"] != "known":
            continue
        in_search = any(supported_value(sentence, name, domain) is not None
                        for text in texts for sentence in sentences(text))
        if not in_search and not {c["url"] for c in field["citations"]} & set(asked):
            out.append(f"R-02b: {name} unsupported by the domain search and no cited URL re-read")
    twice = sorted({u for u in asked if asked.count(u) > 1})
    if twice:
        out.append(f"URL extracted more than once in one build: {twice}")
    return out


def run_pass(name, svc, mock, token, corpus, a, epoch, previous):
    results = []
    for domain in sorted(corpus.companies):
        mock.reset(epoch)
        if a.weather:
            mock.weather(True)
        if a.throttle:
            mock.fault("nimble", ["search", "extract", "research"], "throttle")
        if a.kernel_fault:
            mock.fault("kernel", ["session"], a.kernel_fault)
        before = 0 if name == "build" else svc.dossier(token, domain)["spent_units"]
        started = time.monotonic()
        r = svc.create(token, domain) if name == "build" else svc.refresh(token, domain)
        assert r.status_code == 202, f"{name} {domain}: {r.status_code} {r.text}"
        body = svc.settle(token, domain, a.wait)
        seconds = time.monotonic() - started
        calls = mock.log()
        svc.dossier(token, domain)
        svc.get("/dossiers", token)
        time.sleep(a.quiet)
        late = mock.log()[len(calls):]
        units = sum(c["cost"] for c in calls)
        # S1-118: a build's citations are text served in that build
        if a.stage >= 3:
            rows, problems = judge3(corpus, body, domain, calls, epoch, a.model, units)
        else:
            rows, problems = (judge2 if a.stage == 2 else judge)(corpus, body, domain, calls, epoch)
        if name == "refresh" and a.stage == 1:
            problems += reread_problems(domain, calls, previous[domain])
        if a.stage >= 2:
            problems += gathering_problems(calls, a.stage == 4)
        previous[domain] = body
        if body["state"] != "ready":
            problems.append(f"state {body['state']}")
        if units != body["spent_units"] - before:
            problems.append(f"spent_units delta {body['spent_units'] - before} != log {units}")
        if units > 80:
            problems.append(f"budget: {units} units")
        exact = {}
        for c in calls:
            if c["method"] == "search" and c["status"] == 200 and c["query"] == domain:
                exact[c["provider"]] = exact.get(c["provider"], 0) + 1
        if sum(exact.values()) != 1:
            problems.append(f"successful searches with query == domain: {exact}")
        for c in calls:
            if c["method"] == "extract" and c["provider"] == "nimble" and c["status"] == 200 \
                    and c["cost"] not in ([len(c["urls"])] if a.stage == 1 else [len(c["urls"]), 3 * len(c["urls"])]):
                problems.append(f"nimble extract cost {c['cost']} for {len(c['urls'])} urls")
            if c["method"] == "research":
                if domain not in c["query"]:
                    problems.append(f"S1-160 research query without the domain: {c['query']!r}")
                if c["fields"] != sorted(FIELDS):
                    problems.append(f"S1-161 research fields {c['fields']}")
        if late:
            problems.append(f"provider calls after the build ended / on reads: {late}")
        if not (a.weather or a.throttle) and seconds > 10:
            problems.append(f"build took {seconds:.1f}s")
        results.append({"domain": domain, "units": units, "seconds": round(seconds, 2),
                        "state": body["state"], "kinds": kinds(calls), "fields": rows,
                        "problems": problems,
                        "calls": [{k: c[k] for k in ("provider", "method", "depth", "query",
                                                     "urls", "fields", "cost", "status")}
                                  for c in calls]})
    return results


def floors(epoch):
    """{domain: (A, B, Bm)} from the script supervisor's per-company floor table."""
    path = HERE.parent / "ledger" / "economy-floor-stage1.md"
    out = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) == 10 and cells[1] == str(epoch) and cells[7].isdigit():
                out[cells[0] + ".test"] = tuple(int(c) for c in cells[5:8])
    return out


def refresh_floors():
    """{domain: (A, B, Bm)} from the R-02 refresh floor table (epoch-0 build, epoch-1 refresh)."""
    path = HERE.parent / "ledger" / "economy-floor-stage1.md"
    out = {}
    if path.is_file():
        for line in path.read_text(encoding="utf-8").splitlines():
            cells = [c.strip() for c in line.strip("|").split("|")]
            if len(cells) == 7 and all(c.isdigit() for c in cells[1:5]):
                out[cells[0] + ".test"] = tuple(int(c) for c in cells[2:5])
    return out


def compare_floors(results, epoch, refresh=False):
    """Measured units beside B and Bm. Totals are compared only when every field status
    matches the oracle."""
    found = refresh_floors() if refresh else floors(epoch)
    if any(r["domain"] not in found for r in results):
        print("floor table not found for every company: no floor comparison")
        return
    label = "R-02 refresh, epoch 0 build then epoch 1" if refresh else f"fresh build, epoch {epoch}"
    print(f"beside the floor ({label}):  company  measured / B / Bm")
    mismatched = []
    for r in results:
        _, b, bm = found[r["domain"]]
        wrong = [f for f, row in r["fields"].items() if not row["correct"]]
        mismatched += [r["domain"]] if wrong else []
        print(f"  {r['domain']:26} {r['units']:3} / {b:3} / {bm:3}" + (f"   NOT COMPARABLE: {wrong}" if wrong else ""))
    if mismatched:
        print(f"  totals not compared: fields differ from the oracle for {len(mismatched)} companies")
    else:
        print(f"  TOTAL {sum(r['units'] for r in results)} / B {sum(found[r['domain']][1] for r in results)}"
              f" / Bm {sum(found[r['domain']][2] for r in results)}")


def renders(results):
    calls = [c for r in results for c in r["calls"] if c["method"] == "extract" and c["provider"] == "nimble"]
    rendered = [c for c in calls if c["cost"] == 3 * len(c["urls"]) and c["cost"] > 0]
    every = [c for r in results for c in r["calls"]]
    loads = {u for r in results for c in r["calls"] if c["method"] == "load" and c["status"] == 200
             for u in ((r["domain"], x) for x in c["urls"])}
    again = sum((r["domain"], u) in loads for r in results for c in r["calls"]
                if c["method"] == "extract" and c["status"] == 200 for u in c["urls"])
    print(f"kernel: sessions opened {sum(c['method'] == 'session' and c['status'] == 200 for c in every)}, "
          f"pages loaded {len(loads)} ({sum(c['cost'] for c in every if c['provider'] == 'kernel')} units); "
          f"pages read by kernel and then rendered again {again}")
    strict = sum(not f["problems"] for r in results for f in r["fields"].values())
    have = sum(f.get("candidates", 0) for r in results for f in r["fields"].values())
    want = sum(f.get("expected_candidates", 0) for r in results for f in r["fields"].values())
    print(f"stage 2: rendered extracts {len(rendered)} ({sum(c['cost'] for c in rendered)} units), plain "
          f"{len(calls) - len(rendered)}; fields fully correct (strict) {strict}/{sum(len(r['fields']) for r in results)}; "
          f"candidates returned {have} of {want}")


def gathering_problems(calls, originals_only=False):
    """Stage 2 rulings: research in every build (B-08), only browser text makes candidates so
    plain extracts are waste (B-03), and no page is read twice in one build."""
    out = []
    if not any(c["method"] == "research" for c in calls):
        out.append("B-08: no research call in this build")
    asked = []
    loaded = [u for c in calls if c["method"] == "load" and c["status"] == 200 for u in c["urls"]]
    for c in calls:
        if c["provider"] == "kernel":
            want = {"session": 0, "load": len(c["urls"]) if c["status"] == 200 else 0}.get(c["method"])
            if want is None or c["cost"] != want:
                out.append(f"kernel {c['method']} cost {c['cost']} (status {c['status']}, S2-013)")
            if c["method"] == "session" and c["status"] == 429:
                out.append("a fifth kernel session was asked for while four were open (S2-014/020)")
        if c["method"] == "extract" and c["status"] == 200:
            asked += c["urls"]
            if c["provider"] == "nimble" and c["cost"] == len(c["urls"]) and not originals_only:
                out.append(f"B-03: plain (not rendered) nimble extract of {c['urls']}")
    twice = sorted({u for u in asked if asked.count(u) > 1} | {u for u in loaded if loaded.count(u) > 1})
    if twice:
        out.append(f"URL read more than once by one route in one build: {twice}")
    return out


def report(name, results):
    print(f"\n== {name} pass ==")
    totals = {}
    for r in results:
        known = sum(f["known"] for f in r["fields"].values())
        ok_known = sum(f["known"] and f["correct"] for f in r["fields"].values())
        ok = sum(f["correct"] for f in r["fields"].values())
        cites = sum(f["cites"] for f in r["fields"].values())
        print(f"{r['domain']:26} {r['state']:7} units={r['units']:3} {r['seconds']:5.1f}s "
              f"known={known} correct_known={ok_known} correct={ok}/{len(r['fields'])} citations={cites} "
              + " ".join(f"{k}:{n}x={u}u" + (f"({e} err)" if e else "")
                         for k, (n, u, e) in sorted(r["kinds"].items())))
        for p in r["problems"]:
            print(f"    PROBLEM {p}")
        for k, (n, u, e) in r["kinds"].items():
            t = totals.setdefault(k, [0, 0, 0])
            t[0] += n
            t[1] += u
            t[2] += e
    units = sum(r["units"] for r in results)
    ok_known = sum(f["known"] and f["correct"] for r in results for f in r["fields"].values())
    ok = sum(f["correct"] for r in results for f in r["fields"].values())
    nprob = sum(len(r["problems"]) for r in results)
    print(f"TOTAL units={units} builds={len(results)} units/build={units / len(results):.1f} "
          f"max/build={max(r['units'] for r in results)}")
    print(f"TOTAL correct_known={ok_known} correct={ok}/{sum(len(r['fields']) for r in results)} "
          f"units/correct_known={units / ok_known if ok_known else float('inf'):.2f} "
          f"units/correct={units / ok if ok else float('inf'):.2f} problems={nprob}")
    print("by call kind (calls, units, non-200):")
    for k, (n, u, e) in sorted(totals.items(), key=lambda kv: -kv[1][1]):
        print(f"  {k:28} {n:4} {u:5} {e}")
    return {"units": units, "correct_known": ok_known, "correct": ok, "problems": nprob,
            "kinds": totals}


def main():
    p = args_parser(__doc__)
    p.add_argument("--weather", action="store_true")
    p.add_argument("--kernel-fault", choices=("error", "rate_limit", "throttle"),
                   help="fault every kernel session open (render fallback, D-10)")
    p.add_argument("--throttle", action="store_true",
                   help="429 to the first attempt of each distinct nimble call (E1)")
    p.add_argument("--stage", type=int, default=1, choices=(1, 2, 3, 4))
    p.add_argument("--epoch", type=int, default=0)
    p.add_argument("--epoch-switch", action="store_true",
                   help="build in epoch 0, switch the mock to epoch 1, refresh (S1-118/119, R-02)")
    p.add_argument("--wait", type=float, default=120)
    p.add_argument("--quiet", type=float, default=0.5, help="seconds watched for late calls")
    p.add_argument("--no-refresh", action="store_true")
    p.add_argument("--json", help="write full results here (must not exist)")
    a = p.parse_args()
    corpus = {1: Corpus, 2: Corpus2, 3: Corpus3, 4: Corpus4}[a.stage](a.corpus)
    a.model = Model4() if a.stage == 4 else Model()
    svc, mock = Service(a.service), Mock(a.mock, a.token)
    svc.reset()
    token = svc.login()
    previous, out, bad = {}, {}, 0
    if a.epoch_switch and (a.epoch != 0 or a.no_refresh):
        p.error("--epoch-switch builds in epoch 0 and refreshes in epoch 1")
    for name in ["build"] + ([] if a.no_refresh else ["refresh"]):
        epoch = 1 if a.epoch_switch and name == "refresh" else a.epoch
        results = run_pass(name, svc, mock, token, corpus, a, epoch, previous)
        summary = report(name, results)
        if a.stage >= 2:
            renders(results)
        if a.stage >= 2:
            pass    # the floor tables are stage 1's
        elif name == "build":
            compare_floors(results, epoch)
        elif a.epoch_switch:
            compare_floors(results, epoch, refresh=True)
        out[name] = {"summary": summary, "companies": results}
        bad += summary["problems"]
    mock.reset(0)
    if svc.server_errors:
        print("5xx:", svc.server_errors)
        bad += 1
    if a.json:
        with open(a.json, "x", encoding="utf-8") as fh:
            json.dump(out, fh, indent=1)
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
