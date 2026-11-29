"""The 80-unit cap and the batch budget when a copy's original is a page the build already
tried to read and got nothing from (engine._original releases the booked unit and then
fetches it as "reserved").

    python probe_s4_doublerelease.py gen NEW_CORPUS_DIR
    python probe_s4_doublerelease.py run --service S --mock M      # mock serves that corpus

The company's research cites six URLs that serve no page, so the build reads them first and
gets nothing. Six copies name one of them each as Canonical; their snippets show nothing,
so they are read in the last round. Many plain pages make the budget bind. Expected: every
build spends at most 80 units, a batch at most its budget_units, and spent_units equals
the units the mock billed.
"""
import json
import sys
from pathlib import Path

from common import Mock, Service, args_parser, fixture, key

FILLER = "The team writes about its tools and how customers use them every week. "
CLAIMS = [("ceo", "Nadia Brook"), ("hq_city", "Porto"), ("founded_year", 2014),
          ("legal_name", "Ghost Orig Ltd"), ("headcount_range", "51-200"),
          ("funding_total", 5000000)]
SENTENCES = ["Nadia Brook serves as CEO of Ghost Orig.", "Ghost Orig is based in Porto.",
             "Ghost Orig was founded in 2014.",
             "The registered name of Ghost Orig is Ghost Orig Ltd.",
             "Ghost Orig has 120 employees.",
             "Ghost Orig has raised $5M in total funding."]


def gen(out, plain):
    out.mkdir(parents=True, exist_ok=False)
    d = "ghost-orig.test"

    def page(url, text, canonical=None, kind="own", registrant=d):
        return {"url": url, "kind": kind, "epochs": [0, 1], "searchable": True,
                "published_at": None, "true_from": None, "title": "Page", "text": text,
                "facts": {}, "lineage": {"canonical": canonical, "first_published_by": None,
                                         "registrant": registrant}}

    pages = [page(f"https://copy{i}.test/ghost-orig", FILLER * 40 + "\n" + s,
                  canonical=f"https://{d}/gone{i}", kind="news", registrant=f"copy{i}.test")
             for i, s in enumerate(SENTENCES)]
    pages += [page(f"https://{d}/note{i}", f"Notes from {d}: update {i} about {d}.\n"
                   "Ghost Orig was founded in 2014.") for i in range(plain)]
    claims = [{"field": f, "value": v, "url": f"https://{d}/gone{i}", "excerpt": SENTENCES[i]}
              for i, (f, v) in enumerate(CLAIMS)]
    (out / f"{d}.json").write_text(json.dumps(
        {"domain": d, "names": ["Ghost Orig"], "pages": pages,
         "research": {"nimble": {"0": claims, "1": claims}}}, indent=1))
    print(f"wrote {out} with {len(pages)} pages")


def main():
    p = args_parser(__doc__)
    p.add_argument("command", choices=("gen", "run"))
    p.add_argument("corpus_dir", nargs="?")
    p.add_argument("--plain", type=int, default=60)
    a = p.parse_args()
    if a.command == "gen":
        gen(Path(a.corpus_dir), a.plain)
        return
    svc, mock = Service(a.service, timeout=30), Mock(a.mock, a.token)
    d = "ghost-orig.test"
    failed = 0
    for budget in (None, 40, 50, 60):
        mock.reset(0)
        svc.reset(fixture())
        token = svc.login()
        if budget is None:
            assert svc.create(token, d, key()).status_code == 202
        else:
            r = svc.post("/batches", token, idem=key(),
                         json={"domains": [d], "budget_units": budget})
            assert r.status_code == 202, r.text
        body = svc.settle(token, d, 90)
        log = mock.log()
        units = sum(c["cost"] for c in log)
        cap = 80 if budget is None else min(80, budget)
        bad = units > cap or body["spent_units"] > cap or body["spent_units"] != units
        failed += bad
        gone = [(c["provider"], c["method"], c["cost"], c["status"]) for c in log
                if any("/gone" in u for u in (c.get("urls") or []))]
        print(f"{'FAIL' if bad else 'PASS'} {'one build' if budget is None else f'batch budget {budget}'}:"
              f" cap {cap}, mock billed {units}, spent_units {body['spent_units']}, {body['state']};"
              f" calls for the six unserved URLs: {len(gone)} costing {sum(g[2] for g in gone)}")
    mock.reset()
    for line in svc.server_errors:
        print("FAIL 5xx", line)
        failed += 1
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
