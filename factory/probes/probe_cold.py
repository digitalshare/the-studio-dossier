"""The 10 s bound for the first builds after a container starts (S1-120/121).

    python probe_cold.py CONTAINER [--delay 0.99] [--rounds 3]

CONTAINER is a service already created against the editor's mock; it is restarted before
every measurement. Every method of every provider answers after `--delay` seconds.
"""
import subprocess
import sys
import time
from concurrent.futures import ThreadPoolExecutor

import httpx

from appendixa import Corpus
from common import Mock, Service, args_parser


def main():
    p = args_parser(__doc__)
    p.add_argument("container")
    p.add_argument("--delay", type=float, default=0.99)
    p.add_argument("--rounds", type=int, default=3)
    a = p.parse_args()
    domains = sorted(Corpus(a.corpus).companies)
    mock = Mock(a.mock, a.token)
    cases = [("one first build", [d]) for d in ("ferncliff-foods.test", "quillmate.test")]
    cases.append(("12 first builds at once", domains))
    failed = 0
    for label, chosen in cases:
        for n in range(a.rounds):
            subprocess.run(["docker", "restart", "-t", "1", a.container], capture_output=True, check=True)
            while True:
                try:
                    if httpx.get(a.service + "/health", timeout=2).status_code == 200:
                        break
                except httpx.HTTPError:
                    time.sleep(0.1)
            svc = Service(a.service)
            svc.reset()
            token = svc.login()
            mock.reset()
            for provider in ("nimble", "tavily"):
                mock.fault(provider, ["search", "extract", "research"], "delay", a.delay)

            def one(domain):
                started = time.monotonic()
                assert svc.create(token, domain).status_code == 202
                body = svc.settle(token, domain, 90)
                return time.monotonic() - started, domain, body["state"]

            with ThreadPoolExecutor(len(chosen)) as pool:
                results = list(pool.map(one, chosen))
            worst = max(results)
            late = [(d, round(s, 1)) for s, d, _ in results if s > 10]
            failed += bool(late)
            print(f"{'FAIL' if late else 'PASS'} {label} ({chosen[0] if len(chosen) == 1 else len(chosen)}), "
                  f"delay {a.delay}, round {n + 1}: worst {worst[0]:.2f}s {worst[1]} over10={late}", flush=True)
    mock.reset()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
