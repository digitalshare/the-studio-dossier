"""Research engine tests: Appendix A support, page texts, and the engine's calls against a
fake WebRouter (no network)."""
from __future__ import annotations

import asyncio
import json
import pathlib
from types import SimpleNamespace
from urllib.parse import urlsplit

import pytest
from web_router import ExtractFailedError, ProviderError

from dossier.research import BuildJob, Candidate
from dossier.research.engine import Settings, WebEngine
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


# The engine against a fake router

def _page(url, prose, static=None, searchable=True, kind="own"):
    """A page registered to its own host (so a ``Kind: own`` page on another host is not
    the company's own page, stage 4)."""
    header = f"Kind: {kind}\nRegistrant: {urlsplit(url).hostname}\n\n"
    return {"url": url, "text": header + prose,
            "static": None if static is None else header + static, "searchable": searchable}


def _refusal(status):
    error = ProviderError("nimble", f"refused with {status}")
    error.status_code = status
    return error


class FakeRouter:
    """Answers like WebRouter over a small corpus: lite searches return the searchable
    pages with 300-character snippets of their static text; a plain extract serves the
    static text and a rendered one the browser text; research claims cite pages.
    ``refuse`` maps a method to how many times to answer it with a 429 first."""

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
        results = [SimpleNamespace(url=p["url"], title="",
                                   content=prose_of(p["static"] or p["text"])[:300],
                                   description=None)
                   for p in self.pages if p["searchable"]][:10]
        return SimpleNamespace(results=results)

    async def extract(self, url, provider_options=None, **kwargs):
        rendered = bool(provider_options and provider_options.get("render"))
        self.calls.append(("render" if rendered else "extract", url))
        self._gate("extract")
        for page in self.pages:
            if page["url"] == url:
                text = page["text"] if rendered or not page["static"] else page["static"]
                return SimpleNamespace(documents=[SimpleNamespace(content=text)])
        raise ExtractFailedError("nimble", "no page", [])

    async def submit_research(self, query, **kwargs):
        self.calls.append(("research", query))
        self._gate("research")
        structured = {c["field"]: c["value"] for c in self.claims}
        citations = [SimpleNamespace(field=f"$.{c['field']}", url=c["url"],
                                     snippet=c["excerpt"], extra={}) for c in self.claims]
        router = self

        class Run:
            progress = SimpleNamespace(is_terminal=False)

            async def aresult(self, timeout=None):
                router.calls.append(("research-result", query))
                router._gate("research-result")
                return SimpleNamespace(structured=structured, citations=citations)
        return Run()


def run_engine(router, previous=None, settings=None):
    return run_engine_job(router, previous, settings)


def run_engine_job(router, previous=None, settings=None, **job_args):
    engine = WebEngine(settings or Settings())
    engine._router = router  # noqa: SLF001 - inject the fake instead of building WebRouter
    spent = []
    job = BuildJob(domain="acme-robotics.test", previous=previous or {}, record_spend=spent.append,
                   **job_args)
    result = asyncio.run(engine.research(job))
    return result, sum(spent)


def calls(router, kind):
    return [c for c in router.calls if c[0] == kind]


FULL = [
    _page("https://acme-robotics.test/about",
          "Acme Robotics is registered as Acme Robotics, Inc. in Delaware.\n"
          "Acme Robotics is headquartered in Lisbon.\nAcme Robotics was founded in 2014."),
    _page("https://acme-robotics.test/team",
          "Dana Ruiz is the CEO of Acme Robotics.\nAcme Robotics employs about 120 people.\n"
          "Acme Robotics has raised $12M."),
]
ALL_SIX = {"legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total"}


def test_every_evidence_page_is_read_as_browser_text():
    router = FakeRouter(FULL)
    result, spent = run_engine(router)
    assert result.succeeded and set(result.fields) == ALL_SIX
    assert calls(router, "search").count(("search", "acme-robotics.test")) == 1
    assert len(calls(router, "research")) == 1  # every build researches (ruling B-08)
    assert {u for _, u in calls(router, "render")} == {p["url"] for p in FULL}
    assert calls(router, "extract") == []  # plain text is not page text (ruling B-03)
    searches = len(calls(router, "search"))
    assert spent == searches + 25 + 3 * len(FULL)


def test_static_text_never_makes_a_candidate():
    router = FakeRouter([_page("https://acme-robotics.test/team",
                               "Priya Castillo is the chief executive of Acme Robotics.",
                               static="Ingrid Brennan is the chief executive of Acme Robotics.")])
    result, _ = run_engine(router)
    assert [c.value for c in result.fields["ceo"]] == ["Priya Castillo"]


def test_research_cited_pages_are_read_and_unsupported_claims_are_not_candidates():
    hidden = _page("https://register.test/acme", "Acme Robotics was incorporated in 2011.\n"
                   "Dana Ruiz is the CEO of Acme Robotics.", searchable=False, kind="filing")
    claims = [{"field": "ceo", "value": "Sam Ortiz", "url": hidden["url"],
               "excerpt": "Sam Ortiz runs Acme Robotics."}]
    router = FakeRouter(FULL + [hidden], claims)
    result, _ = run_engine(router)
    assert ("render", hidden["url"]) in router.calls
    founded = {c.value: c for c in result.fields["founded_year"]}
    assert founded[2011].kind == "filing" and set(founded) == {2011, 2014}
    assert "Sam Ortiz" not in {c.value for c in result.fields["ceo"]}


def test_budget_holds_and_cited_pages_are_read_first():
    pages = [_page(f"https://acme-robotics.test/p{i}", "Acme Robotics employs 120 people.")
             for i in range(40)]
    hidden = _page("https://hidden.test/acme", "Acme Robotics was founded in 2014.",
                   searchable=False)
    router = FakeRouter(pages + [hidden], [{"field": "founded_year", "value": 2014,
                                            "url": hidden["url"], "excerpt": "x"}])
    result, spent = run_engine(router)
    assert result.succeeded and spent <= 80
    assert calls(router, "render")[0] == ("render", hidden["url"])


def test_a_429_is_retried_and_never_takes_a_method_down():
    router = FakeRouter(FULL, refuse={"search": 3, "extract": 3})
    result, spent = run_engine(router)
    assert set(result.fields) == ALL_SIX
    answered = len(calls(router, "search")) - 3 + 25 + 3 * (len(calls(router, "render")) - 3)
    assert spent == answered


def test_nothing_answering_fails_the_build():
    router = FakeRouter(FULL, down={"search", "extract", "research"})
    result, spent = run_engine(router)
    assert not result.succeeded and spent == 0 and result.fields == {}


def test_a_refresh_reads_previous_pages_only_when_this_build_finds_them():
    gone = "https://old.test/acme"
    previous = {"founded_year": (Candidate(2014, gone, "Acme Robotics was founded in 2014.",
                                           "nimble", "news", None),)}
    router = FakeRouter(FULL)
    run_engine(router, previous)
    assert ("render", gone) not in router.calls  # not evidence of this build (B-06)


def test_refused_status_check_never_restarts_a_run():
    claims = [{"field": "ceo", "value": "Dana Ruiz", "url": FULL[1]["url"], "excerpt": "x"}]
    router = FakeRouter(FULL, claims, refuse={"research-result": 2})
    run_engine(router)
    assert len(calls(router, "research")) == 1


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

    import time as _time
    started = _time.monotonic()
    router = Failed(FULL)
    result, _ = run_engine(router)
    assert _time.monotonic() - started < 5
    assert len(calls(router, "research-result")) == 1
    assert set(result.fields) == ALL_SIX


def test_a_research_run_still_queued_is_waited_for(monkeypatch):
    """Ruling N1: a run that has not answered within a second takes the build out of the
    fast regime, so it is waited for rather than dropped at the 8.8 s cut-off."""
    import dossier.research.gateway as gateway
    monkeypatch.setattr(gateway, "FAST_CUTOFF", 1.5)
    monkeypatch.setenv("NIMBLE_BASE_URL", "http://mock.test/nimble")
    hidden = _page("https://hidden.test/acme", "Acme Robotics was founded in 2008.",
                   searchable=False)

    class Queued(FakeRouter):
        async def submit_research(self, query, **kwargs):
            self.calls.append(("research", query))
            ready_at = asyncio.get_running_loop().time() + 2.5
            citations = [SimpleNamespace(field="$.founded_year", url=hidden["url"],
                                         snippet="x", extra={})]

            class Run:
                progress = SimpleNamespace(is_terminal=False)

                async def aresult(self, timeout=None):
                    while asyncio.get_running_loop().time() < ready_at:
                        await asyncio.sleep(0.05)  # polls answer at once, the run is queued
                    return SimpleNamespace(structured={"founded_year": 2008},
                                           citations=citations)
            return Run()

    router = Queued([_page("https://acme-robotics.test/p", "Acme Robotics makes arms."), hidden])
    result, _ = run_engine(router)
    assert result.fields["founded_year"][0].value == 2008


def test_cancelling_a_build_stops_its_calls():
    class Slow(FakeRouter):
        async def search(self, query, **kwargs):
            self.calls.append(("search", query))
            await asyncio.sleep(0.3)
            raise _refusal(500)

    router = Slow(FULL)

    async def body():
        engine = WebEngine(Settings())
        engine._router = router  # noqa: SLF001
        job = BuildJob(domain="acme-robotics.test", previous={}, record_spend=lambda u: None)
        task = asyncio.ensure_future(engine.research(job))
        await asyncio.sleep(0.1)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        before = len(router.calls)
        await asyncio.sleep(2.0)
        return before, len(router.calls)

    before, after = asyncio.run(body())
    assert before == after


# Budget held for the research and the pages it cites (supervisor F1); the knob that skips
# unpromising pages

class ManyPages(FakeRouter):
    """Each distinct query returns the next ten searchable pages, so a build discovers
    far more promising pages than its budget can read."""

    def __init__(self, pages, claims=(), research_delay=0.0, **kwargs):
        super().__init__(pages, claims, **kwargs)
        self.answers: dict[str, list] = {}
        self.research_delay = research_delay

    async def search(self, query, **kwargs):
        self.calls.append(("search", query))
        self._gate("search")
        if query not in self.answers:
            start = 10 * len(self.answers)
            searchable = [p for p in self.pages if p["searchable"]]
            self.answers[query] = searchable[start:start + 10]
        return SimpleNamespace(results=[
            SimpleNamespace(url=p["url"], title="", content=prose_of(p["text"])[:300],
                            description=None) for p in self.answers[query]])

    async def submit_research(self, query, **kwargs):
        await asyncio.sleep(self.research_delay)
        return await super().submit_research(query, **kwargs)


PROMISING = [_page(f"https://news{i}.test/acme-robotics", "Acme Robotics employs 120 people.",
                   kind="news") for i in range(40)]
CITED = [_page(f"https://register{i}.test/acme", f"Acme Robotics was founded in {2001 + i}.",
               searchable=False, kind="filing") for i in range(5)]
CITED_CLAIMS = [{"field": "founded_year", "value": 2001 + i, "url": p["url"], "excerpt": "x"}
                for i, p in enumerate(CITED)]


@pytest.mark.parametrize("refuse,delay", [(None, 0.0), ({"research": 1}, 0.0), (None, 3.0)],
                         ids=["plain", "research-429", "research-slow"])
def test_cited_pages_are_read_however_many_pages_look_promising(refuse, delay):
    router = ManyPages(PROMISING + CITED, CITED_CLAIMS, research_delay=delay, refuse=refuse)
    result, spent = run_engine(router)
    assert spent <= 80
    assert {u for _, u in calls(router, "render")} >= {p["url"] for p in CITED}
    assert {c.value for c in result.fields["founded_year"]} == {2001 + i for i in range(5)}
    aimed = [q for _, q in calls(router, "search") if "employees" in q or "CEO" in q
             or "registered legal" in q]
    assert len({q for q in aimed if q.startswith("acme-robotics.test ")}) >= 3


def test_research_keeps_its_units_through_a_429():
    router = ManyPages(PROMISING + CITED, CITED_CLAIMS, refuse={"research": 2})
    result, spent = run_engine(router)
    assert len(calls(router, "research")) == 3  # refused twice, then accepted
    assert spent <= 80 and len(result.fields["founded_year"]) == 5


def test_unpromising_pages_are_read_by_default_and_skipped_only_when_asked():
    own = _page("https://acme-robotics.test/story", "Acme Robotics has raised $12M.")
    foreign = _page("https://blog.test/acme-robotics", "Acme Robotics was founded in 2014.",
                    kind="news")
    # snippets show no field evidence: the static text differs from the browser text
    own["static"], foreign["static"] = "Kind: own\n\nOur story.", "Kind: news\n\nA story."
    router = FakeRouter([own, foreign])
    run_engine(router)  # default: every page that names the company is read (B-07)
    assert {u for _, u in calls(router, "render")} >= {own["url"], foreign["url"]}
    router = FakeRouter([own, foreign])
    run_engine(router, settings=Settings(read_unpromising=False))
    rendered = {u for _, u in calls(router, "render")}
    assert own["url"] in rendered and foreign["url"] not in rendered  # own host still read


def test_a_previous_page_that_no_longer_names_the_company_is_read_first_of_the_blind():
    strangers = [_page(f"https://other{i}.test/page", "A page about something else.",
                       kind="news") for i in range(6)]
    previous = {"ceo": (Candidate("Dana Ruiz", strangers[-1]["url"], "x", "nimble", "news",
                                  None),)}
    router = FakeRouter(strangers)
    run_engine(router, previous)
    rendered = [u for _, u in calls(router, "render")]
    assert len(rendered) == 3 and strangers[-1]["url"] in rendered  # ruling B-06


def test_new_promising_pages_come_before_pages_that_never_gave_a_candidate():
    """H1: on a tight budget a refresh reaches the new page holding the new CEO before it
    rereads the old pages that never held a value (which stay due, never blind reads)."""
    old = [_page(f"https://acme-robotics.test/old{i}", "Acme Robotics makes robot arms.",
                 static="Acme Robotics makes robot arms.") for i in range(25)]
    new = _page("https://news.test/acme-robotics-new-ceo", "Lee Park is the CEO of Acme Robotics.",
                kind="news")
    router = ManyPages(old + [new])  # each query finds ten more pages
    from dossier.research import BuildJob
    from dossier.research.engine import Settings, WebEngine

    engine = WebEngine(Settings())
    engine._router = router  # noqa: SLF001
    job = BuildJob(domain="acme-robotics.test", previous={}, record_spend=lambda u: None,
                   known_pages={p["url"]: "nimble" for p in old})
    result = asyncio.run(engine.research(job))
    assert ("render", new["url"]) in router.calls
    assert [c.value for c in result.fields["ceo"]] == ["Lee Park"]
