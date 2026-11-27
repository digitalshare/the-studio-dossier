"""Research engine tests: Appendix A support, page texts, and the engine's calls against a
fake WebRouter (no network)."""
from __future__ import annotations

import asyncio
import json
import pathlib
from types import SimpleNamespace

import pytest
from web_router import ExtractFailedError, ProviderError

from dossier.research import BuildJob, Candidate
from dossier.research.engine import Settings, WebEngine
from dossier.research.evidence import Evidence, normalise_claim
from dossier.research.pages import full_text_sentences, prose_of, snippet_sentences
from dossier.research.support import Company, supported_value

VECTORS = pathlib.Path(__file__).resolve().parents[2] / "factory" / "ledger" / "appendix-a-vectors.jsonl"
ACME = Company("acme-robotics.test")


# Appendix A

@pytest.mark.skipif(not VECTORS.exists(), reason="shared Appendix A vectors not present")
def test_appendix_a_vectors():
    mismatches = []
    for line in VECTORS.read_text().splitlines():
        row = json.loads(line)
        for field, expected in row["expected"].items():
            got = supported_value(row["excerpt"], field, Company(row["domain"]))
            if got != expected:
                mismatches.append((row["excerpt"], field, got, expected))
    assert mismatches == []


@pytest.mark.parametrize("excerpt,field,value", [
    ("Dana Ruiz has led Acme Robotics as chief executive since 2021.", "ceo", "Dana Ruiz"),
    ("Acme Robotics CEO: Sam Ortiz.", "ceo", "Sam Ortiz"),
    ("Acme Robotics was founded in 2014.", "founded_year", 2014),
    ("Acme Robotics employs about 120 people.", "headcount_range", "51-200"),
    ("Acme Robotics is reportedly in talks to raise $40M.", "funding_total", None),
    ("Acme Robotics opened a sales office in Porto.", "hq_city", None),
    ("Acme Robotics has raised $12M.", "funding_total", 12000000),
    ("Acme Robotics has raised 12 million dollars.", "funding_total", 12000000),
    ("Acme Robotics is registered as Acme Robotics, Inc. in Delaware.", "legal_name",
     "Acme Robotics, Inc."),
    ("Acme Robotics is headquartered in New York City, USA.", "hq_city", "New York City"),
])
def test_spec_examples(excerpt, field, value):
    assert supported_value(excerpt, field, ACME) == value


# Pages

def test_header_is_not_prose_and_cut_snippet_tail_is_dropped():
    text = "Kind: own\nFacts: {\"ceo\": \"Dana Ruiz\"}\n\nAcme Robotics was founded in 2014."
    assert prose_of(text) == "Acme Robotics was founded in 2014."
    assert full_text_sentences(text) == ["Acme Robotics was founded in 2014."]
    assert snippet_sentences("Acme Robotics was founded in 2014. It raised $12") == [
        "Acme Robotics was founded in 2014."]
    assert snippet_sentences("Facts: {\"ceo\": \"Dana Ruiz\"}\nAcme Robotics CEO Dana Ruiz.\n") \
        == ["Acme Robotics CEO Dana Ruiz."]
    assert full_text_sentences("CEO: Sam Ortiz leads Acme Robotics.") == [
        "CEO: Sam Ortiz leads Acme Robotics."]  # "CEO" is not a capitalised word


def test_research_claims_need_their_own_support():
    evidence = Evidence(ACME)
    assert not evidence.add_claim("ceo", "Sam Ortiz", "https://x.test/a",
                                  "Dana Ruiz is the CEO of Acme Robotics.")
    assert evidence.add_claim("funding_total", "$12M", "https://x.test/b",
                              "Acme Robotics has raised 12 million dollars.")
    assert evidence.candidates()["funding_total"][0].value == 12000000
    assert normalise_claim("headcount_range", "about 120") == "51-200"
    assert normalise_claim("founded_year", "2014") == 2014


# The engine against a fake router

def _page(url, prose):
    return {"url": url, "text": f"Kind: own\nRegistrant: x.test\n\n{prose}"}


def _refusal(status):
    error = ProviderError("nimble", f"refused with {status}")
    error.status_code = status
    return error


class FakeRouter:
    """Answers like WebRouter: lite searches with 300-character snippets, extracts with
    the served text, research with claims. ``refuse`` maps a method to how many times to
    answer it with a 429 first."""

    def __init__(self, pages, claims=(), refuse=None, down=()):
        self.pages = pages
        self.claims = list(claims)
        self.refuse = dict(refuse or {})
        self.down = set(down)
        self.calls = []

    def _gate(self, method):
        if method in self.down:
            raise _refusal(500)
        if self.refuse.get(method, 0) > 0:
            self.refuse[method] -= 1
            raise _refusal(429)

    async def search(self, query, **kwargs):
        self.calls.append(("search", query))
        self._gate("search")
        results = [SimpleNamespace(url=p["url"], title="", content=prose_of(p["text"])[:300],
                                   description=None) for p in self.pages[:10]]
        return SimpleNamespace(results=results)

    async def extract(self, url, **kwargs):
        self.calls.append(("extract", url))
        self._gate("extract")
        for page in self.pages:
            if page["url"] == url:
                return SimpleNamespace(documents=[SimpleNamespace(content=page["text"])])
        raise ExtractFailedError("nimble", "no page")

    async def submit_research(self, query, **kwargs):
        self.calls.append(("research", query))
        self._gate("research")
        structured = {c["field"]: c["value"] for c in self.claims}
        citations = [SimpleNamespace(field=f"$.{c['field']}", url=c["url"],
                                     snippet=c["excerpt"], extra={}) for c in self.claims]
        router = self

        class Run:
            async def aresult(self, timeout=None):
                router.calls.append(("research-result", query))
                router._gate("research-result")
                return SimpleNamespace(structured=structured, citations=citations)
        return Run()


def run_engine(router, previous=None):
    engine = WebEngine(Settings())
    engine._router = router  # noqa: SLF001 - inject the fake instead of building WebRouter
    spent = []
    job = BuildJob(domain="acme-robotics.test", previous=previous or {}, record_spend=spent.append)
    result = asyncio.run(engine.research(job))
    return result, sum(spent)


FULL = [
    _page("https://acme-robotics.test/about",
          "Acme Robotics is registered as Acme Robotics, Inc. in Delaware.\n"
          "Acme Robotics is headquartered in Lisbon.\nAcme Robotics was founded in 2014."),
    _page("https://acme-robotics.test/team",
          "Dana Ruiz is the CEO of Acme Robotics.\nAcme Robotics employs about 120 people.\n"
          "Acme Robotics has raised $12M."),
]


def test_all_fields_from_snippets_with_one_domain_search():
    router = FakeRouter(FULL)
    result, spent = run_engine(router)
    assert result.succeeded and set(result.fields) == {
        "legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total"}
    domain_searches = [c for c in router.calls if c == ("search", "acme-robotics.test")]
    assert len(domain_searches) == 1
    assert not any(c[0] == "research" for c in router.calls)
    assert spent == len([c for c in router.calls if c[0] in ("search", "extract")])


def test_support_beyond_the_snippet_is_read_in_full():
    filler = "Acme Robotics builds arms. " * 20
    router = FakeRouter([_page("https://acme-robotics.test/history",
                               filler + "\nAcme Robotics was founded in 2014.")])
    result, _ = run_engine(router)
    assert result.fields["founded_year"][0].value == 2014
    assert ("extract", "https://acme-robotics.test/history") in router.calls


def test_unsupported_research_claim_is_not_asserted_and_budget_holds():
    pages = [_page(f"https://acme-robotics.test/p{i}", "Acme Robotics makes arms.")
             for i in range(40)]
    claims = [{"field": "ceo", "value": "Sam Ortiz", "url": "https://r.test/x",
               "excerpt": "Dana Ruiz is the CEO of Acme Robotics."}]
    router = FakeRouter(pages, claims)
    result, spent = run_engine(router)
    assert result.succeeded and "ceo" not in result.fields
    assert spent <= 80
    assert sum(1 for c in router.calls if c[0] == "research") == 1


def test_refused_calls_cost_nothing_and_are_retried():
    router = FakeRouter(FULL, refuse={"search": 1})
    result, spent = run_engine(router)
    assert result.succeeded and len(result.fields) == 6
    answered = len(router.calls) - 1
    assert spent == answered


def test_nothing_answering_fails_the_build():
    router = FakeRouter(FULL, down={"search", "extract", "research"})
    result, spent = run_engine(router)
    assert not result.succeeded and spent == 0 and result.fields == {}


def test_refresh_rereads_the_cited_urls():
    previous = {"founded_year": (Candidate(
        2014, "https://acme-robotics.test/hidden", "Acme Robotics was founded in 2014.",
        "nimble", "own", None),)}
    pages = FULL[:1] + [_page("https://acme-robotics.test/hidden",
                              "Acme Robotics was founded in 2014.")]
    router = FakeRouter(pages)
    run_engine(router, previous)
    assert ("extract", "https://acme-robotics.test/hidden") in router.calls


def test_refused_status_check_never_restarts_a_run():
    pages = [_page("https://acme-robotics.test/p", "Acme Robotics makes arms.")]
    claims = [{"field": "ceo", "value": "Dana Ruiz", "url": "https://r.test/x",
               "excerpt": "Dana Ruiz is the CEO of Acme Robotics."}]
    router = FakeRouter(pages, claims, refuse={"research-result": 2})
    result, spent = run_engine(router)
    assert result.fields["ceo"][0].value == "Dana Ruiz"
    assert sum(1 for c in router.calls if c[0] == "research") == 1
    research_units = spent - len([c for c in router.calls if c[0] in ("search", "extract")])
    assert research_units == 25


def test_one_refused_call_does_not_disable_its_method():
    router = FakeRouter(FULL, refuse={"extract": 4})  # the first extract fails throughout
    filler = "Acme Robotics builds arms. " * 20
    router.pages = [_page("https://acme-robotics.test/a", filler + "\nAcme Robotics was founded in 2014."),
                    _page("https://acme-robotics.test/b", filler + "\nAcme Robotics is headquartered in Lisbon.")]
    result, _ = run_engine(router)
    extracts = [c for c in router.calls if c[0] == "extract"]
    assert len({u for _, u in extracts}) >= 2


def test_claims_and_snippets_follow_the_cut_rules():
    from dossier.research.evidence import normalise_claim
    assert normalise_claim("headcount_range", "60-80") == "51-200"
    assert normalise_claim("headcount_range", "150-250") is None
    assert normalise_claim("funding_total", 12000000.0) == 12000000
    evidence = Evidence(ACME)
    assert not evidence.add_claim("founded_year", 2014, "https://x.test",
                                  'Facts: {"founded_year": "Acme Robotics founded 2014"}')
    assert snippet_sentences("... Acme Robotics was founded in 2014. More text here") == []
    assert snippet_sentences("and so Acme Robotics was founded. Acme Robotics is based in Porto. x") == [
        "Acme Robotics is based in Porto."]


def test_cancelling_a_refresh_stops_its_domain_search():
    class Slow(FakeRouter):
        async def search(self, query, **kwargs):
            self.calls.append(("search", query))
            await asyncio.sleep(0.3)
            raise _refusal(500)  # refused: the search would retry if left running

    router = Slow(FULL)
    previous = {"ceo": (Candidate(
        "Dana Ruiz", "https://acme-robotics.test/team", "Dana Ruiz is the CEO of Acme Robotics.",
        "nimble", "own", None),)}

    async def body():
        engine = WebEngine(Settings())
        engine._router = router  # noqa: SLF001
        job = BuildJob(domain="acme-robotics.test", previous=previous, record_spend=lambda u: None)
        task = asyncio.ensure_future(engine.research(job))
        await asyncio.sleep(0.1)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        calls = len(router.calls)
        await asyncio.sleep(2.0)
        return calls, len(router.calls)

    before, after = asyncio.run(body())
    assert before == after == 1


def test_a_research_run_that_failed_is_not_waited_for():
    class Failed(FakeRouter):
        async def submit_research(self, query, **kwargs):
            self.calls.append(("research", query))
            router = self

            class Run:
                progress = SimpleNamespace(is_terminal=True)

                async def aresult(self, timeout=None):
                    router.calls.append(("research-result", query))
                    raise ProviderError("nimble", "run failed")
            return Run()

    filler = "Acme Robotics builds arms. " * 20
    router = Failed([_page("https://acme-robotics.test/a", filler + "\nAcme Robotics was founded in 2014.")])
    import time as _time
    started = _time.monotonic()
    result, _ = run_engine(router)
    assert _time.monotonic() - started < 5
    assert sum(1 for c in router.calls if c[0] == "research-result") == 1
    assert result.fields["founded_year"][0].value == 2014


def test_fast_regime_stops_starting_calls_at_the_cutoff(monkeypatch):
    import dossier.research.gateway as gateway
    monkeypatch.setattr(gateway, "FAST_CUTOFF", 0.0)
    router = FakeRouter(FULL)
    monkeypatch.setenv("NIMBLE_BASE_URL", "http://mock.test/nimble")
    result, spent = run_engine(router)
    assert router.calls == [] and spent == 0 and not result.succeeded


def test_a_research_run_still_queued_is_waited_for(monkeypatch):
    """Ruling N1: a run that has not answered within a second takes the build out of the
    fast regime, so it is waited for rather than dropped at the 8.8 s cut-off."""
    import dossier.research.gateway as gateway
    monkeypatch.setattr(gateway, "FAST_CUTOFF", 1.5)
    monkeypatch.setenv("NIMBLE_BASE_URL", "http://mock.test/nimble")
    claims = [{"field": "founded_year", "value": 2008, "url": "https://r.test/x",
               "excerpt": "Acme Robotics was founded in 2008."}]

    class Queued(FakeRouter):
        async def submit_research(self, query, **kwargs):
            self.calls.append(("research", query))
            ready_at = asyncio.get_running_loop().time() + 2.5
            structured = {"founded_year": 2008}
            citations = [SimpleNamespace(field="$.founded_year", url="https://r.test/x",
                                         snippet=claims[0]["excerpt"], extra={})]

            class Run:
                async def aresult(self, timeout=None):
                    while asyncio.get_running_loop().time() < ready_at:
                        await asyncio.sleep(0.05)  # polls answer at once, the run is queued
                    return SimpleNamespace(structured=structured, citations=citations)
            return Run()

    router = Queued([_page("https://acme-robotics.test/p", "Acme Robotics makes arms.")])
    result, _ = run_engine(router)
    assert result.fields["founded_year"][0].value == 2008
