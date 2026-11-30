"""F3 / F5 / F6 against the running service: an original that is also evidence is read as
evidence (S4-018, S4-022..S4-025; H-03, H-04).

    python probe_s4_originals.py gen NEW_CORPUS_DIR
    python probe_s4_originals.py run --service S --mock M      # the mock serves that corpus

cited   a copy names an original that no search returns; research cites it, answering 2 s
        late, after the original's header fetch (F6).
shared  three copies name one searchable original whose snippet shows no field (F3, F5).
Expected: both originals give their own candidate, every copy's origin is its original's
registrant, no original is fetched more than twice (header and read), billed = spent <= 80.
"""
import json
import sys
from pathlib import Path

from common import Mock, Service, args_parser, fixture

D = "orig-case.test"
FILLER = "The team writes about its tools and how customers use them every week. "
CITED, SHARED = "https://wire-a.test/release", "https://wire-b.test/release"


def gen(out):
    out.mkdir(parents=True, exist_ok=False)

    def page(url, text, canonical=None, kind="news", searchable=True):
        return {"url": url, "kind": kind, "epochs": [0, 1], "searchable": searchable,
                "published_at": None, "true_from": None, "title": "Page", "text": text,
                "facts": {}, "lineage": {"canonical": canonical, "first_published_by": None,
                                         "registrant": url.split("/")[2]}}

    pages = [page(f"https://{D}/about", "Orig Case is based in Porto.", kind="own"),
             page("https://copy-a.test/p", "Orig Case is based in Porto.", CITED),
             page(CITED, "Orig Case was founded in 2014.", searchable=False),
             page("https://copy-b.test/p", "Nadia Brook is the CEO of Orig Case.", SHARED),
             page("https://copy-c.test/p", "Orig Case is based in Porto.", SHARED),
             page("https://copy-d.test/p", "Nadia Brook is the CEO of Orig Case.", SHARED),
             page(SHARED, "Orig Case newsroom.\n" + FILLER * 40 + "\nOrig Case has 120 employees.")]
    claims = [{"field": "founded_year", "value": 2014, "url": CITED,
               "excerpt": "Orig Case was founded in 2014."}]
    (out / f"{D}.json").write_text(json.dumps(
        {"domain": D, "names": ["Orig Case"], "pages": pages,
         "research": {"nimble": {"0": claims, "1": claims}}}, indent=1))
    print(f"wrote {out}")


def main():
    p = args_parser(__doc__)
    p.add_argument("command", choices=("gen", "run"))
    p.add_argument("corpus_dir", nargs="?")
    a = p.parse_args()
    if a.command == "gen":
        return gen(Path(a.corpus_dir))
    svc, mock = Service(a.service, timeout=30), Mock(a.mock, a.token)
    failed = []
    for name, delay in (("research prompt", None), ("research 2 s late", 2.0)):
        mock.reset()
        if delay:
            mock.fault("nimble", ["research"], "delay", delay)
        svc.reset(fixture())
        token = svc.login()
        assert svc.create(token, D).status_code == 202
        body = svc.settle(token, D, 60)
        log = mock.log()
        cands = {c["url"]: (f, c["value"], c.get("origin"))
                 for f, v in body["fields"].items() for c in v.get("candidates", [])}
        bad = []
        for url, want in ((CITED, "founded_year"), (SHARED, "headcount_range")):
            if cands.get(url, ("",))[0] != want:
                bad.append(f"no {want} candidate from {url}: {cands.get(url)}")
        for copy, origin in (("a", "wire-a.test"), ("b", "wire-b.test"), ("c", "wire-b.test"),
                             ("d", "wire-b.test")):
            got = cands.get(f"https://copy-{copy}.test/p")
            if not got or got[2] != origin:
                bad.append(f"copy-{copy}: {got}, want origin {origin}")
        fetches = {u: [f"{c['provider']}/{c['method']}:{c['cost']}" for c in log
                       if u in c["urls"] and c["method"] in ("load", "extract")]
                   for u in (CITED, SHARED)}
        if any(len(v) > 2 for v in fetches.values()):
            bad.append("an original fetched more than twice")
        billed = sum(c["cost"] for c in log)
        if not billed == body["spent_units"] <= 80:
            bad.append(f"billed {billed}, spent {body['spent_units']}")
        print(("FAIL " if bad else "PASS ") + f"{name}: {body['state']}, spent {body['spent_units']}, "
              f"billed {billed}, original fetches {fetches}")
        for line in bad:
            print("    " + line)
        failed += bad
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
