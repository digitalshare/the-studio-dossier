"""12 concurrent e0->e1 refreshes, 8 rounds, no delay: every six-field value and status
against the oracle.  python probe_together.py [--stage4]  (service 18481, mock 18480, sample corpus)"""
import sys, time
sys.path.insert(0, str(__import__("pathlib").Path(__file__).resolve().parent))
from concurrent.futures import ThreadPoolExecutor
from common import Service, Mock, CORPUS
from stage3 import Corpus3
svc = Service("http://127.0.0.1:18481", timeout=30); mock = Mock("http://127.0.0.1:18480", "editor-admin")
c = Corpus3(CORPUS); from stage4 import Corpus4, choose4; c4 = Corpus4(CORPUS); domains = sorted(c.companies)
worst = 0; unknown = []
for rnd in range(8):
    svc.reset(); t = svc.login(); mock.reset(0)
    for d in domains: svc.create(t, d); svc.settle(t, d, 60)
    mock.reset(1)
    def one(d):
        s = time.monotonic(); before = svc.dossier(t, d)["spent_units"]; svc.refresh(t, d); b = svc.settle(t, d, 60)
        return d, time.monotonic() - s, b["spent_units"] - before, b
    with ThreadPoolExecutor(12) as pool: out = list(pool.map(one, domains))
    for d, secs, units, b in out:
        worst = max(worst, secs)
        for f in ("legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total"):
            if "--stage4" in sys.argv:  # stage-4 rules: kinds, origins, independent sources
                chosen = choose4(f, [x for v in c4.versions(d, 1).values() for x in v["candidates"] if x["field"] == f])
                want = (chosen["value"], chosen["status"])
            else:
                want = c.expected(d, 1)[f]
            if (b["fields"][f]["value"], b["fields"][f]["status"]) != want:
                unknown.append((rnd, d, f, (b["fields"][f]["value"], b["fields"][f]["status"]), want, units))
mock.reset()
print(f"8 rounds of 12 concurrent e0->e1 refreshes: {8*12*6} six-field answers; wrong value or status vs oracle: {len(unknown)}; slowest build {worst:.2f}s")
from collections import Counter
print("  by company and field:", dict(Counter((r[1], r[2]) for r in unknown)))
for row in unknown[:12]: print("  round %d %s %s: got %s want %s, build units %d" % row)
