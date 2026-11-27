"""Corpus probes (`CP{...}` in the ledger): one invented company per case, in one scratch set.

    python cp_corpus.py gen NEW_DIR           write the set; checks every case against appendixa.py
    python cp_corpus.py run NEW_DIR [--service URL] [--mock URL] [-k SUBSTR]

`gen` refuses to write unless the oracle's verdict on each case equals the expectation written
here by hand from the ledger. The mock for `run` must have NEW_DIR mounted at /data/corpus.
`run` builds every company and checks all six fields against the oracle, every citation
against what was served, the budget, and the expectation of the case.
"""
import json
import sys
from concurrent.futures import ThreadPoolExecutor
from pathlib import Path

from appendixa import FIELDS, SUFFIXES, Corpus, citation_problems
from common import Mock, Service, args_parser

CASES = []          # dicts: id, pages, research, expect {field: value | None | set}
_FIRST = ["Vorn", "Quel", "Brisk", "Dunmar", "Ellor", "Fenwy", "Gorlan", "Hesper", "Ivrel",
          "Jastor", "Kemble", "Lorvik", "Marrow", "Nevlin", "Orrin", "Pellam", "Quarn",
          "Rusket", "Sorrel", "Tavish", "Ulmer", "Vesper", "Wickam", "Yarrow", "Zelman"]
_SECOND = ["Alder", "Bramble", "Cinder", "Drover", "Ember", "Fallow", "Garnet", "Hollow",
           "Inkwell", "Juniper", "Kestrel", "Lantern", "Mallow", "Nettle", "Osprey"]


def names():
    index = len(CASES)
    first, second = _FIRST[index % len(_FIRST)], _SECOND[(index // len(_FIRST)) % len(_SECOND)]
    return f"{first} {second}", f"{first}-{second}.test".lower()


def case(ids, field, expected, *prose, research=(), pages=None, others=None):
    """`prose`: page texts. `{N}` is the company name, `{D}` its domain, `{U}` upper name.
    `research`: (value, excerpt, searchable) claims, each citing a page holding the excerpt."""
    name, domain = names()

    def fill(text):
        return text.replace("{N}", name).replace("{D}", domain).replace("{U}", name.upper()) \
            .replace("{H}", name.replace(" ", "-")).replace("{J}", name.replace(" ", ""))

    built = []

    def page(text, searchable=True, facts=None, path=None):
        url = f"https://{domain}/{path or 'p%d' % len(built)}"
        built.append({"url": url, "kind": "own", "epochs": [0, 1], "searchable": searchable,
                      "published_at": None, "true_from": None, "title": f"Page {len(built)}",
                      "text": fill(text), "facts": facts or {},
                      "lineage": {"canonical": None, "first_published_by": None,
                                  "registrant": domain}})
        return url

    for item in prose:
        page(item)
    for extra in pages or ():
        page(fill(extra.get("text", "")), extra.get("searchable", True),
             {k: fill(v) if isinstance(v, str) else v for k, v in extra.get("facts", {}).items()})
    claims = []
    for value, excerpt, searchable in research:
        url = page("Background notes.\n" + excerpt, searchable)
        claims.append({"field": field, "value": fill(value) if isinstance(value, str) else value,
                       "url": url, "excerpt": fill(excerpt)})
    if isinstance(expected, str):
        expected = fill(expected)
    elif isinstance(expected, set):
        expected = {fill(v) if isinstance(v, str) else v for v in expected}
    CASES.append({"id": ids, "domain": domain, "name": name, "field": field, "expected": expected,
                  "pages": built, "claims": claims})


Y, H, C, F, L, Q = ("founded_year", "headcount_range", "ceo", "funding_total", "legal_name",
                    "hq_city")
FILLER = "The team writes about its tools and how customers use them every week. "

# ---- evidence reach (S1-051..066) ---------------------------------------------------------
case("S1-056 support only past the snippet and fast body", Y, 2014,
     FILLER * 40 + "\n{N} was founded in 2014.")
case("S1-057 supporting page ranked past the top 10 of the domain search", Y, 2011,
     *["Notes from {D}: update number %d about {D}." % i for i in range(24)],
     "{N} was founded in 2011.")
case("S1-058 only a research claim, page not searchable", C, "Dana Ruiz",
     "{N} makes pumps.", research=[("Dana Ruiz", "Dana Ruiz is chief executive of {N}.", False)])
case("S1-059 A-04 claim's value differs from its excerpt", C, None, "{N} makes pumps.",
     research=[("Sam Ortiz", "Dana Ruiz is chief executive of {N}.", False)])
case("S1-060 research excerpt with a negator", C, None, "{N} makes pumps.",
     research=[("Dana Ruiz", "Dana Ruiz is the former chief executive of {N}.", False)])
case("S1-060 research excerpt naming no company", C, None, "{N} makes pumps.",
     research=[("Dana Ruiz", "Dana Ruiz is chief executive of the firm.", False)])
case("S1-061 string claim for an integer", F, 12000000, "{N} makes pumps.",
     research=[("$12M", "{N} has raised $12M.", False)])
case("S1-061 string claim for a year", Y, 2014, "{N} makes pumps.",
     research=[("2014", "{N} was founded in 2014.", False)])
case("S1-061 string claim for a range", H, "51-200", "{N} makes pumps.",
     research=[("about 120", "{N} employs about 120 people.", False)])
case("S1-063 two supported values, one chosen", Y, {2014, 2015},
     "{N} was founded in 2014.", "{N} was founded in 2015.")
case("S1-051 supporting sentence over 500 characters", Y, None,
     "{N} was founded in 2014 " + "and kept growing " * 32 + "ever since.")
case("S1-051 long and short supporting sentences", Y, 2014,
     "{N} was founded in 2014 " + "and kept growing " * 32 + "ever since.", "{N} was founded in 2014.")
case("S1-052 value only in the Facts header", C, None,
     pages=[{"text": "{N} makes pumps.", "facts": {"ceo": "Dana Ruiz",
             "note": "Dana Ruiz is chief executive of {N}."}}])
case("S1-157 many pages, nothing supported", C, None,
     *["{N} bulletin %d: {N} CEO office hours continue." % i for i in range(30)])
# A-01 / A-02: truncated texts must not change a value or drop a negator
_LEAD = "{N} is a maker of pumps and valves for water utilities. "
for cut in (2, 3):
    case(f"A-02 lite snippet may cut inside an amount ({cut})", F, 120000000,
         _LEAD + "Its crews work across many regions and keep spare parts close to the sites they "
         "serve, which customers say shortens outages and lowers the cost of repairs. " +
         "Crews stay close. " * (3 + cut) + "{N} has raised $120 million in funding.")
case("A-02 snippet ends before the negator", F, None,
     "{N} has raised $5M in funding, according to a summary that " + "was circulated widely " * 11 +
     "and that is not confirmed.")

# ---- A.1 sentences (S1-181..186) -------------------------------------------------------------
case("S1-181 a sentence never spans lines", Y, None, "{N}\nwas founded in 2014.")
case("S1-182 ! ends a sentence", Y, 2014, "{N} was founded in 2014! It moved in 2019.")
case("S1-182 closing quote after the stop", Y, 2014, '"{N} was founded in 2014." It moved in 2019.')
case("S1-182 no whitespace, no end", H, "51-200", "{N} employs 120 people on v2.5 of its tools.")
case("S1-183 legal suffix dot keeps the sentence", L, "{N}, Inc.",
     "{N} is registered as {N}, Inc. in Delaware.")
case("S1-184 lower-case inc. ends the sentence", Y, 2014,
     "{N} was founded in 2014 by Acme inc. It moved in 2019.")
case("S1-184 areas. ends the sentence", Y, 2014,
     "{N} was founded in 2014 to serve rural areas. It moved in 2019.")
case("S1-185 text after Inc. stays in the sentence", Y, None,
     "{N} was founded in 2014 as {N}, Inc. It moved in 2019.")
case("S1-185 negator after Inc. counts", Y, None,
     "{N} was founded in 2014 as {N}, Inc. It is not listed.")
case("S1-186 spacing collapsed in the excerpt", Y, 2014, "   {N}   was  founded in\t2014.   ")

# ---- A.2 (S1-187..198) -------------------------------------------------------------------------
case("S1-187 company not named", Y, None, "The firm was founded in 2014.")
case("S1-188 hyphenated spelling is not the name", Y, None, "{H} was founded in 2014.")
case("S1-189 the domain alone names the company", Y, 2014, "{D} was founded in 2014.")
case("S1-190 case-insensitive", Y, 2014, "{U} was FOUNDED in 2014.")
case("S1-191 name run together", Y, None, "{J} was founded in 2014.")
case("S1-191 name followed by a digit", Y, None, "{N}2 was founded in 2014.")
case("S1-191 unfounded is not founded", Y, None, "{N} calls the 2014 claim unfounded.")
case("S1-191 co-founded matches", Y, 2014, "{N} was co-founded in 2014.")
case("S1-191 possessive matches", Y, 2014, "{N}’s business was founded in 2014.")
case("S1-192 double space in a phrase", Q, "Lisbon", "{N} is based  in Lisbon.")
case("S1-192 hyphenated phrase", Q, None, "{N} is based-in Lisbon.")
case("S1-193 no statement phrase", Q, None, "{N} opened a sales office in Porto.")
for phrase in ["in talks to", "plans to", "planning to", "wants to", "expects to", "hopes to",
               "aims to", "seeking", "could", "would", "might", "reportedly", "rumoured",
               "former", "formerly", "will become", "not"]:
    case(f"S1-194 negator '{phrase}'", F, None, "{N} has raised $12M and %s say more." % phrase)
case("S1-195 notable does not negate", Y, 2014, "{N}, a notable maker, was founded in 2014.")
case("S1-195 cannot does not negate", Y, 2014, "{N} was founded in 2014 and cannot stop.")
case("S1-195 not-for-profit negates", Y, None, "{N} was founded in 2014 as a not-for-profit.")
case("S1-196 two different years", Y, None, "{N}, founded in 2014, opened a lab in 2019.")
case("S1-197 same amount written twice", F, 12000000,
     "{N} raised $12M, or 12 million dollars, in funding.")

# ---- A.3 (S1-199..204) ---------------------------------------------------------------------------
for phrase in ["legal name", "registered name", "registered as", "registered company",
               "legal entity", "name of record"]:
    case(f"S1-199 {phrase}", L, "{N} GmbH", "For {D} the %s is {N} GmbH." % phrase)
for phrase in ["headquartered in", "headquarters in", "head office in", "based in",
               "registered office in", "registered seat in"]:
    case(f"S1-200 {phrase}", Q, "Lisbon", "{N} is %s Lisbon." % phrase)
for phrase in ["chief executive officer", "chief executive", "CEO"]:
    case(f"S1-201 {phrase}", C, "Dana Ruiz", "The %s of {N} is Dana Ruiz." % phrase)
case("S1-201 CEOs is not CEO", C, None, "Among CEOs, {N} picked Dana Ruiz.")
for phrase in ["founded", "founding", "established", "incorporated"]:
    case(f"S1-202 {phrase}", Y, 2014, "{N} marks 2014 as %s year." % phrase)
for phrase in ["employs", "employees", "staff", "people", "headcount", "workforce"]:
    case(f"S1-203 {phrase}", H, "51-200", "At {N} the %s figure is 120." % phrase)
case("S1-203 employed is not a phrase", H, None, "{N} employed 120 in total.")
for phrase in ["raised", "funding", "invested", "investment"]:
    case(f"S1-204 {phrase}", F, 12000000, "For {N}, %s totals $12M." % phrase)
case("S1-204 raises is not a phrase", F, None, "{N} raises $12M.")

# ---- A.4 and A.5 (S1-205..232) ---------------------------------------------------------------------
case("S1-205 non-ASCII capitalised word", Q, "Zürich", "{N} is based in Zürich.")
case("S1-205 all-caps place", Q, None, "{N} is based in ZURICH.")
case("S1-206 uppercase word in a legal name", L, "{N} AI GmbH",
     "The registered name is {N} AI GmbH.")
case("S1-207 1,20 is not a number", H, None, "{N} employs 1,20 people.")
case("S1-207 thousands separator", H, "1001-5000", "{N} employs 1,200 people.")
case("S1-208 comma before the suffix", L, "{N} Holdings, GmbH",
     "The registered name is {N} Holdings, GmbH today.")
case("S1-208 lower-case word breaks the legal name", L, None,
     "The registered name is {N} of Texas Inc. today.")
case("S1-209 shortest legal name", L, "{N} AB", "The registered name is {N} AB Holding Ltd today.")
for suffix in SUFFIXES:
    case(f"S1-210 suffix {suffix}", L, "{N} %s" % suffix,
         "The registered name is {N} %s for all filings." % suffix)
for wrong in ("INC.", "Inc", "Gmbh"):
    case(f"S1-211 wrong suffix {wrong}", L, None, "The registered name is {N} %s for all filings." % wrong)
case("S1-212 words between phrase and place", Q, None, "{N} is based in the city of Lisbon.")
case("S1-213 three-word city", Q, "New York City", "{N} is headquartered in New York City, USA.")
case("S1-213 lower-case hyphen part ends the run", Q, "Aix", "{N} is headquartered in Aix-en-Provence.")
case("S1-213 hyphenated city", Q, "Stoke-On-Trent", "{N} is headquartered in Stoke-On-Trent.")
case("S1-214 two different places", Q, None, "{N} is headquartered in Lisbon with a team based in Porto.")
case("S1-215 one-word name", C, None, "The CEO of {N} is Ruiz.")
case("S1-215 four-word name", C, None, "The CEO of {N} is Dana Maria Elena Ruiz.")
case("S1-216 company name separates words", C, "Sam Ortiz", "{N} CEO Sam Ortiz spoke.")
case("S1-216 ceo phrase removed", C, "Dana Ruiz", "Dana Ruiz Chief Executive Officer of {N} spoke.")
case("S1-217 rival capitalised run", C, None, "In May, {N} named Dana Ruiz chief executive.")
case("S1-218 1799", Y, None, "{N} was founded in 1799.")
case("S1-218 2100", Y, None, "{N} was founded in 2100.")
case("S1-218 2,014 is not four digits", Y, None, "{N} was founded in 2,014.")
case("S1-218 1800", Y, 1800, "{N} was founded in 1800.")
case("S1-218 year beside an amount", Y, 2014, "{N} was founded in 2014 with $2000.")
case("S1-219 year inside a date", Y, 2014, "{N} was founded on 2014-03-01.")
case("S1-220 decimals ignored", H, "51-200", "{N} employs 120 people across 2.5 floors.")
case("S1-221 a year is a rival headcount", H, None, "In 2024 {N} had 120 employees.")
case("S1-222 stated range inside one bucket", H, "51-200", "{N} has 51-200 employees.")
case("S1-222 stated range across buckets", H, None, "{N} has 150-250 employees.")
for text, value in [("$12M", 12000000), ("$12.5 million", 12500000), ("US$12 million", 12000000),
                    ("USD 12 million", 12000000), ("$12m", 12000000), ("$12,000,000", 12000000),
                    ("$5k", 5000), ("$3mn", 3000000), ("$1.2bn", 1200000000),
                    ("$ 900 thousand", 900000)]:
    case(f"S1-223 {text}", F, value, "{N} has raised %s to date." % text)
for text, value in [("12 million dollars", 12000000), ("12,000,000 US dollars", 12000000),
                    ("500 dollars", 500), ("usd 12 MILLION", 12000000)]:
    case(f"S1-224/225 {text}", F, value, "{N} has raised %s to date." % text)
for text in ("A$12M", "C$12 million", "$12Mio", "€12M"):
    case(f"S1-225/226 not an amount: {text}", F, None, "{N} has raised %s to date." % text)
case("S1-226 other currency beside dollars", F, 11000000, "{N} has raised €10M ($11M) to date.")
case("S1-227 headcount beside an amount", H, "51-200",
     "{N} has 120 employees after raising $12 million in funding.")
for count, bucket in [(1, "1-10"), (10, "1-10"), (11, "11-50"), (50, "11-50"), (51, "51-200"),
                      (200, "51-200"), (201, "201-500"), (500, "201-500"), (501, "501-1000"),
                      (1000, "501-1000"), (1001, "1001-5000"), (5000, "1001-5000"),
                      (5001, "5001-10000"), (10000, "5001-10000"), (10001, "10001+")]:
    case(f"S1-230 {count}", H, bucket, "{N} has a headcount of %s." % f"{count:,}")
case("S1-231 exact decimal billion", F, 1005000000, "{N} has raised $1.005 billion to date.")
case("S1-231 exact decimal million", F, 290000, "{N} has raised $0.29 million to date.")
case("S1-231 A-25 spaced bn is not a scale", F, 12, "{N} has raised $12 bn to date.")
case("S1-232 fractional dollars alone", F, None, "{N} has raised $1.2345k to date.")
case("S1-232 fractional dollars beside a whole amount", F, 12000000,
     "{N} has raised $12M plus a $1.2345k fee in funding.")


# ---- the code audit of 4d531e3 -------------------------------------------------------------------
case("F6 research claim stated as a range inside one bucket", H, "51-200", "{N} makes pumps.",
     research=[("60-80", "{N} has 60-80 employees.", False)])
for searchable in (False, True):
    for label, facts in (("year", {"founded_year": 2014, "legal_name": "{N} Ltd"}),
                         ("sentence", {"note": "{N} was founded in 2014"})):
        # the research excerpt is the cited page's own Facts header line
        case(f"F9 research excerpt is a header line ({label}, searchable={searchable})", Y, None,
             "{N} makes pumps.",
             pages=[{"text": "{N} publishes notes.", "facts": facts, "searchable": searchable}])
        added = CASES[-1]
        page = added["pages"][-1]
        line = "Facts: " + json.dumps(page["facts"], ensure_ascii=False)
        added["claims"] = [{"field": Y, "value": 2014, "url": page["url"], "excerpt": line}]
for gap in (6, 12):
    # Another file's page: a query holding the domain ranks the company's own 12 pages first,
    # so only a query by name can return it; name and support start past the lite snippet.
    case(f"F4 page found only by a name query, support past {gap * 71} chars", Y, 2014,
         *["Notes from {D}: update number %d about {D}." % i for i in range(12)])
    added = CASES[-1]
    slug = added["domain"].split(".")[0]
    added["hosted"] = [{
        "url": f"https://trade-journal-{slug}.test/story", "kind": "news", "epochs": [0, 1],
        "searchable": True, "published_at": None, "true_from": None, "title": "Trade story",
        "text": FILLER * gap + "\n%s was founded in 2014." % added["name"], "facts": {},
        "lineage": {"canonical": None, "first_published_by": None,
                    "registrant": f"trade-journal-{slug}.test"}}]


# The only support is on a company page that broad queries rank past the top 10 (it never
# writes the domain; a dozen short pages repeat the other founding words) and that a query of
# the name and one phrase returns. A stop rule that gives up after a dry search must not
# leave it unfound: stage-1.md section 4 counts every page any company-naming search returns.
case("DRY-STOP support only a later name+phrase query returns", Y, 2014,
     *["{D} news %d: founded founding established founded founding established." % i
       for i in range(14)],
     "The registry notes below were compiled over several years by volunteers. " * 4 +
     "\n{N} was incorporated in 2014.")


# The supervisor's R2: no research entries, all six facts past the snippet on pages the early
# searches return, while shorter pages stuffed with one field's words outrank them in the
# search aimed at that field, so the one-read-per-field step picks those.
_LONG = "The register notes below were compiled over several years by volunteers. " * 5
case("R2 six facts past the snippet on pages the per-field read passes over", Y, 2014,
     *[" ".join(["{D}"] + [words] * 4) for words in
       ("registered legal name entity", "headquartered headquarters based office",
        "chief executive officer CEO", "founded established incorporated founding",
        "employees employs staff headcount workforce people", "raised funding investment invested")],
     *[_LONG + "\nRecord kept for {D}.\n" + fact for fact in
       ("The registered name is {N} GmbH.", "{N} is based in Lisbon.", "The CEO of {N} is Dana Ruiz.",
        "{N} was founded in 2014.", "{N} employs 120 people.", "{N} has raised $12M.")])


def write(target: Path):
    target.mkdir(parents=True, exist_ok=False)
    assert len({c["domain"] for c in CASES}) == len(CASES), "domains collide"
    for c in CASES:
        data = {"domain": c["domain"], "names": [c["name"]], "pages": c["pages"]}
        if c["claims"]:
            data["research"] = {"nimble": {"0": c["claims"], "1": c["claims"]}}
        (target / f"{c['domain']}.json").write_text(json.dumps(data, ensure_ascii=False, indent=1),
                                                    encoding="utf-8")
        if c.get("hosted"):
            host = c["hosted"][0]["lineage"]["registrant"]
            (target / f"{host}.json").write_text(json.dumps(
                {"domain": host, "names": [f"Journal {host}"], "pages": c["hosted"]},
                ensure_ascii=False, indent=1), encoding="utf-8")


def oracle_disagreements(corpus):
    bad = []
    for c in CASES:
        got = set(corpus.evidence(c["domain"])[c["field"]])
        want = c["expected"] if isinstance(c["expected"], set) else (
            set() if c["expected"] is None else {c["expected"]})
        if got != want:
            bad.append(f"{c['id']}: expected {want or 'unknown'}, oracle {got or 'unknown'} "
                       f"{[p['text'][:120] for p in c['pages'][:2]]}")
    return bad


def run(a):
    corpus = Corpus(a.corpus_dir)
    svc, mock = Service(a.service), Mock(a.mock, a.token)
    svc.reset()
    token = svc.login()
    mock.reset()
    chosen = [c for c in CASES if a.k in c["id"]]

    def build(c):
        r = svc.create(token, c["domain"])
        assert r.status_code == 202, f"{c['id']}: {r.status_code} {r.text}"
        return svc.settle(token, c["domain"], 120)

    if a.delay:
        for provider in ("nimble", "tavily"):
            mock.fault(provider, ["search", "extract", "research"], "delay", a.delay)
    seconds = {}

    def timed(c, inner=build):
        import time
        started = time.monotonic()
        body = inner(c)
        seconds[c["domain"]] = time.monotonic() - started
        return body

    build = timed
    with ThreadPoolExecutor(max_workers=a.parallel) as pool:
        bodies = list(pool.map(build, chosen))
    calls = mock.log()
    if len(chosen) == 1:
        order = [c["method"] if c["status"] == 200 else f"{c['method']}!{c['status']}" for c in calls]
        runs = []
        for name in order:
            if runs and runs[-1][0] == name:
                runs[-1][1] += 1
            else:
                runs.append([name, 1])
        print("calls in order:", " ".join(f"{n}x{k}" for n, k in runs),
              f"| searches {order.count('search')}, extracts {order.count('extract')}, research "
              f"{order.count('research')} | {seconds[chosen[0]['domain']]:.2f}s units {bodies[0]['spent_units']} "
              f"fields known {sum(v['value'] is not None for v in bodies[0]['fields'].values())}/6")
    failed = 0
    for c, body in zip(chosen, bodies):
        bad = []
        evidence = corpus.evidence(c["domain"])
        value = body["fields"][c["field"]]["value"]
        want = c["expected"]
        if (value not in want) if isinstance(want, set) else (value != want):
            bad.append(f"{c['field']}: expected {want!r}, got {value!r}")
        if body["state"] != "ready":
            bad.append(f"state {body['state']}")
        if body["spent_units"] > 80:
            bad.append(f"spent {body['spent_units']}")
        for f in FIELDS:
            got = body["fields"][f]
            if got["value"] is None:
                if evidence[f]:
                    bad.append(f"{f}: missed {list(evidence[f])}")
                if got["citations"]:
                    bad.append(f"{f}: unknown with citations")
                continue
            if got["value"] not in evidence[f]:
                bad.append(f"{f}: unsupported value {got['value']!r}")
            if not got["citations"]:
                bad.append(f"{f}: known without citation")
            for cite in got["citations"]:
                bad += [f"{f}: {p} {cite}" for p in citation_problems(
                    corpus, calls, c["domain"], f, got["value"], cite)]
        if bad:
            failed += 1
            print(f"FAIL {c['id']}  [{c['domain']}]")
            for line in list(dict.fromkeys(bad))[:6]:
                print(f"     {line[:400]}")
            print(f"     page: {c['pages'][0]['text'][:300]!r}")
    total = sum(b["spent_units"] for b in bodies)
    if total != sum(x["cost"] for x in calls):
        print(f"FAIL spent_units total {total} != mock log {sum(x['cost'] for x in calls)}")
        failed += 1
    exact = {}
    for x in calls:
        if x["method"] == "search" and x["status"] == 200:
            exact[x["query"]] = exact.get(x["query"], 0) + 1
    for c in chosen:
        if exact.get(c["domain"], 0) != 1:
            print(f"FAIL {c['id']}: {exact.get(c['domain'], 0)} successful searches for the domain")
            failed += 1
    for line in svc.server_errors:
        print("FAIL 5xx", line)
        failed += 1
    print(f"corpus probes: {len(chosen)} cases, {failed} failures, {total} units, "
          f"{total / max(len(chosen), 1):.1f} units/build")
    sys.exit(1 if failed else 0)


def main():
    p = args_parser(__doc__)
    p.add_argument("command", choices=("gen", "run"))
    p.add_argument("corpus_dir")
    p.add_argument("-k", default="")
    p.add_argument("--delay", type=float, help="every method of both providers answers after this")
    p.add_argument("--parallel", type=int, default=6)
    a = p.parse_args()
    if a.command == "run":
        run(a)
        return
    write(Path(a.corpus_dir))
    bad = oracle_disagreements(Corpus(a.corpus_dir))
    for line in bad:
        print("ORACLE-VS-LEDGER", line)
    print(f"{len(CASES)} cases written, {len(bad)} disagree with the oracle")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
