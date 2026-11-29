"""Stage 4, lineage: header validity, the kind rule, lookalikes and origins (rules 1-4)."""
from __future__ import annotations

import asyncio

import pytest

from dossier.research.lineage import (Lineage, is_lookalike, kind_of, origin_of,
                                      origin_unresolved, url_host, valid_canonical,
                                      valid_domain)
from dossier.research.pages import page_meta

from test_research import FakeRouter, calls, run_engine

ACME = "acme-robotics.test"


def test_header_values_are_read_only_when_valid_and_the_first_line_wins():
    meta = page_meta("Kind: news\nRegistrant: WWW.Wire.TEST.\nCanonical: https://WWW.Wire.test:443/a"
                     "\nFirst-Published-By: not a domain\nRegistrant: other.test\n\n"
                     "Registrant: prose.test is not a header.")
    assert meta.registrant == "wire.test"            # normalised as a domain (§4)
    assert meta.canonical == "https://WWW.Wire.test:443/a"  # kept as written
    assert url_host(meta.canonical) == "wire.test"   # its host: port and userinfo not part of it
    assert meta.first_published_by is None           # invalid: as absent (H-01)
    assert page_meta("Kind: news\nRegistrant: a url://x\nRegistrant: ok.test\n\nx").registrant is None
    assert valid_canonical("ftp://wire.test/a") is None
    assert valid_canonical("/relative/path") is None
    assert valid_canonical("https://nodot/a") is None
    assert valid_domain("https://wire.test") is None


@pytest.mark.parametrize("url,kind,registrant,expected", [
    ("https://acme-robotics.test/about", "own", None, "own"),             # registrant = host
    ("https://acme-robotics.test/about", "own", "holding.test", "aggregator"),
    ("https://getacme.test/about", "own", None, "aggregator"),           # a lookalike
    ("https://getacme.test/about", "own", ACME, "own"),                  # H-02: states own, matches
    ("https://acme-robotics.test/about", None, None, "own"),             # default kind
    ("https://acme-robotics.test/about", None, "other.test", "aggregator"),  # S4-009
    ("https://other.test/a", None, None, "aggregator"),
    ("https://acme-robotics.test/news", "news", "other.test", "news"),   # unaffected
    ("https://r.test/1", "filing", None, "filing"),
])
def test_the_kind_rule(url, kind, registrant, expected):
    assert kind_of(url, Lineage(kind, registrant, None, None), ACME) == expected


def test_a_lookalike_states_own_with_another_registrant():
    assert is_lookalike("https://getacme.test/a", Lineage("own", "getacme-holdings.test", None, None))
    assert not is_lookalike("https://getacme.test/a", Lineage("own", None, None, None))
    assert not is_lookalike("https://getacme.test/a", Lineage(None, "x.test", None, None))
    assert not is_lookalike("https://getacme.test/a", Lineage("own", "getacme.test", None, None))


def resolve(url, lineage, served):
    """origin_of with ``served`` as the pages providers serve: url -> Lineage (None: none)."""
    fetched = []

    async def fetch(target):
        fetched.append(target)
        return served.get(target)
    return asyncio.run(origin_of(url, lineage, ACME, fetch)), fetched


def test_origin_rules_in_order():
    fpb = Lineage("own", "getacme.test", "https://orig.test/a", "wire.test")
    assert resolve("https://getacme.test/a", fpb, {}) == ("wire.test", [])  # rule 1 first
    copy = Lineage("news", "copier.test", "https://orig.test/a", None)
    served = {"https://orig.test/a": Lineage("news", "orig-owner.test", None, None)}
    assert resolve("https://copier.test/a", copy, served)[0] == "orig-owner.test"  # rule 2
    assert resolve("https://getacme.test/a", Lineage("own", "x.test", None, None), {})[0] == ACME
    assert resolve("https://n.test/a", Lineage("news", "media.test", None, None), {})[0] == "media.test"
    assert resolve("https://n.test/a", Lineage("news", None, None, None), {})[0] == "n.test"
    selfref = Lineage("news", None, "https://n.test/a", None)
    assert resolve("https://n.test/a", selfref, {}) == ("n.test", [])  # self-referring: ignored


def chain(n):
    """Pages p0 -> p1 -> ... -> pn by Canonical; the last one registered to end.test."""
    urls = [f"https://h{i}.test/p" for i in range(n + 1)]
    served = {urls[i]: Lineage("news", None, urls[i + 1], None) for i in range(1, n)}
    served[urls[n]] = Lineage("news", "end.test", None, None)
    return urls, served


def test_at_most_three_canonical_urls_in_a_row():
    urls, served = chain(3)
    assert resolve(urls[0], Lineage("news", None, urls[1], None), served)[0] == "end.test"
    urls, served = chain(4)  # a fourth would be followed: its URL's host instead
    origin, fetched = resolve(urls[0], Lineage("news", None, urls[1], None), served)
    assert origin == "h4.test" and fetched == urls[1:4]
    # a middle page sought on its own follows its own three
    assert resolve(urls[1], served[urls[1]], served)[0] == "end.test"


def test_a_cycle_ends_at_the_limit_and_an_unserved_original_gives_its_host():
    a, b = "https://a.test/x", "https://b.test/x"
    served = {a: Lineage("news", None, b, None), b: Lineage("news", None, a, None)}
    origin, fetched = resolve(a, served[a], served)  # b, a, b followed; a would be the fourth
    assert origin == "a.test" and fetched == [b, a, b]
    missing = Lineage("news", "copier.test", "https://gone.test/x", None)
    assert resolve("https://copier.test/x", missing, {})[0] == "gone.test"
    assert origin_unresolved("https://copier.test/x", missing, ACME) == "gone.test"


def page(url, header, prose, searchable=True):
    text = header + "\n\n" + prose
    return {"url": url, "text": text, "static": None, "searchable": searchable}


def test_a_build_fetches_each_original_once_by_plain_extract_and_it_is_not_evidence():
    original = "https://wire.test/2025/acme"
    pages = [
        page("https://copy-one.test/a", "Kind: news\nCanonical: " + original,
             "Dana Ruiz is the CEO of Acme Robotics."),
        page("https://copy-two.test/b", "Kind: news\nCanonical: " + original,
             "Acme Robotics was founded in 2014."),
        page(original, "Kind: news\nRegistrant: wire-group.test",
             "Acme Robotics is headquartered in Lisbon.", searchable=False),
    ]
    result, _ = run_engine(FakeRouter(pages))
    origins = {c.url: c.origin for found in result.fields.values() for c in found}
    assert origins == {"https://copy-one.test/a": "wire-group.test",
                       "https://copy-two.test/b": "wire-group.test"}
    assert original not in result.pages and "hq_city" not in result.fields  # not evidence (H-04)


def test_originals_cost_one_unit_each_and_are_reused():
    original = "https://wire.test/2025/acme"
    pages = [page(f"https://copy{i}.test/a", "Kind: news\nCanonical: " + original,
                  f"Dana Ruiz is the CEO of Acme Robotics, says copy {i}.") for i in range(3)]
    pages.append(page(original, "Kind: news", "x", searchable=False))
    router = FakeRouter(pages)
    _, spent = run_engine(router)
    assert calls(router, "extract") == [("extract", original)]
    renders = len(calls(router, "render"))
    assert spent == len(calls(router, "search")) + 25 + 3 * renders + 1


def test_an_original_no_provider_serves_gives_its_host():
    pages = [page("https://copy.test/a", "Kind: news\nCanonical: https://gone.test/x",
                  "Dana Ruiz is the CEO of Acme Robotics.")]
    result, _ = run_engine(FakeRouter(pages))
    assert {c.origin for c in result.fields["ceo"]} == {"gone.test"}
