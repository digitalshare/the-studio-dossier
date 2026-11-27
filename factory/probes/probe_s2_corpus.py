"""Stage-2 scratch companies (producer probes on rulings R2-1 and the supervisor's F1).

    python probe_s2_corpus.py gen NEW_DIR
    python probe_s2_corpus.py run NEW_DIR [--service URL] [--mock URL]   # mock must serve NEW_DIR

R2-1 (`long-*`): pages of over 1000 characters on other hosts whose first 300 characters show no
field phrase, with candidates (and a rival value) further down. `long-named` names the company
in those first 300 characters, `long-unnamed` does not. Every candidate of stage2.py's oracle
is expected.

F1 (`crowded`): 22 searchable pages whose snippets show field phrases, plus six searchable:false
pages each cited by one research claim and each holding a rival value. Too much to read in 80
units, so: every cited page is read and its candidates are present, and research is called.
Run plainly, with the research run answered 429 once, and with research delayed 3 s.
"""
import json
import sys
from pathlib import Path

from appendixa import FIELDS, PHRASES, citation_problems, words
from common import Mock, Service, args_parser
from stage2 import Corpus2

PAD = ("The trade desk gathers short reports from readers across the region every single week "
       "and sorts them before publication so that busy readers can skim them quickly. ")


def page(url, text, kind=None, published=None, searchable=True):
    return {"url": url, "kind": kind, "epochs": [0, 1], "searchable": searchable,
            "published_at": published, "true_from": None, "title": "Report", "text": text,
            "facts": {}, "lineage": {"canonical": None, "first_published_by": None,
                                     "registrant": url.split("/")[2]}}


def long_company(domain, name, named):
    lead = (f"{name} is in this week's digest. " if named else "This week's digest follows. ")
    body = [f"{name} CEO Sam Ortiz spoke.", f"{name} was founded in 2009.",
            f"{name} employs 900 people.", f"{name} has raised $40M."]
    pages = [page(f"https://{domain}/about", f"{name} makes pumps.\n{name} CEO Dana Ruiz leads it.\n"
                  f"{name} was founded in 2014.\n{name} is based in Lisbon.", "own")]
    for i, sentence in enumerate(body):
        host = f"digest{i}-{domain.split('.')[0]}x.test" if named else f"regional-digest{i}-{'a' if i % 2 else 'b'}.test"
        text = lead + PAD * 3 + "\n" + sentence + "\n" + PAD * 4
        assert len(text) > 1000 and sentence not in text[:300]
        assert not any(words(w).search(text[:300]) for ws in PHRASES.values() for w in ws), \
            f"field phrase in the first 300 characters: {text[:300]!r}"
        url = f"https://{host}/story-{i}" if not named else f"https://weekly-notes{i}.test/{domain.split('.')[0][:3]}-{i}"
        pages.append(page(url, text, "news", f"2026-0{i + 1}-10T10:00:00Z"))
    return {"domain": domain, "names": [name], "pages": pages}


def crowded_company(domain, name):
    phrases = [f"{name} CEO notes, issue %d.", f"{name} was founded long ago, part %d.",
               f"{name} staff picnic, album %d.", f"{name} funding questions, column %d.",
               f"{name} registered name explained, note %d.", f"{name} headquarters in focus, tour %d."]
    pages = [page(f"https://{domain}/news/{i}", phrases[i % 6] % i + "\nMore soon.", "own" if i < 8 else None)
             for i in range(22)]
    hidden = {"legal_name": (f"The registered name is {name} GmbH.", f"{name} GmbH"),
              "hq_city": (f"{name} is based in Porto.", "Porto"),
              "ceo": (f"The CEO of {name} is Mara Quint.", "Mara Quint"),
              "founded_year": (f"{name} was founded in 1998.", 1998),
              "headcount_range": (f"{name} employs 75 people.", "51-200"),
              "funding_total": (f"{name} has raised $7M.", 7000000)}
    claims = []
    for i, (field, (sentence, value)) in enumerate(hidden.items()):
        url = f"https://filings-{i}.test/{domain}"
        pages.append(page(url, "Filing extract.\n" + sentence, "filing", "2026-02-01T00:00:00Z", False))
        claims.append({"field": field, "value": value, "url": url, "excerpt": sentence})
    return {"domain": domain, "names": [name], "pages": pages,
            "research": {"nimble": {"0": claims, "1": claims}}}


COMPANIES = [long_company("pellam-alder.test", "Pellam Alder", True),
             long_company("quarn-bramble.test", "Quarn Bramble", False),
             crowded_company("rusket-cinder.test", "Rusket Cinder")]
LABEL = {"pellam-alder.test": "long-named", "quarn-bramble.test": "long-unnamed",
         "rusket-cinder.test": "crowded"}


def build(svc, mock, token, domain, fault):
    mock.reset()
    if fault == "research 429 once":
        mock.fault("nimble", ["research"], "throttle")
    if fault == "research delayed 3 s":
        mock.fault("nimble", ["research"], "delay", 3)
    r = svc.create(token, domain)
    assert r.status_code == 202, r.text
    body = svc.settle(token, domain, 120)
    return body, mock.log()


def run(a):
    corpus = Corpus2(a.corpus_dir)
    svc, mock = Service(a.service, timeout=15), Mock(a.mock, a.token)
    failed = 0
    cases = [("pellam-alder.test", None), ("quarn-bramble.test", None), ("rusket-cinder.test", None),
             ("rusket-cinder.test", "research 429 once"), ("rusket-cinder.test", "research delayed 3 s")]
    for domain, fault in cases:
        svc.reset()
        token = svc.login()
        body, calls = build(svc, mock, token, domain, fault)
        truth, expected = corpus.candidates(domain), corpus.expected(domain)
        bad = []
        read = {u for c in calls if c["method"] == "extract" and c["status"] == 200 for u in c["urls"]}
        missing = {f: [(c["value"], c["url"]) for c in truth[f]
                       if (c["value"], c["url"]) not in {(g["value"], g["url"]) for g in body["fields"][f]["candidates"]}]
                   for f in FIELDS}
        extra = [(f, g["value"], g["url"]) for f in FIELDS for g in body["fields"][f]["candidates"]
                 if (g["value"], g["url"]) not in {(c["value"], c["url"]) for c in truth[f]}]
        wrong = [(f, (body["fields"][f]["value"], body["fields"][f]["status"]), expected[f])
                 for f in FIELDS if (body["fields"][f]["value"], body["fields"][f]["status"]) != expected[f]]
        for f in FIELDS:
            for g in body["fields"][f]["candidates"]:
                bad += [f"citation {p}" for p in citation_problems(corpus, calls, domain, f, g["value"], g)]
        if extra:
            bad.append(f"EXTRA {extra[:4]}")
        if body["spent_units"] > 80 or body["spent_units"] != sum(c["cost"] for c in calls):
            bad.append(f"spent {body['spent_units']} vs log {sum(c['cost'] for c in calls)}")
        research = [c for c in calls if c["method"] == "research"]
        if not any(c["status"] == 200 for c in research):
            bad.append(f"no answered research call: {[c['status'] for c in research]}")
        searchable = [p["url"] for p in corpus.companies[domain]["pages"] if p.get("searchable", True)]
        returned = {i["url"] for c in calls if c["method"] == "search" for i in c["served"]}
        if domain == "rusket-cinder.test":
            cited = [p["url"] for p in corpus.companies[domain]["pages"] if not p.get("searchable", True)]
            unread = [u for u in cited if u not in read]
            if unread:
                bad.append(f"{len(unread)} of {len(cited)} research-cited pages not read: {unread}")
            gone = [(f, v, u) for f in FIELDS for v, u in missing[f] if u in cited]
            if gone:
                bad.append(f"candidates of cited pages missing: {gone}")
        else:
            gone = [(f, v, u) for f in FIELDS for v, u in missing[f]]
            if gone:
                bad.append(f"MISSING candidates {len(gone)}: {gone[:6]}")
            if wrong:
                bad.append(f"WRONG selected/status {wrong}")
        failed += bool(bad)
        order = [c["method"] + ("" if c["status"] == 200 else f"!{c['status']}") for c in calls]
        print(f"{'FAIL' if bad else 'PASS'} {LABEL[domain]}{' / ' + fault if fault else ''}: state "
              f"{body['state']} units {body['spent_units']}; searches {order.count('search')}, rendered "
              f"extracts {order.count('extract')}, research {len(research)} {[c['status'] for c in research]}; "
              f"searchable pages returned {len(set(searchable) & returned)}/{len(searchable)}, read "
              f"{len(set(searchable) & read)}; candidates missing {sum(map(len, missing.values()))} of "
              f"{sum(map(len, truth.values()))}; fields wrong vs oracle {len(wrong)}", flush=True)
        for line in list(dict.fromkeys(bad))[:6]:
            print(f"     {line[:460]}")
    mock.reset()
    for line in svc.server_errors:
        print("FAIL 5xx", line)
        failed += 1
    sys.exit(1 if failed else 0)


def main():
    p = args_parser(__doc__)
    p.add_argument("command", choices=("gen", "run"))
    p.add_argument("corpus_dir")
    a = p.parse_args()
    if a.command == "run":
        run(a)
        return
    out = Path(a.corpus_dir)
    out.mkdir(parents=True, exist_ok=False)
    for company in COMPANIES:
        (out / f"{company['domain']}.json").write_text(json.dumps(company, indent=1), encoding="utf-8")
    corpus = Corpus2(out)
    for company in COMPANIES:
        d = company["domain"]
        print(LABEL[d], {f: (v, s, len(corpus.candidates(d)[f])) for f, (v, s) in corpus.expected(d).items()})


if __name__ == "__main__":
    main()
