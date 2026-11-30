"""Builds under load (S1-120, S1-121, S1-014, R-04).

    python probe_load.py burst N [--delay S] [--mixed] [--stub URL] [--service URL] [--mock URL]

N concurrent POSTs. Domains have no corpus pages, except that `--mixed` puts the 12 sample
companies among them. Reports when each build ended and how slow /health and the list were
meanwhile. With `--delay`, every method of both providers answers after S seconds and every
field status is compared with a one-at-a-time run without delay (sample companies; a company
without pages must stay unknown). With `--stub URL` (a dropstub.py with FAIL=none that the
service uses as its provider endpoint) it also reports when calls were SENT, in seconds after
their build's first call, and flags any sent after 8.8 s (R-04).
Exit 1: a build over 10 s, a read over 5 s, a status difference, or a call sent after 8.8 s.
"""
import sys
import threading
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from appendixa import FIELDS, Corpus
from common import Mock, Service, args_parser


def view(field):
    """What must not depend on load: status, value and (stage 2) the candidate set, with
    each candidate's origin from stage 4."""
    return (field["status"], field["value"],
            tuple(sorted(f"{c['value']}|{c['url']}" + (f"|origin {c['origin']}" if "origin" in c else "")
                         for c in field.get("candidates", []))))


def main():
    p = args_parser(__doc__)
    p.add_argument("command", choices=("burst",))
    p.add_argument("n", type=int)
    p.add_argument("--delay", type=float)
    p.add_argument("--mixed", action="store_true")
    p.add_argument("--stub")
    p.add_argument("--batch", action="store_true",
                   help="send the N domains as one POST /batches (N <= 50, budget 100000)")
    a = p.parse_args()
    sample = sorted(Corpus(a.corpus).companies)
    svc, mock = Service(a.service, timeout=60), Mock(a.mock, a.token)
    run = format(int(time.time()), "x")
    domains = (sample if a.mixed else []) + [f"ghost{run}-{i}.test" for i in range(a.n)]
    domains = domains[:a.n]

    baseline = {}
    if a.delay:
        svc.reset()
        token = svc.login()
        mock.reset()
        for d in domains:
            if d in sample:
                assert svc.create(token, d).status_code == 202
                baseline[d] = {f: view(v) for f, v in svc.settle(token, d)["fields"].items()}
    svc.reset()
    token = svc.login()
    mock.reset()
    if a.stub:
        httpx.get(a.stub + "/_reset", timeout=5)
    if a.delay:
        for provider in ("nimble", "tavily"):
            mock.fault(provider, ["search", "extract", "research"], "delay", a.delay)

    latency, stop = [], threading.Event()

    def watch():
        reader = Service(a.service, timeout=60)
        while not stop.is_set():
            for path in ("/health", "/dossiers?limit=200"):
                started = time.monotonic()
                reader.get(path, token)
                latency.append((time.monotonic() - started, path))
            time.sleep(0.05)

    watcher = threading.Thread(target=watch)
    watcher.start()
    posted, ended = {}, {}
    started = time.monotonic()

    def post(d):
        posted[d] = time.monotonic()
        return svc.create(token, d).status_code

    if a.batch:
        posted.update(dict.fromkeys(domains, time.monotonic()))
        codes = [svc.post("/batches", token, idem=format(time.time_ns(), "x"),
                          json={"domains": domains, "budget_units": 100000}).status_code]
    else:
        with ThreadPoolExecutor(min(a.n, 50)) as pool:
            codes = sorted(set(pool.map(post, domains)))
    while len(ended) < len(domains) and time.monotonic() - started < 120:
        for row in svc.get("/dossiers?limit=200", token).json()["dossiers"]:
            if row["state"] != "building":
                ended.setdefault(row["domain"], time.monotonic() - posted[row["domain"]])
        time.sleep(0.1)
    stop.set()
    watcher.join()
    bodies = {d: svc.dossier(token, d) for d in domains}
    log = mock.log()

    late = sorted((round(v, 2), d) for d, v in ended.items() if v > 10)
    unfinished = len(domains) - len(ended)
    worst = max(ended.values(), default=0)
    slow_read = max(latency, default=(0, ""))
    states = {}
    for b in bodies.values():
        states[b["state"]] = states.get(b["state"], 0) + 1
    problems = []
    print(f"burst {a.n}{' mixed' if a.mixed else ' pageless'}{' as one batch' if a.batch else ''} delay {a.delay}: codes {codes}; "
          f"states {states}; slowest build {worst:.2f}s; over 10 s {len(late) + unfinished}/{a.n}"
          f"{' ' + str(late[-5:]) if late else ''}; slowest read {slow_read[0]:.2f}s {slow_read[1]}; "
          f"calls {len(log)}; units total {sum(c['cost'] for c in log)}, "
          f"max/build {max(b['spent_units'] for b in bodies.values())}")
    if late or unfinished:
        problems.append("builds over 10 s")
    if slow_read[0] > 5:
        problems.append("a read over 5 s")
    if sum(b["spent_units"] for b in bodies.values()) != sum(c["cost"] for c in log):
        problems.append("spent_units total differs from the log")
    for d in domains:
        if sum(c["method"] == "search" and c["query"] == d and c["status"] == 200 for c in log) != 1:
            problems.append(f"{d}: not exactly one answered domain search")
    if a.delay:
        diffs, detail = [], []
        for d in domains:
            for f in bodies[d]["fields"]:  # six fields, and executives from stage 3
                want = baseline[d][f] if d in baseline else ("unknown", None, ())
                got = view(bodies[d]["fields"][f])
                if got != want:
                    diffs.append((d, f, (want[0], want[1], len(want[2])), (got[0], got[1], len(got[2]))))
                    detail.append(f"    {d} {f}: lost {sorted(set(want[2]) - set(got[2]))} "
                                  f"gained {sorted(set(got[2]) - set(want[2]))}")
        print(f"  fields differing from the one-at-a-time run (status, value or candidates): "
              f"{len(diffs)} {diffs[:8]}")
        for line in detail[:20]:
            print(line)
        if diffs:
            problems.append("status differences")
    if a.stub:
        sent = httpx.get(a.stub + "/_log", timeout=10).json()
        first = {c["query"]: c["at"] for c in reversed(sent)
                 if c["method"] == "search" and c["query"] in domains}
        offsets = []
        for c in sent:
            text = (c.get("query") or "").lower()
            owner = next((d for d in domains if text.startswith(d) or d in text.split() or d + ":" in text
                          or d.split(".")[0].replace("-", " ") + " " in text), None)
            if owner in first:
                offsets.append((c["at"] - first[owner], owner, c["method"], text[:60]))
        zero = min(c["at"] for c in sent)
        after = sorted((o for o in offsets if o[0] > 8.8), reverse=True)
        print(f"  calls sent: {len(sent)}; attributable to a build by query: {len(offsets)}; latest "
              f"{max(offsets)[0]:.2f}s after its build's first call; sent after 8.8 s: {len(after)} "
              f"{[(round(o[0], 2), o[1], o[2]) for o in after[:5]]}; latest of all calls "
              f"{max(c['at'] for c in sent) - zero:.2f}s after the first call of the burst")
        if after:
            problems.append("calls sent after 8.8 s")
    for line in svc.server_errors:
        problems.append("5xx " + line)
    mock.reset()
    print(("FAIL " + "; ".join(list(dict.fromkeys(problems))[:6])) if problems else "PASS")
    sys.exit(1 if problems else 0)


if __name__ == "__main__":
    main()
