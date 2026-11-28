"""Economy under plain load: concurrent builds with NO injected delay must cost what the
one-at-a-time builds cost (the slow-provider strategy must not switch on).

    python probe_plain_load.py [--rounds 3] [--service URL] [--mock URL]

Per round: the 12 sample companies one at a time (baseline); 12 at once; 12 at once as an
epoch-1 refresh against the one-at-a-time refresh; 50 at once (12 sample + 38 pageless)
against pageless companies built one at a time. Compares units and field statuses per company.
"""
import sys
import time
from concurrent.futures import ThreadPoolExecutor

from appendixa import FIELDS, Corpus
from common import Mock, Service, args_parser


def main():
    p = args_parser(__doc__)
    p.add_argument("--rounds", type=int, default=3)
    a = p.parse_args()
    sample = sorted(Corpus(a.corpus).companies)
    svc, mock = Service(a.service, timeout=30), Mock(a.mock, a.token)

    def run(domains, concurrent, refresh=False):
        svc.reset()
        token = svc.login()
        mock.reset(0)
        if refresh:
            for d in sample:
                svc.create(token, d)
                svc.settle(token, d)
            mock.reset(1)
        before = {d: svc.dossier(token, d)["spent_units"] if refresh else 0 for d in domains}

        def one(d):
            r = svc.refresh(token, d) if refresh else svc.create(token, d)
            assert r.status_code == 202, r.text
            body = svc.settle(token, d, 60)
            detail[d, concurrent, refresh] = {f: (v["status"], v["value"], sorted(f"{c.get('title') or ''}|{c['value']}|{c['url'].split('/')[2]}" for c in v["candidates"]))
                                              for f, v in body["fields"].items()}
            return d, (body["spent_units"] - before[d], tuple(body["fields"][f]["status"] for f in FIELDS))

        if concurrent:
            with ThreadPoolExecutor(len(domains)) as pool:
                out = dict(pool.map(one, domains))
        else:
            out = dict(map(one, domains))
        assert sum(v[0] for v in out.values()) == sum(c["cost"] for c in mock.log()), "units != log"
        return out

    failed = 0
    detail = {}
    tag = format(int(time.time()), "x")
    ghosts = [f"ghost{tag}-{i}.test" for i in range(38)]
    alone = run(sample, False)
    alone_refresh = run(sample, False, refresh=True)
    ghost_alone = run(ghosts[:3], False)
    ghost_units = sorted({v[0] for v in ghost_alone.values()})
    for round_ in range(1, a.rounds + 1):
        for label, domains, refresh, base in (
                ("12 at once, fresh", sample, False, alone),
                ("12 at once, e0->e1 refresh", sample, True, alone_refresh),
                ("50 at once, mixed", sample + ghosts, False, alone)):
            got = run(domains, True, refresh)
            diffs = [(d, base[d][0], got[d][0]) for d in domains if d in base and got[d][0] != base[d][0]]
            status = [d for d in domains if d in base and got[d][1] != base[d][1]]
            pageless = sorted({got[d][0] for d in domains if d not in base})
            total, expect = sum(got[d][0] for d in domains if d in base), sum(base[d][0] for d in domains if d in base)
            bad = bool(status or abs(total - expect) > 2 or (pageless and pageless != ghost_units))
            for d in domains:  # what differs in the answers, seven fields, values and candidates
                if d in base:
                    one, many = detail[d, False, refresh], detail[d, True, refresh]
                    for f in one:
                        if one[f] != many[f]:
                            lost = sorted(set(one[f][2]) - set(many[f][2]))
                            gained = sorted(set(many[f][2]) - set(one[f][2]))
                            print(f"     {d} {f}: alone {one[f][:2]} -> together {many[f][:2]}; candidates lost {lost} gained {gained}")
            failed += bad
            print(f"{'FAIL' if bad else 'PASS'} round {round_} {label}: sample units {total} vs one at a "
                  f"time {expect}; per-company differences {diffs}; status differences {status}"
                  + (f"; pageless units {pageless} vs alone {ghost_units}" if pageless else ""), flush=True)
    mock.reset()
    for line in svc.server_errors:
        print("FAIL 5xx", line)
        failed += 1
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
