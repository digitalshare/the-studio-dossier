"""S2-021: build time minus the time spent waiting to repeat a 429'd call must be <= 10 s,
with the same statuses, values and candidates as without faults. One build at a time.

    python probe_waits.py [--service URL] [--mock URL]

The mock log is polled every 40 ms and each new entry stamped when first seen. A wait runs
from a 429 to the next attempt of the same call; the union of all waits is subtracted from
the build's wall time. Runs: permanent rate_limit on every method; throttle on some
methods with a 0.9 s delay on the others (the mock cannot set both on one method).
"""
import json
import sys
import time

from appendixa import FIELDS, Corpus
from common import Mock, Service, args_parser
from probe_load import view

METHODS = ["search", "extract", "research"]


def union(intervals):
    total, end = 0.0, 0.0
    for a, b in sorted(intervals):
        total += max(0.0, b - max(a, end))
        end = max(end, b)
    return total


def main():
    a = args_parser(__doc__).parse_args()
    svc, mock = Service(a.service, timeout=60), Mock(a.mock, a.token)
    domains = sorted(Corpus(a.corpus).companies)

    def run(fault):
        svc.reset()
        token = svc.login()
        out = {}
        for d in domains:
            mock.reset()
            if fault == "rate_limit":
                for provider in ("nimble", "tavily"):
                    mock.fault(provider, METHODS, "rate_limit")
            if fault == "throttled search, 0.9 s extract and research":
                mock.fault("nimble", ["search"], "throttle")
                mock.fault("nimble", ["extract", "research"], "delay", 0.9)
            if fault == "0.9 s search, throttled extract and research":
                mock.fault("nimble", ["search"], "delay", 0.9)
                mock.fault("nimble", ["extract", "research"], "throttle")
            seen, stamps = 0, []
            started = time.monotonic()
            assert svc.create(token, d).status_code == 202
            while True:
                log = mock.log()
                now = time.monotonic() - started
                stamps += [now] * (len(log) - seen)
                seen = len(log)
                body = svc.dossier(token, d)
                if body["state"] != "building" or now > 120:
                    break
                time.sleep(0.04)
            wall = time.monotonic() - started
            log = mock.log()
            stamps += [wall] * (len(log) - len(stamps))
            keys = [json.dumps([c.get(k) for k in ("provider", "method", "query", "urls")]) for c in log]
            waits = []
            for i, c in enumerate(log):
                if c["status"] == 429:
                    later = next((j for j in range(i + 1, len(log)) if keys[j] == keys[i]), None)
                    waits.append((stamps[i], stamps[later] if later is not None else wall))
            out[d] = ({f: view(body["fields"][f]) for f in FIELDS}, wall, union(waits),
                      sum(c["status"] == 429 for c in log), body["state"])
        return out

    base, failed = run(None), 0
    for fault in ("rate_limit", "throttled search, 0.9 s extract and research",
                  "0.9 s search, throttled extract and research"):
        got = run(fault)
        diffs = [(d, f) for d in domains for f in FIELDS if base[d][0][f] != got[d][0][f]]
        rows = sorted(((v[1] - v[2], v[1], v[2], v[3], d) for d, v in got.items()), reverse=True)
        worst = rows[0]
        bad = bool(diffs) or worst[0] > 10 or not sum(v[3] for v in got.values()) or any(v[4] != "ready" for v in got.values())
        failed += bad
        print(f"{'FAIL' if bad else 'PASS'} {fault}: fields differing from no fault {len(diffs)} {diffs[:5]}; "
              f"429s {sum(v[3] for v in got.values())}; largest wall {max(r[1] for r in rows):.2f}s; "
              f"largest wall minus waits {worst[0]:.2f}s ({worst[4]}: wall {worst[1]:.2f}s, waits "
              f"{worst[2]:.2f}s)")
    mock.reset()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
