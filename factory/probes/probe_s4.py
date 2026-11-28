"""Stage 4: lineage, origins, corroboration over time and investors, against stage4.py.

    python probe_s4.py gen NEW_DIR
    python probe_s4.py crafted NEW_DIR --service S --mock M     # mock must serve NEW_DIR
    python probe_s4.py sample --service S --mock M              # sample epochs 0, 1, 0

After every step each dossier's current answer, history, feed, every ?as_of= and the /values
grid are compared, as in probe_s3.py, plus origin, kind, origins, corroborated and
corroborated_since.
"""
import json
from pathlib import Path

from common import args_parser
from probe_s3 import SAMPLE_STEPS, Run, page
from stage4 import Corpus4, Model4, dossier_problems4


class Run4(Run):
    model_class = Model4
    compare = staticmethod(dossier_problems4)


def lined(url, text, epochs, kind=None, registrant=None, canonical=None, first=None, **kw):
    out = page(url, text, epochs, kind, **kw)
    out["lineage"] = {"canonical": canonical, "first_published_by": first,
                      "registrant": registrant if registrant is not None else url.split("/")[2]}
    return out


def kite():   # lookalikes, own pages registered elsewhere, bad and unnormalised registrants
    n, d = "Kite Ridge", "kite-ridge.test"
    all_ = [0, 1]
    return {"domain": d, "names": [n], "pages": [
        lined(f"https://{d}/about", f"{n} CEO Dana Ruiz leads it.", all_, "own"),
        lined("https://kite-ridge-official.test/about", f"{n} CEO Fake Person leads it.", all_, "own",
              published="2026-02-01T00:00:00Z"),                     # looks like own, is not
        lined(f"https://{d}/press", f"{n} is based in Porto.", all_, "own", registrant="pr-agency.test"),
        lined("https://citynews.test/kite", f"{n} is based in Lisbon.", all_, "news",
              published="2026-01-05T00:00:00Z"),
        lined("https://mirror.test/kite", f"{n} was founded in 2014.", all_, "news",
              registrant="not a domain"),
        lined("https://other.test/kite", f"{n} was founded in 2014.", all_, "aggregator",
              registrant="WWW.Mirror.TEST."),                          # same origin as the one above
        lined("https://register.test/kite", f"{n} employs 75 people.", all_, "filing"),
        lined("https://wire.test/kite", f"{n} employs 75 people.", all_, "news",
              first="REGISTER.test"),                                  # one source with the filing
    ]}


def chain():   # canonical chains: three followed, a fourth not; unserved and unsearchable originals
    n, d = "Larch Basin", "larch-basin.test"
    both = [0, 1]
    u = lambda h: f"https://{h}.test/larch"  # noqa: E731

    def hop(host, to):
        return lined(u(host), f"{n} copy desk note from {host}.", both, "news", canonical=u(to))

    pages = [
        lined(u("three-a"), f"{n} has raised $5M.", both, "news", canonical=u("three-b")),
        hop("three-b", "three-c"), hop("three-c", "three-d"),
        lined(u("three-d"), f"{n} original note.", both, "news", registrant="threeorigin.test"),
        lined(u("four-a"), f"{n} has raised $5M.", both, "aggregator", canonical=u("four-b")),
        hop("four-b", "four-c"), hop("four-c", "four-d"), hop("four-d", "four-e"),
        lined(u("four-e"), f"{n} far original.", both, "news", registrant="faraway.test"),
        lined(u("lost"), f"{n} was founded in 2011.", both, "news", canonical="https://vanished-press.test/story"),
        lined(u("self"), f"{n} was founded in 2011.", both, "news", canonical=u("self"), registrant="selforigin.test"),
        lined(u("copy"), f"{n} is based in Leiden.", both, "news", canonical=u("hidden")),
        lined(u("hidden"), f"{n} hidden original.", both, "news", registrant="hiddenorigin.test"),
        lined(u("copy-of-lookalike"), f"{n} CEO Omar Diaz spoke.", both, "news", canonical=u("pretender")),
        lined(u("pretender"), f"{n} pretender page.", both, "own", registrant="pretender-owner.test"),
    ]
    for p in pages:
        if p["url"] == u("hidden"):
            p["searchable"] = False
    return {"domain": d, "names": [n], "pages": pages}


def standing():   # corroboration over five epochs, with a value change and its return
    n, d = "Moss Gate", "moss-gate.test"
    one = "https://alpha-post.test/moss"
    two = "https://beta-post.test/moss"
    return {"domain": d, "names": [n], "pages": [
        lined(one, f"{n} is based in Porto.", [0, 1, 2, 4], "news"),
        lined(two, f"{n} is based in Porto.", [1, 4], "news"),
        lined(one, f"{n} is based in Braga.", [3], "news"),
        lined(f"https://{d}/about", f"{n} was founded in 2015.", [0, 1, 2, 3, 4], "own"),
    ]}


def money():   # investors: names, membership, dates and how the entries are typed
    n, d = "Nettle Court", "nettle-court.test"
    own = f"https://{d}"
    a, b = "https://dealdesk.test/nettle", "https://fundwatch.test/nettle"
    return {"domain": d, "names": [n], "pages": [
        # e0: one member through the company's own page; two names with one origin each
        lined(f"{own}/investors", f"{n} is backed by Alder Ventures.", [0, 1, 2, 3, 4], "own",
              effective="2024-05-01"),
        lined(a, f"{n} counts Birch Capital as an investor.", [0, 1, 2, 3, 4], "news", effective="2024-06-01"),
        lined(f"{a}-again", f"{n} investor Birch Capital spoke.", [0, 1, 2, 3, 4], "news",
              registrant="dealdesk.test"),                          # same origin: still no member
        lined(f"{own}/ceo", f"{n} is led by Dana Ruiz.", [0, 1, 2, 3, 4], "own"),   # no amount: nobody
        lined(f"{own}/round", f"{n} raised $4M in a round led by General Atlantic.", [1, 2, 4], "own",
              effective="2024-01-15"),                              # e1: earlier date: correction
        lined(b, f"{n} investors include Birch Capital.", [2, 3], "news", effective="2025-02-01"),
        lined(f"{own}/new", f"{n} backed by Cedar Fund this year.", [3, 4], "own", effective="2026-03-01"),
        lined(f"{own}/talks", f"{n} plans to bring in investor Dune Partners.", [0, 1, 2, 3, 4], "own"),
    ]}


CRAFTED4 = [kite, chain, standing, money]
STEPS4 = [(f"s{i}", f"2026-0{i + 3}-01T09:00:00+00:00", i, {}) for i in range(5)]


def main():
    p = args_parser(__doc__)
    p.add_argument("command", choices=("gen", "crafted", "sample"))
    p.add_argument("corpus_dir", nargs="?")
    a = p.parse_args()
    if a.command == "gen":
        out = Path(a.corpus_dir)
        out.mkdir(parents=True, exist_ok=False)
        for make in CRAFTED4:
            company = make()
            for row in company["pages"]:                            # static pages live in every epoch
                if row["epochs"] in ([0, 1], [0, 1, 2, 3, 4]):
                    row["epochs"] = [0, 1, 2, 3, 4]
            (out / f"{company['domain']}.json").write_text(json.dumps(company, indent=1), encoding="utf-8")
        corpus, model = Corpus4(out), Model4()
        for label, clock, epoch, _ in STEPS4:
            for d in sorted(corpus.companies):
                model.add(d, clock, 1, corpus.versions(d, epoch))
        for d, row in sorted(model.dossiers.items()):
            print(d)
            for i, build in enumerate(row["builds"]):
                shown = {f: (v["value"] if f != "executives" else None, ",".join(v["origins"]),
                             v["corroborated"], (v["corroborated_since"] or "")[:7])
                         for f, v in build["fields"].items() if v["origins"] or v["value"] is not None}
                print("  s%d" % i, shown)
            print("  investors history:", [(e["type"], e["value"], e["true_from"]) for e in row["history"]["investors"]])
        return
    run = Run4(a, Corpus4(a.corpus_dir if a.command == "crafted" else a.corpus))
    run.print_all = True
    run.play(STEPS4 if a.command == "crafted" else SAMPLE_STEPS)
    run.finish()


if __name__ == "__main__":
    main()
