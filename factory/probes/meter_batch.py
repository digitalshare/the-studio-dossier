"""Stage-4 economy on a batch workload: one POST /batches over the whole sample corpus.

    python meter_batch.py [--epoch N] [--budget U] [--json NEW.json] [--service URL] [--mock URL]

"Correct" = a field's value and status equal stage4.py's oracle (8 fields x 12 companies).
Strict problems list every other difference (candidates, origins, corroboration, times).
Checks: batch spent == the mock log's total, <= budget; each dossier <= 80 and their spends
add up to the batch's. Builds run together, so each candidate's provider is taken from the
service and must have served that page.
"""
import json
import sys
import time

from common import Mock, Service, args_parser, fixture, key, kinds
from stage4 import FIELDS4, Corpus4, Model4, dossier_problems4


def main():
    p = args_parser(__doc__)
    p.add_argument("--epoch", type=int, default=0)
    p.add_argument("--budget", type=int, default=100000)
    p.add_argument("--json")
    a = p.parse_args()
    corpus = Corpus4(a.corpus)
    svc, mock = Service(a.service, timeout=30), Mock(a.mock, a.token)
    mock.reset(a.epoch)
    svc.reset(fixture())
    token = svc.login()
    domains = sorted(corpus.companies)
    started = time.monotonic()
    r = svc.post("/batches", token, idem=key(), json={"domains": domains, "budget_units": a.budget})
    assert r.status_code == 202, f"batch {r.status_code} {r.text[:300]}"
    batch = r.json()
    while batch["state"] == "running" and time.monotonic() - started < 600:
        time.sleep(0.2)
        batch = svc.get(f"/batches/{batch['batch_id']}", token).json()
    seconds = time.monotonic() - started
    log = mock.log()
    served = {}
    for c in log:
        if c["status"] == 200 and c["method"] in ("extract", "load"):
            for item in c["served"]:
                served.setdefault(item["url"], set()).add(c["provider"])
    problems, rows, spends = [], {}, {}
    for d in domains:
        body = svc.dossier(token, d)
        spends[d] = body["spent_units"]
        named = {c["url"]: c["provider"] for f in body["fields"].values() for c in f["candidates"]}
        problems += [f"{d}: candidate provider {pr} never served {u}" for u, pr in named.items()
                     if pr not in served.get(u, set())]
        versions = {u: {"true_from": v["true_from"],
                        "candidates": [dict(c, provider=named.get(u, "nimble")) for c in v["candidates"]]}
                    for u, v in corpus.versions(d, a.epoch).items()}
        model = Model4()
        model.add(d, body["researched_at"] or "2026-03-01T09:00:00+00:00", body["spent_units"], versions)
        build = model.current(d)
        problems += dossier_problems4(body, build, body["spent_units"], f"{d}: ")
        rows[d] = {f: {"value": body["fields"][f]["value"], "status": body["fields"][f]["status"],
                       "correct": (body["fields"][f]["value"], body["fields"][f]["status"])
                       == (build["fields"][f]["value"], build["fields"][f]["status"]),
                       "want": [build["fields"][f]["value"], build["fields"][f]["status"]]} for f in FIELDS4}
        if body["spent_units"] > 80:
            problems.append(f"{d}: spent {body['spent_units']} > 80")
    units = sum(c["cost"] for c in log)
    if batch["spent_units"] != units:
        problems.append(f"batch spent {batch['spent_units']} != log {units}")
    if units > a.budget:
        problems.append(f"budget {a.budget} exceeded: {units}")
    if sum(spends.values()) != units:
        problems.append(f"dossier spends {sum(spends.values())} != log {units}")
    if [x["domain"] for x in batch["dossiers"]] != domains:
        problems.append("batch lists the domains in another order")
    correct = sum(f["correct"] for v in rows.values() for f in v.values())
    known = sum(f["correct"] and f["value"] is not None for v in rows.values() for f in v.values())
    print(f"batch epoch {a.epoch} budget {a.budget}: {batch['state']} in {seconds:.1f}s; units {units}; "
          f"builds {len(domains)} ({units / len(domains):.1f} a build, max {max(spends.values())}); "
          f"correct {correct}/{8 * len(domains)} (known {known}); units per correct field "
          f"{units / correct if correct else float('inf'):.2f}; strict problems {len(problems)}")
    for k, (n, u, e) in sorted(kinds(log).items(), key=lambda kv: -kv[1][1]):
        print(f"  {k:26} {n:4} calls {u:5} units {e} non-200")
    wrong = [(d, f, (v[f]["value"], v[f]["status"]), v[f]["want"]) for d, v in rows.items() for f in FIELDS4
             if not v[f]["correct"]]
    for row in wrong[:10]:
        print(f"  WRONG {row}"[:300])
    for line in problems[:10]:
        print(f"  PROBLEM {line}"[:300])
    for line in svc.server_errors:
        print("  5xx", line)
    mock.reset()
    if a.json:
        with open(a.json, "x", encoding="utf-8") as fh:
            json.dump({"units": units, "correct": correct, "problems": problems, "dossiers": rows,
                       "spends": spends}, fh, indent=1)
    sys.exit(1 if problems or svc.server_errors else 0)


if __name__ == "__main__":
    main()
