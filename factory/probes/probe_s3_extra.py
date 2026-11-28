"""Stage-3 ledger lines the main timeline does not reach: S3-004/005 (invalid Effective
values, and one written in prose), S3-030 (a person moving between titles on one page),
S3-090 (the new reads call no provider).

    python probe_s3_extra.py gen NEW_DIR
    python probe_s3_extra.py run NEW_DIR --service S --mock M     # mock must serve NEW_DIR
"""
import json
from pathlib import Path

from common import args_parser
from probe_s3 import Run, page
from stage3 import Corpus3, true_from_of

BAD = ["2026-02-30", "2025-6-1", "June 1, 2025", "2025-06-01T00:00:00Z", "2025/06/01", "2025-13-01",
       "0000-01-01", "20250601", "2025-06-01 (approx)", "yesterday"]


def corpus():
    n, d = "Fig Meadow", "fig-meadow.test"
    pages = []
    facts = [f"{n} was founded in 2014.", f"{n} is based in Porto.", f"{n} has raised $5M.",
             f"{n} employs 75 people.", f"{n} CEO Dana Ruiz spoke."]
    for i, bad in enumerate(BAD):
        published = "2025-02-0%dT10:00:00Z" % (i % 8 + 1) if i % 2 == 0 else None
        pages.append(page(f"https://{d}/bad-{i}", facts[i % 5], [0, 1], "own", published=published,
                          effective=bad))
    # the header line written in the body only: not a header, so it gives nothing
    pages.append(page(f"https://{d}/prose", f"Effective: 2020-01-01\n{n} CEO Dana Ruiz leads it.", [0, 1], "own"))
    pages.append(page(f"https://{d}/people", f"{n} COO Pia Lund spoke.", [0], "own", effective="2025-01-01"))
    pages.append(page(f"https://{d}/people", f"{n} CTO Pia Lund spoke.", [1], "own", effective="2026-01-01"))
    return {"domain": d, "names": [n], "pages": pages}


STEPS = [("e0", "2026-03-01T09:00:00+00:00", 0, {}), ("e1", "2026-04-01T09:00:00+00:00", 1, {}),
         ("e0 again", "2026-05-01T09:00:00+00:00", 0, {})]


def main():
    p = args_parser(__doc__)
    p.add_argument("command", choices=("gen", "run"))
    p.add_argument("corpus_dir")
    a = p.parse_args()
    if a.command == "gen":
        out = Path(a.corpus_dir)
        out.mkdir(parents=True, exist_ok=False)
        company = corpus()
        (out / f"{company['domain']}.json").write_text(json.dumps(company, indent=1), encoding="utf-8")
        for row in company["pages"]:
            print(row["url"].rsplit("/", 1)[1], repr(row["true_from"]), row["published_at"], "->", true_from_of(row))
        return
    run = Run(a, Corpus3(a.corpus_dir))
    run.print_all = True
    run.play(STEPS)
    run.mock.reset()
    d = "fig-meadow.test"
    for path in (f"/dossiers/{d}", f"/dossiers/{d}?as_of=2026-04-01T09:00:00Z", f"/dossiers/{d}/history",
                 f"/dossiers/{d}/values?true_at=2025-06-01", "/changes?since=0", "/dossiers"):
        r = run.svc.get(path, run.token)
        if r.status_code != 200:
            run.bad.append(f"S3-090 {path}: {r.status_code}")
    if run.mock.log():
        run.bad.append(f"S3-090: reads made provider calls: {run.mock.log()[:3]}")
    print(f"S3-090: provider calls made by six reads: {len(run.mock.log())}")
    run.finish()


if __name__ == "__main__":
    main()
