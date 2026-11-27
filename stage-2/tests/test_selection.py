"""Stage 2: candidates, the selection rule, status, page kind and time, and the import of
a stage-1 export."""
from __future__ import annotations

import asyncio

from dossier.research import Candidate, ResearchResult
from dossier.research.evidence import Evidence
from dossier.research.pages import page_meta
from dossier.research.selection import rank, view
from dossier.research.support import Company

from test_api import ACME, Api, FIXTURE, NOW


def cand(value, url="https://a.test/x", provider="nimble", kind="own", published=None):
    return Candidate(value, url, f"{value} sentence.", provider, kind, published)


def test_authority_first_whatever_the_dates():
    old_filing = cand("A", "https://r.test/1", kind="filing", published="2001-01-01T00:00:00Z")
    new_news = cand("B", "https://n.test/1", kind="news", published="2026-01-01T00:00:00Z")
    agg = cand("C", "https://g.test/1", kind="aggregator")
    imported = cand("D", "https://i.test/1", kind=None)
    assert [c.value for c in rank([agg, new_news, imported, old_filing])][:2] == ["A", "B"]
    assert view([new_news, old_filing]).value == "A"


def test_recency_compares_instants_and_undated_rank_last():
    a = cand("A", "https://a.test/1", published="2026-01-01T10:00:00+05:00")  # 05:00Z
    b = cand("B", "https://b.test/1", published="2026-01-01T06:00:00+00:00")
    undated = cand("C", "https://0.test/1")
    assert [c.value for c in rank([undated, a, b])] == ["B", "A", "C"]


def test_url_then_provider_then_value():
    z = cand("A", "https://x.test/Z")
    a = cand("B", "https://x.test/a")
    assert rank([a, z])[0].url == "https://x.test/Z"  # "Z" < "a" by code point
    tav = cand("A", provider="tavily")
    nim = cand("A", provider="nimble")
    assert rank([tav, nim])[0].provider == "nimble"
    assert rank([cand(10000000), cand(9000000)])[0].value == 9000000


def test_status_and_citations():
    one = view([cand("Dana Ruiz", "https://a.test/1"), cand("Dana Ruiz ", "https://b.test/1")])
    assert one.status == "known" and len(one.citations) == 2
    two = view([cand("Acme Robotics Inc."), cand("Acme Robotics, Inc.", "https://b.test/2")])
    assert two.status == "contested" and len(two.citations) == 1
    assert view([cand(1), cand("1", "https://b.test/3")]).status == "contested"
    assert view([]).status == "unknown" and view([]).value is None


def test_page_kind_and_published_come_from_the_header_only():
    text = "Kind: filing\nPublished: 2026-02-20T00:00:00Z\nKind: news\n\nKind: own here."
    assert page_meta(text) == ("filing", "2026-02-20T00:00:00Z")
    assert page_meta("Kind: News\nPublished: 2026-02-20\n\nx") == (None, None)
    assert page_meta("Prose only. Kind: filing.") == (None, None)
    evidence = Evidence(Company("acme.test"))
    assert evidence.default_kind("https://www.acme.test/a") == "own"
    assert evidence.default_kind("https://ACME.test./a") == "own"
    assert evidence.default_kind("https://blog.acme.test/a") == "aggregator"
    assert evidence.default_kind("https://acme.test.evil.test/a") == "aggregator"


def test_one_candidate_per_page_and_value():
    evidence = Evidence(Company("acme-robotics.test"))
    evidence.replace_page("https://acme-robotics.test/a", "nimble", [
        "Acme Robotics was founded in 2014.", "Acme Robotics was established in 2014.",
        "Acme Robotics was incorporated in 2015."], ("own", None))
    found = evidence.candidates()["founded_year"]
    assert sorted(c.value for c in found) == [2014, 2015]
    assert {c.excerpt for c in found if c.value == 2014} == {"Acme Robotics was founded in 2014."}


def test_api_shows_contested_fields_with_ranked_candidates():
    async def t(api):
        api.engine.results[ACME] = ResearchResult(True, {"ceo": (
            cand("Sam Ortiz", "https://bizdata.test/acme", kind="aggregator",
                 published="2026-02-20T00:00:00+00:00"),
            cand("Dana Ruiz", "https://acme-robotics.test/about", kind="own",
                 published="2026-01-10T00:00:00+00:00"))})
        await api.create(ACME)
        await api.settle()
        ceo = (await api.get(ACME)).json()["fields"]["ceo"]
        assert ceo["status"] == "contested" and ceo["value"] == "Dana Ruiz"
        assert [c["value"] for c in ceo["candidates"]] == ["Dana Ruiz", "Sam Ortiz"]
        assert [c["selected"] for c in ceo["candidates"]] == [True, False]
        assert ceo["candidates"][0]["retrieved_at"] == NOW
        assert ceo["citations"] == [{"url": "https://acme-robotics.test/about",
                                     "excerpt": "Dana Ruiz sentence.", "provider": "nimble"}]
        exported = (await api.http.get("/_test/export")).json()
        assert (await api.http.post("/_test/import", json=exported)).status_code == 204
        assert (await api.get(ACME)).json()["fields"]["ceo"] == ceo
    asyncio.run(_with(t))


def test_import_of_a_stage1_export_derives_candidates_from_citations():
    async def body():
        api = Api()
        await api.reset()
        r = await api.http.post("/_test/import", json=_stage1_with_user(api))
        assert r.status_code == 204
        g = (await api.get(ACME)).json()
        ceo = g["fields"]["ceo"]
        assert ceo["status"] == "known" and ceo["value"] == "Dana Ruiz"
        assert ceo["candidates"] == [{
            "value": "Dana Ruiz", "url": "https://acme-robotics.test/about",
            "excerpt": "Dana Ruiz is the CEO of Acme Robotics.", "provider": "nimble",
            "kind": None, "published_at": None, "retrieved_at": NOW, "selected": True}]
        assert g["fields"]["hq_city"]["candidates"] == []
    asyncio.run(body())


def _stage1_with_user(api):
    token = api.tokens["u_ada"]
    return {"track": "dossier", "format_version": 1, "state": {
        "users": [{"id": "u_ada", "email": "ada@example.com", "display_name": "Ada",
                   "password_hash": "scrypt$16384$8$1$AA==$AA=="}],
        "tokens": [{"token": token, "user_id": "u_ada"}], "responses": [],
        "dossiers": [{"id": "d_1", "domain": ACME, "outcome": "ready", "researched_at": NOW,
                      "spent_units": 30,
                      "fields": {"ceo": {"value": "Dana Ruiz", "citations": [
                          {"url": "https://acme-robotics.test/about",
                           "excerpt": "Dana Ruiz is the CEO of Acme Robotics.",
                           "provider": "nimble"}]}}}]}}


async def _with(test):
    api = Api()
    await api.reset(FIXTURE)
    await test(api)
