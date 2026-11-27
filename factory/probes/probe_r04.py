"""Ruling R-04 (S1-120, S1-062, S1-064).

    python probe_r04.py [--delay 0.95] [--service URL] [--mock URL]

1. Every nimble method answers after `--delay` seconds. For each sample company: a fresh build
   in epoch 0, a fresh build in epoch 1, and an epoch-0 build then epoch-1 refresh. Every
   field status must equal that of the same run without the delay, and every build must end
   within 10 s. Then all 12 at once with the delay, compared the same way.
2. A permanent rate_limit on every method of both providers: every build ends within 10 s,
   with exactly one answered search whose query is the domain.
Keep the delay under 1 s: a 1.0 s delay measures as more than 1 s and switches R-04 off.
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from appendixa import FIELDS, Corpus
from common import Mock, Service, args_parser

METHODS = ["search", "extract", "research"]


def main():
    p = args_parser(__doc__)
    p.add_argument("--delay", type=float, default=0.95)
    a = p.parse_args()
    domains = sorted(Corpus(a.corpus).companies)
    svc, mock = Service(a.service), Mock(a.mock, a.token)

    def scenario(kind, fault, concurrent):
        """{domain: (statuses, seconds, state, answered domain searches, spent)}"""
        svc.reset()
        token = svc.login()
        mock.reset(1 if kind == "e1" else 0)
        if kind == "refresh":
            for d in domains:
                assert svc.create(token, d).status_code == 202
                svc.settle(token, d)
            mock.reset(1)
        if fault == "delay":
            mock.fault("nimble", METHODS, "delay", a.delay)
        elif fault == "rate_limit":
            for provider in ("nimble", "tavily"):
                mock.fault(provider, METHODS, "rate_limit")

        def one(d):
            started = time.monotonic()
            r = svc.refresh(token, d) if kind == "refresh" else svc.create(token, d)
            assert r.status_code == 202, r.text
            body = svc.settle(token, d, 120)
            took = time.monotonic() - started
            exact = sum(c["method"] == "search" and c["query"] == d and c["status"] == 200
                        for c in mock.log())
            return d, ({f: body["fields"][f]["status"] for f in FIELDS}, took, body["state"],
                       exact, body["spent_units"])

        if concurrent:
            with ThreadPoolExecutor(len(domains)) as pool:
                return dict(pool.map(one, domains))
        return dict(map(one, domains))

    failed = 0
    base = {}
    for kind in ("e0", "e1", "refresh"):
        base[kind] = scenario(kind, None, False)
        for concurrent in (False, True):
            got = scenario(kind, "delay", concurrent)
            diffs = [(d, f, base[kind][d][0][f], got[d][0][f]) for d in domains for f in FIELDS
                     if base[kind][d][0][f] != got[d][0][f]]
            worst = max(got, key=lambda d: got[d][1])
            late = [(d, round(v[1], 1)) for d, v in got.items() if v[1] > 10]
            bad = bool(diffs or late)
            failed += bad
            print(f"{'FAIL' if bad else 'PASS'} {kind} delay {a.delay} "
                  f"{'12 at once' if concurrent else 'one at a time'}: status differences "
                  f"{len(diffs)} {diffs[:6]}; worst {got[worst][1]:.2f}s {worst}; over10 {late}; "
                  f"units {sum(v[4] for v in got.values())} vs no delay "
                  f"{sum(v[4] for v in base[kind].values())}", flush=True)
    for concurrent in (False, True):
        got = scenario("e0", "rate_limit", concurrent)
        worst = max(got, key=lambda d: got[d][1])
        late = [(d, round(v[1], 1)) for d, v in got.items() if v[1] > 10]
        exact = {d: v[3] for d, v in got.items() if v[3] != 1}
        states = {}
        for v in got.values():
            states[v[2]] = states.get(v[2], 0) + 1
        lost = sum(base["e0"][d][0][f] == "known" and v[0][f] == "unknown"
                   for d, v in got.items() for f in FIELDS)
        bad = bool(late or exact or states != {"ready": len(domains)})
        failed += bad
        print(f"{'FAIL' if bad else 'PASS'} permanent rate_limit on every method, "
              f"{'12 at once' if concurrent else 'one at a time'}: states {states}; worst "
              f"{got[worst][1]:.2f}s {worst}; over10 {len(late)} {late[:4]}; companies without "
              f"exactly one answered domain search {exact}; known fields left unknown {lost}",
              flush=True)
    mock.reset()
    for line in svc.server_errors:
        print("FAIL 5xx", line)
        failed += 1
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
