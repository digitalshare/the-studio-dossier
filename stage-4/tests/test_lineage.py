"""Stage 4, lineage: header validity, the kind rule, lookalikes and origins (rules 1-4)."""
from __future__ import annotations

import asyncio

import pytest

from dossier.research.lineage import (Lineage, is_lookalike, kind_of, origin_of,
                                      origin_unresolved, url_host, valid_canonical,
                                      valid_domain)
from dossier.research.pages import header_meta, page_meta, page_sentences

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


def test_a_header_url_keeps_every_character():
    """F2: underscores in a Canonical URL are not markdown emphasis; escapes are undone."""
    meta = header_meta("Kind: news\nCanonical: https://a.test/press__final__v2\n\nx")
    assert meta.canonical == "https://a.test/press__final__v2"
    escaped = header_meta("Kind: news\nCanonical: https://a.test/press\\_\\_final\\_\\_v2\n\nx")
    assert escaped.canonical == "https://a.test/press__final__v2"
    sentences, meta = page_sentences("Kind: news\nCanonical: https://a.test/a__b__c\n\nx.")
    assert meta.canonical == "https://a.test/a__b__c"


def test_a_host_that_is_not_a_domain_still_gives_an_origin():
    """S1: an underscore makes no valid domain; the lower-cased host stands as written."""
    assert url_host("https://My_Site.test/a") == "my_site.test"
    assert origin_unresolved("https://My_Site.test/a", Lineage("news", None, None, None),
                             ACME) == "my_site.test"
    assert valid_canonical("https://my_site.test/a") is None  # still invalid as a Canonical


def read_round(pages, units, monkeypatch, kernel=True, sessions=1, slow=0.05, round_of=None,
               pool=None, domain=ACME):
    """One read round of a build (``round_of`` of the pages, in priority order; all the
    searchable ones by default) on a budget of ``units``, kernel with ``sessions`` sessions
    or render; every origin resolved as the build does before it ends. Returns
    (url -> origin, budget, router)."""
    return asyncio.run(_round(pages, units, monkeypatch, kernel, sessions, slow, round_of,
                              pool, domain))


async def _round(pages, units, monkeypatch, kernel=True, sessions=1, slow=0.05, round_of=None,
                 pool=None, domain=ACME, router=None, blind=False, then=None):
    import time

    import dossier.research.kernel as kernel_module
    from dossier.research import BuildJob
    from dossier.research.engine import Settings, _Build
    from dossier.research.gateway import Budget, Gateway, Hit
    from dossier.research.kernel import KernelPool

    if router is None:
        if kernel:
            from test_kernel import KernelRouter
            router = KernelRouter(pages, slow=slow)
        else:
            router = FakeRouter(pages)
    if kernel:
        monkeypatch.setattr(kernel_module, "MAX_SESSIONS", sessions)
    job = BuildJob(domain=domain, previous={}, record_spend=lambda u: None, pool=pool)
    if pool is not None:
        pool.join(domain)
    gw = Gateway(router, job, time.monotonic() + 300, 30.0, False, False,
                 asyncio.Semaphore(8), kernel=KernelPool(router) if kernel else None)
    gw.budget = Budget(job, units)
    build = _Build(gw, job, Settings())
    build.researched = True
    for p in pages:
        if p["searchable"]:
            build.hits[p["url"]] = Hit(p["url"], "", p["text"].split("\n\n")[1], "nimble")
            build.ranking.setdefault("q", []).append(p["url"])
    if round_of is not None:
        build.read.update(u for u in build.ranking["q"][round_of:])  # later rounds' pages
    await build._read_queue()
    if then is not None:  # something the build learns later (research, a later search)
        while pending := [t for t in build.resolving if not t.done()]:
            await asyncio.gather(*pending)
        then(build)
        await build._read_queue()
    if blind:  # the build's last step: the pages whose snippets showed nothing
        await build._read_queue(blind=True)
    while pending := [t for t in build.resolving if not t.done()]:
        await asyncio.gather(*pending)
    origins = {c.url: c.origin for cs in build.evidence.candidates().values() for c in cs}
    router.build = build  # for tests that look at the build's state afterwards
    return origins, gw.budget, router


def copy_of(url, original, prose="Dana Ruiz is the CEO of Acme Robotics."):
    return page(url, "Kind: news\nCanonical: " + original, prose)


def plain(url, prose="Acme Robotics was founded in 2014."):
    return page(url, "Kind: news", prose)


def hidden(url, registrant=None, canonical=None):
    header = "Kind: news" + (f"\nRegistrant: {registrant}" if registrant else "") + (
        f"\nCanonical: {canonical}" if canonical else "")
    return page(url, header, "x", searchable=False)


def loaded(router, url):
    return ("load", url) in router.calls or ("render", url) in router.calls


def test_r3_two_copies_take_their_units_back_from_the_lowest_queued_reads(monkeypatch):
    """R3 / C-07 (1): kernel, 4 units, one session: each copy's original takes the unit of
    the lowest-ranked read still queued (never sent); the evicted reads never load (2)."""
    pages = [copy_of("https://c1.test/a", "https://h1.test/x"),
             copy_of("https://c2.test/b", "https://h2.test/y"),
             plain("https://p3.test/c"), plain("https://p4.test/d"),
             hidden("https://h1.test/x", "agency.test"), hidden("https://h2.test/y", "wire.test")]
    origins, budget, router = read_round(pages, 4, monkeypatch)
    assert origins == {"https://c1.test/a": "agency.test", "https://c2.test/b": "wire.test"}
    assert not loaded(router, "https://p3.test/c") and not loaded(router, "https://p4.test/d")
    assert budget.spent <= 4 and budget.reserved == 0


def test_r3_a_hidden_chain_of_two_gets_both_originals(monkeypatch):
    pages = [copy_of("https://c1.test/a", "https://h1.test/x"),
             plain("https://p2.test/b"), plain("https://p3.test/c"), plain("https://p4.test/d"),
             hidden("https://h1.test/x", canonical="https://h2.test/y"),
             hidden("https://h2.test/y", "wire.test")]
    origins, budget, router = read_round(pages, 4, monkeypatch)
    assert origins["https://c1.test/a"] == "wire.test"
    assert [u for k, u in router.calls if k == "extract"] == ["https://h1.test/x",
                                                               "https://h2.test/y"]
    assert budget.spent <= 4 and budget.reserved == 0


def test_c07_a_fetch_takes_only_from_reads_ranked_below_its_page(monkeypatch):
    """C-07 (1): the copy is ranked last; the reads above it keep their units, and with
    nothing below it the original cannot be had: its host stands in (H-03)."""
    pages = [plain("https://p1.test/a"), plain("https://p2.test/b"),
             copy_of("https://c3.test/c", "https://h.test/x"), hidden("https://h.test/x", "wire.test")]
    origins, budget, router = read_round(pages, 3, monkeypatch)
    assert loaded(router, "https://p1.test/a") and loaded(router, "https://p2.test/b")
    assert origins["https://c3.test/c"] == "h.test"
    assert budget.spent <= 3 and budget.reserved == 0


@pytest.mark.parametrize("kernel,units,reads", [(False, 9, 3), (False, 12, 4), (True, 3, 3)],
                         ids=["render-9", "render-12", "kernel-3"])
def test_r4_nothing_is_held_back_from_plain_pages(kernel, units, reads, monkeypatch):
    pages = [plain(f"https://p{i}.test/a") for i in range(6)]
    _, budget, router = read_round(pages, units, monkeypatch, kernel=kernel, sessions=4)
    assert sum(loaded(router, p["url"]) for p in pages) == reads
    assert budget.spent == units


def test_r5_an_original_outside_the_round_is_fetched_for_its_header_only(monkeypatch):
    """R5: the copy's original is a page the searches found, ranked 5th, not in this round:
    one 1-unit header fetch, no render out of turn."""
    original = "https://wire.test/story"
    pages = [copy_of("https://c1.test/a", original), plain("https://p2.test/b"),
             plain("https://p3.test/c"), plain("https://p4.test/d"),
             page(original, "Kind: news\nRegistrant: wire-group.test",
                  "Acme Robotics was founded in 2014.")]
    origins, budget, router = read_round(pages, 7, monkeypatch, kernel=False, round_of=2)
    assert ("extract", original) in router.calls and ("render", original) not in router.calls
    assert origins["https://c1.test/a"] == "wire-group.test" and budget.spent == 7


def test_c07_in_a_batch_each_build_takes_back_only_its_own_units(monkeypatch):
    """C-07 in both ledgers: two builds share a tight batch budget; each copy's original
    takes a unit back from its own build's queued reads, released in the build budget and
    the pool together, and the pool's use matches what was spent."""
    from dossier.research.pool import BudgetPool

    pool = BudgetPool(8, 2)

    def corpus(name, company):
        says = f"{company} was founded in 2014."
        return [copy_of(f"https://{name}-c.test/a", f"https://{name}-h.test/x",
                        f"Dana Ruiz is the CEO of {company}."),
                plain(f"https://{name}-p2.test/b", says), plain(f"https://{name}-p3.test/c", says),
                plain(f"https://{name}-p4.test/d", says),
                hidden(f"https://{name}-h.test/x", f"{name}-wire.test")]

    async def both():
        return await asyncio.gather(
            _round(corpus("a", "Alpha One"), 4, monkeypatch, pool=pool, domain="alpha-one.test"),
            _round(corpus("b", "Beta Two"), 4, monkeypatch, pool=pool, domain="beta-two.test"))
    (oa, ba, ra), (ob, bb, rb) = asyncio.run(both())
    assert oa["https://a-c.test/a"] == "a-wire.test" and ob["https://b-c.test/a"] == "b-wire.test"
    assert not any(loaded(ra, u) for u in ("https://b-p2.test/b",))  # nothing across builds
    assert ba.spent + bb.spent <= 8 and ba.reserved == bb.reserved == 0
    assert pool._used == {"alpha-one.test": ba.spent, "beta-two.test": bb.spent}


def test_r2_a_build_waits_for_origins_that_start_while_it_waits():
    """R2: a copy whose original is another copy read in the same round, itself with a
    hidden chain: every origin is resolved when the build ends."""
    pages = [copy_of("https://a.test/1", "https://b.test/2"),
             copy_of("https://b.test/2", "https://c.test/3", "Acme Robotics was founded in 2014."),
             hidden("https://c.test/3", canonical="https://d.test/4"),
             hidden("https://d.test/4", "deep.test")]
    result, _ = run_engine(FakeRouter(pages))
    origins = {c.url: c.origin for cs in result.fields.values() for c in cs}
    assert origins == {"https://a.test/1": "deep.test", "https://b.test/2": "deep.test"}


def test_an_original_the_build_reads_anyway_is_not_fetched_again():
    """S2: an original that is itself a page due to be read is read once, as evidence."""
    original = "https://wire.test/2025/acme"
    pages = [page("https://copy.test/a", "Kind: news\nCanonical: " + original,
                  "Dana Ruiz is the CEO of Acme Robotics."),
             page(original, "Kind: news\nRegistrant: wire-group.test",
                  "Acme Robotics was founded in 2014.")]
    router = FakeRouter(pages)
    result, _ = run_engine(router)
    assert calls(router, "extract") == []  # no header-only fetch
    assert [u for k, u in router.calls if k == "render"].count(original) == 1
    assert {c.origin for c in result.fields["ceo"]} == {"wire-group.test"}
    assert original in result.pages  # read as evidence: it was due anyway


def test_a_url_with_no_host_is_never_a_usable_page():
    """C-10: a search hit or research citation whose URL has no host is skipped (no read,
    no charge, no candidate, no version), and such a Canonical is invalid (H-01)."""
    from dossier.research.lineage import usable_url, valid_canonical

    from test_research import FULL, FakeRouter, _page, calls, run_engine_job

    assert not usable_url("https:///p") and not usable_url("https://:443/p")
    assert valid_canonical("https:///p") is None
    router = FakeRouter(FULL + [_page("https:///p", "Acme Robotics was founded in 1999.")])
    result, spent = run_engine_job(router)
    assert all(url != "https:///p" for kind, url in router.calls if kind != "search")
    assert all(usable_url(c.url) for found in result.fields.values() for c in found)
    assert "https:///p" not in result.pages


@pytest.mark.parametrize("kernel,units", [(False, 9), (True, 3)], ids=["render-9", "kernel-3"])
def test_c08_a_binding_round_holds_one_unit_for_an_original(kernel, units, monkeypatch):
    """C-08: three pages sent together, the first a copy of a hidden original. The round
    binds at the route's price, so 1 unit is held and the lowest-ranked read waits: the copy
    takes the unit, its original is fetched (wire.test), and the waiting read no longer fits.
    Without the hold every unit went to the reads and the origin fell back to hidden.test."""
    pages = [copy_of("https://c1.test/a", "https://hidden.test/x"),
             plain("https://p2.test/b"), plain("https://p3.test/c"),
             hidden("https://hidden.test/x", "wire.test")]
    class SlowRenders(FakeRouter):  # renders in flight together, as with a real provider
        async def extract(self, url, provider_options=None, **kwargs):
            if (provider_options or {}).get("render"):
                await asyncio.sleep(0.05)
            return await super().extract(url, provider_options, **kwargs)

    router = None if kernel else SlowRenders(pages)
    origins, budget, router = asyncio.run(_round(pages, units, monkeypatch, kernel=kernel,
                                                 sessions=4, router=router))
    assert origins["https://c1.test/a"] == "wire.test"
    assert ("extract", "https://hidden.test/x") in router.calls
    assert not loaded(router, "https://p3.test/c")
    assert budget.spent <= units and budget.reserved == 0


def test_c08_the_held_unit_leaves_both_ledgers_once_in_a_batch(monkeypatch):
    """C-08 in a batch: the held unit is reserved in the build budget and the batch pool
    together; released (no copy) or used (a copy), each ledger ends with nothing reserved
    and the pool's count equal to what was spent."""
    from dossier.research.pool import BudgetPool

    for pages in ([plain(f"https://p{i}.test/a") for i in range(4)],
                  [copy_of("https://c1.test/a", "https://hidden.test/x"),
                   plain("https://p2.test/b"), plain("https://p3.test/c"),
                   hidden("https://hidden.test/x", "wire.test")]):
        pool = BudgetPool(9, 1)
        _, budget, _ = read_round(pages, 80, monkeypatch, kernel=False, pool=pool)
        assert budget.reserved == 0 and pool._used[ACME] == budget.spent <= 9  # noqa: SLF001


def test_c08_a_later_need_cannot_take_the_held_unit_back():
    """C-08: take-back frees only units of queued kernel reads (held under their tickets);
    the round's held unit is not one of them."""
    from dossier.research import BuildJob
    from dossier.research.gateway import Budget

    budget = Budget(BuildJob(domain=ACME, previous={}, record_spend=lambda u: None), 4)
    assert budget.reserve(1)                      # the held unit
    assert budget.reserve(1, ticket=5)            # a queued kernel read
    budget.queue(5, asyncio.Event())
    budget.take_back(1, lambda: False)            # an earlier need takes all it can
    assert budget.reserved == 1                   # only the queued read's unit went


@pytest.mark.parametrize("kernel,units", [(False, 9), (True, 3)], ids=["render-9", "kernel-3"])
def test_f2_an_original_waiting_in_the_round_is_read_as_evidence(kernel, units, monkeypatch):
    """F2 (C-08): the copy's original is the round's own lowest-ranked page, the one that
    waits for the held unit. It is read now, as evidence (its origin taken from that read),
    not fetched for its header and then left unread: all three pages are read, no unit is
    left while a page goes unread, and the origin is right."""
    original = "https://wirepage.test/p"
    pages = [copy_of("https://daily.test/p", original), plain("https://b.test/p"),
             page(original, "Kind: news\nRegistrant: wire.test",
                  "The legal name is Acme Robotics Ltd.")]

    class SlowRenders(FakeRouter):
        async def extract(self, url, provider_options=None, **kwargs):
            if (provider_options or {}).get("render"):
                await asyncio.sleep(0.05)
            return await super().extract(url, provider_options, **kwargs)

    router = None if kernel else SlowRenders(pages)
    origins, budget, router = asyncio.run(_round(pages, units, monkeypatch, kernel=kernel,
                                                 sessions=4, router=router))
    assert all(loaded(router, p["url"]) for p in pages)
    assert ("extract", original) not in router.calls  # no header-only fetch
    assert origins["https://daily.test/p"] == "wire.test"
    assert budget.spent == units and budget.reserved == 0



@pytest.mark.parametrize("kernel", [False, True], ids=["render", "kernel"])
def test_f3_an_original_that_is_a_search_result_is_still_read_as_evidence(kernel, monkeypatch):
    """F3 (S4-018, H-04): the copy's original is a search result whose snippet shows
    nothing, due only in the last step. Its header is fetched for the copy's origin, and
    it is still read as evidence in its turn; only a page fetched solely for an origin is
    left unread."""
    original = "https://wirepage.test/p"
    pages = [copy_of("https://daily.test/p", original), plain("https://b.test/p"),
             page(original, "Kind: news\nRegistrant: wire.test",
                  "The team writes about its tools every week.")]
    origins, budget, router = asyncio.run(_round(pages, 80, monkeypatch, kernel=kernel,
                                                 sessions=4, blind=True))
    assert origins["https://daily.test/p"] == "wire.test"
    assert all(loaded(router, p["url"]) for p in pages)
    assert budget.reserved == 0


@pytest.mark.parametrize("copies", [2, 3])
@pytest.mark.parametrize("kernel", [False, True], ids=["render", "kernel"])
def test_f5_copies_sharing_an_original_whose_read_failed_share_one_fetch(kernel, copies,
                                                                       monkeypatch):
    """F5 (H-03): several copies name one original, a search result of the round whose
    browser read fails (the render answers 500; on kernel the session dies first), while a
    plain extract serves it. Every copy waits for that read; the failure is recorded as
    such, so one header fetch is shared and every copy gets the true origin."""
    import dossier.research.gateway as gateway
    from test_kernel import KernelRouter
    from test_research import _refusal

    monkeypatch.setattr(gateway, "RETRY_WAIT_SECONDS", 0.001)  # the 500s are retried quickly
    original = "https://wirepage.test/p"
    pages = [copy_of(f"https://copy{i}.test/p", original) for i in range(copies)]
    pages.append(page(original, "Kind: news\nRegistrant: wire.test",
                      "The legal name is Acme Robotics Ltd."))

    def failing_render(base):
        class Router(base):
            async def extract(self, url, provider_options=None, **kwargs):
                if url == original and (provider_options or {}).get("render"):
                    self.calls.append(("render", url))
                    raise _refusal(500)
                return await super().extract(url, provider_options, **kwargs)
        return Router

    router = (failing_render(KernelRouter)(pages, die_on={original}) if kernel
              else failing_render(FakeRouter)(pages))
    origins, budget, router = asyncio.run(_round(pages, 80, monkeypatch, kernel=kernel,
                                                 sessions=4, router=router))
    assert all(origins[f"https://copy{i}.test/p"] == "wire.test" for i in range(copies))
    assert [u for k, u in router.calls if k == "extract"].count(original) == 1
    assert budget.reserved == 0



def test_f3_a_waiting_original_that_no_longer_fits_stays_an_evidence_url(monkeypatch):
    """F3 class under C-08: render, 9 units, a binding round. The held unit and the free
    room go to two copies' originals, so the round's waiting page (the first copy's
    original) no longer fits a render. Its header is fetched for the origin, and it stays
    an evidence URL (not marked read), to be read whenever room allows."""
    original = "https://wirepage.test/p"
    pages = [copy_of("https://daily.test/p", original),
             copy_of("https://echo.test/p", "https://hidden.test/x"),
             page(original, "Kind: news\nRegistrant: wire.test",
                  "The legal name is Acme Robotics Ltd."),
             hidden("https://hidden.test/x", "agency.test")]

    class SlowRenders(FakeRouter):
        async def extract(self, url, provider_options=None, **kwargs):
            if (provider_options or {}).get("render"):
                await asyncio.sleep(0.05)
            return await super().extract(url, provider_options, **kwargs)

    origins, budget, router = asyncio.run(_round(pages, 9, monkeypatch, kernel=False,
                                                 router=SlowRenders(pages)))
    assert origins["https://daily.test/p"] == "wire.test"
    assert origins["https://echo.test/p"] == "agency.test"
    assert ("extract", original) in router.calls and ("render", original) not in router.calls
    assert original not in router.build.read  # still an evidence URL
    assert budget.spent <= 9 and budget.reserved == 0



@pytest.mark.parametrize("late", ["cited", "returned"])
@pytest.mark.parametrize("kernel", [False, True], ids=["render", "kernel"])
def test_f6_an_original_cited_or_returned_later_is_still_read(kernel, late, monkeypatch):
    """F6 (S4-018, H-04): the copy's original is neither cited nor a search result when its
    header is fetched; research cites it, or a later search returns it, only afterwards. It
    is then read as evidence like any cited page or search result, and its candidate
    counts."""
    from dossier.research.gateway import Hit

    original = "https://wire.test/release"
    wire = page(original, "Kind: news\nRegistrant: wire.test",
                "The legal name is Acme Robotics Ltd.", searchable=False)
    pages = [copy_of("https://daily.test/p", original), wire]

    def learn(build):
        if late == "cited":
            build.cited.append(original)
        else:
            build.hits[original] = Hit(original, "", "The legal name is Acme Robotics Ltd.",
                                       "nimble")
            build.ranking["later"] = [original]

    origins, budget, router = asyncio.run(_round(pages, 80, monkeypatch, kernel=kernel,
                                                 sessions=4, then=learn))
    assert origins["https://daily.test/p"] == "wire.test"
    assert loaded(router, original)  # read as evidence after its header fetch
    assert original in router.build.evidence.pages
    assert router.build.evidence.candidates().get("legal_name")
