"""Stage 3: two times per value, executives, history and the change feed, as_of, /values,
and the stage-3 export and earlier-stage imports."""
from __future__ import annotations

import asyncio
from datetime import date

import pytest

from dossier.research import Candidate, ResearchResult
from dossier.research.lineage import url_host
from dossier.research.support import Company, supported_values
from dossier.timeline import BuildRecord, holding, instant

from test_api import ACME, Api, FIXTURE, NOW

T1, T2, T3 = "2026-03-02T09:00:00+00:00", "2026-03-03T09:00:00+00:00", "2026-03-04T09:00:00+00:00"


def cand(value, url, true_from=None, kind="own", provider="nimble", title=None, published=None):
    return Candidate(value, url, f"{value} sentence.", provider, kind, published, true_from, title,
                     url_host(url))


def result(fields, extra_pages=()):
    """A ready result whose pages are every candidate URL (plus pages with no candidate)."""
    pages = {c.url: (c.true_from, c.provider) for found in fields.values() for c in found}
    pages.update({url: (tf, "nimble") for url, tf in extra_pages})
    return ResearchResult(True, fields, pages)


async def build(api, fields, at=None, extra_pages=(), refresh=True):
    if at:
        await api.http.post("/_test/clock", json={"now": at})
    api.engine.results[ACME] = result(fields, extra_pages)
    if refresh and ACME in api.app.state.store.state.dossiers:
        r = await api.refresh(ACME, key=f"r-{at}-{len(api.engine.calls)}")
    else:
        r = await api.create(ACME, key=f"c-{at}")
    assert r.status_code in (200, 202), r.text
    await api.settle()


def run(test):
    async def body():
        api = Api()
        await api.reset(FIXTURE)
        await test(api)
    asyncio.run(body())


async def get(api, path):
    r = await api.http.get(path, headers=api.auth())
    return r


# Two times per value

def test_learned_at_is_the_first_gathering_and_true_from_the_selected_candidate():
    async def t(api):
        a = cand("Dana Ruiz", "https://acme-robotics.test/team", "2021-04-01")
        await build(api, {"ceo": (a,)}, refresh=False)
        await build(api, {"ceo": (a, cand("Dana Ruiz", "https://news.test/x", "2020-01-01",
                                          kind="news"))}, at=T1)
        ceo = (await get(api, f"/dossiers/{ACME}")).json()["fields"]["ceo"]
        assert ceo["true_from"] == "2021-04-01"      # the selected (own) candidate's
        assert ceo["learned_at"] == NOW               # selected since the first build
        by_url = {c["url"]: c for c in ceo["candidates"]}
        assert by_url["https://acme-robotics.test/team"]["learned_at"] == NOW
        assert by_url["https://acme-robotics.test/team"]["retrieved_at"] == T1
        assert by_url["https://news.test/x"]["learned_at"] == T1
        # gone, then back: still the first time
        await build(api, {"ceo": (cand("Lee Park", "https://acme-robotics.test/team"),)}, at=T2)
        await build(api, {"ceo": (a,)}, at=T3)
        ceo = (await get(api, f"/dossiers/{ACME}")).json()["fields"]["ceo"]
        assert ceo["candidates"][0]["learned_at"] == NOW
        assert ceo["learned_at"] == T3                # selected again by the T3 build
    run(t)


# History and feed

def test_history_types_and_feed():
    async def t(api):
        u = "https://acme-robotics.test/about"
        await build(api, {"ceo": (cand("Dana Ruiz", u, "2021-04-01"),)}, refresh=False)
        await build(api, {"ceo": (cand("Lee Park", u, "2021-04-01"),),
                          "hq_city": (cand("Lisbon", u),)}, at=T1)        # correction; change
        await build(api, {"ceo": (cand("Ann Lee", u, "2026-03-20"),),
                          "hq_city": (cand("Lisbon", u, "2020-01-01"),)}, at=T2)  # change; same
        await build(api, {}, at=T3)                                       # values disappear
        h = (await get(api, f"/dossiers/{ACME}/history")).json()["fields"]
        assert list(h) == ["legal_name", "hq_city", "ceo", "founded_year", "headcount_range",
                           "funding_total", "executives", "investors"]
        assert [e["type"] for e in h["ceo"]] == ["initial", "correction", "change", "change"]
        assert h["ceo"][-1] == {"type": "change", "value": None, "true_from": None,
                                "learned_at": T3, "citations": []}
        assert [e["type"] for e in h["hq_city"]] == ["change", "change"]
        feed = (await get(api, "/changes")).json()
        assert [(c["seq"], c["field"], c["type"]) for c in feed["changes"]] == [
            (1, "hq_city", "change"), (2, "ceo", "correction"), (3, "ceo", "change"),
            (4, "hq_city", "change"), (5, "ceo", "change")]
        assert feed["changes"][1] == {"seq": 2, "domain": ACME, "field": "ceo",
                                      "type": "correction", "from": "Dana Ruiz",
                                      "to": "Lee Park", "true_from": "2021-04-01",
                                      "learned_at": T1}
        page = (await get(api, "/changes?since=2&limit=2")).json()
        assert [c["seq"] for c in page["changes"]] == [3, 4] and page["has_more"] is True
        last = (await get(api, "/changes?since=3&limit=2")).json()
        assert [c["seq"] for c in last["changes"]] == [4, 5] and last["has_more"] is False
        for bad in ("since=-1", "since=1.5", "since=x", "limit=0", "limit=201", "since="):
            assert (await get(api, f"/changes?{bad}")).status_code == 422, bad
        assert (await api.http.get("/changes")).status_code == 401
    run(t)


def test_failed_and_unchanged_builds_add_nothing():
    async def t(api):
        u = "https://acme-robotics.test/about"
        await build(api, {"ceo": (cand("Dana Ruiz", u, "2021-04-01"),)}, refresh=False)
        await build(api, {"ceo": (cand("Dana Ruiz", u, "2022-01-01"),
                                  cand("Dana Ruiz", "https://x.test/a", kind="news"))}, at=T1)
        api.engine.results[ACME] = ResearchResult(False)
        await api.refresh(ACME, key="failed")
        await api.settle()
        h = (await get(api, f"/dossiers/{ACME}/history")).json()["fields"]
        assert [e["type"] for e in h["ceo"]] == ["initial"]
        assert (await get(api, "/changes")).json()["changes"] == []
    run(t)


# Executives

def test_titles_follow_the_ceo_rules_with_their_own_phrases():
    acme = Company("acme-robotics.test")
    assert supported_values("Ana Silva is the chief financial officer of Acme Robotics.", acme,
                            ("cfo", "coo", "cto", "ceo")) == {"cfo": "Ana Silva"}
    assert supported_values("Acme Robotics CTO: Ben Okafor.", acme,
                            ("cfo", "coo", "cto", "ceo")) == {"cto": "Ben Okafor"}
    assert supported_values("Acme Robotics CEO Dana Ruiz.", acme, ("cfo", "coo", "cto")) == {}
    assert supported_values("Acme Robotics former COO Max Weber.", acme, ("coo",)) == {}


def test_executives_value_status_citations_and_typing():
    async def t(api):
        team, news = "https://acme-robotics.test/team", "https://news.test/acme"
        await build(api, {"executives": (
            cand("Ana Silva", team, "2025-09-01", title="cfo"),
            cand("Ben Okafor", team, "2025-01-01", title="cto"),
            cand("Ben Okafor", news, "2025-02-01", title="cto", kind="news"))}, refresh=False)
        ex = (await get(api, f"/dossiers/{ACME}")).json()["fields"]["executives"]
        assert ex["value"] == [{"title": "cfo", "name": "Ana Silva"},
                               {"title": "cto", "name": "Ben Okafor"}]
        assert ex["status"] == "known" and ex["true_from"] == "2025-09-01"
        assert [c["url"] for c in ex["citations"]] == [team, team, news]
        assert [(c["title"], c["selected"]) for c in ex["candidates"]] == [
            ("cfo", True), ("cto", True), ("cto", False)]
        # cfo moves to an earlier date with another person: correction; cto stays
        await build(api, {"executives": (
            cand("Rita Moss", team, "2025-08-01", title="cfo"),
            cand("Ben Okafor", team, "2025-01-01", title="cto"),
            cand("Zed Kim", news, "2026-01-01", title="coo", kind="news"))}, at=T1)
        h = (await get(api, f"/dossiers/{ACME}/history")).json()["fields"]["executives"]
        assert [e["type"] for e in h] == ["initial", "change"]  # a coo appeared: change
        await build(api, {"executives": (
            cand("Rita Moss", team, "2025-08-01", title="cfo"),
            cand("Ben Okafor", team, "2025-01-01", title="cto"),
            cand("Zed Kim", news, "2026-01-01", title="coo", kind="news"),
            cand("Ivo Bauer", "https://agg.test/x", None, title="coo", kind="aggregator"))}, at=T2)
        ex = (await get(api, f"/dossiers/{ACME}")).json()["fields"]["executives"]
        assert ex["status"] == "contested"
        assert len((await get(api, f"/dossiers/{ACME}/history")).json()["fields"]["executives"]) == 2
    run(t)


# as_of

def test_as_of_answers_with_the_latest_ready_build_at_or_before_it():
    async def t(api):
        u = "https://acme-robotics.test/about"
        await build(api, {"ceo": (cand("Dana Ruiz", u),)}, refresh=False)
        await build(api, {"ceo": (cand("Lee Park", u),)}, at=T1)
        await build(api, {"ceo": (cand("Ann Lee", u),)}, at=T1)  # same time: later wins
        base = f"/dossiers/{ACME}?as_of="
        r = await get(api, base + "2026-03-01T09:30:00%2B00:00")
        assert r.status_code == 200
        g = r.json()
        assert g["state"] == "ready" and g["researched_at"] == NOW
        assert g["fields"]["ceo"]["value"] == "Dana Ruiz" and g["fields"]["ceo"]["learned_at"] == NOW
        # the same instant in another offset, and the spec's literal unencoded "+"
        g = (await get(api, base + "2026-03-02T10:00:00+01:00")).json()
        assert g["fields"]["ceo"]["value"] == "Ann Lee" and g["spent_units"] == 9
        assert (await get(api, base + "2026-03-01T08:59:59Z")).status_code == 404
        for bad in ("2026-03-01T09:00:00", "2026-03-01", "", "soon", "2026-13-01T00:00:00Z"):
            assert (await get(api, base + bad)).status_code == 422, bad
        assert (await get(api, "/dossiers/nobody.test?as_of=2026-03-01T09:00:00Z")).status_code == 404
    run(t)


# /values and page versions

def _versions(*dated):
    """Builds that each read one URL with the given true_from (and one candidate)."""
    builds = []
    for i, (tf, value) in enumerate(dated, start=1):
        url = "https://acme-robotics.test/p"
        fields = {"ceo": (cand(value, url, tf),)} if value else {}
        builds.append(BuildRecord(seq=i, time=_dt(i), outcome="ready", spent=0, fields=fields,
                                  pages={url: (tf, "nimble")}))
    return builds


def _dt(i):
    from datetime import datetime, timedelta, timezone
    return datetime(2026, 3, 1, 9, tzinfo=timezone.utc) + timedelta(days=i)


def _at(builds, day):
    found = holding(builds, date.fromisoformat(day), instant(_dt(99)))
    return [c.value for c in found.get("ceo", ())]


def test_page_versions_replace_and_end_each_other():
    builds = _versions(("2020-01-01", "A"), ("2024-01-01", "B"), ("2022-01-01", "C"))
    assert _at(builds, "2019-12-31") == []
    assert _at(builds, "2021-06-01") == ["A"]
    assert _at(builds, "2023-06-01") == ["C"]      # A ended by C, B replaced by C
    assert _at(builds, "2025-01-01") == ["C"]
    undated = _versions(("2020-01-01", "A"), (None, "B"))
    assert _at(undated, "2025-01-01") == []          # an undated version replaces all
    later = _versions(("2020-01-01", "A"), (None, "B"), ("2023-01-01", "C"))
    assert _at(later, "2024-01-01") == ["C"]
    empty = _versions(("2020-01-01", "A"), ("2023-01-01", None))
    assert _at(empty, "2022-01-01") == ["A"] and _at(empty, "2024-01-01") == []


def test_values_endpoint():
    async def t(api):
        u = "https://acme-robotics.test/about"
        await build(api, {"ceo": (cand("Dana Ruiz", u, "2021-04-01"),)}, refresh=False)
        await build(api, {"ceo": (cand("Lee Park", u, "2026-03-20"),)}, at=T1)
        v = (await get(api, f"/dossiers/{ACME}/values?true_at=2025-06-01")).json()
        assert v["domain"] == ACME and v["true_at"] == "2025-06-01" and v["as_of"] == T1
        assert v["fields"]["ceo"] == {"value": "Dana Ruiz", "true_from": "2021-04-01",
                                      "citations": [{"url": u, "excerpt": "Dana Ruiz sentence.",
                                                     "provider": "nimble"}]}
        assert v["fields"]["hq_city"] == {"value": None, "true_from": None, "citations": []}
        later = (await get(api, f"/dossiers/{ACME}/values?true_at=2026-04-01")).json()
        assert later["fields"]["ceo"]["value"] == "Lee Park"
        early = (await get(api, f"/dossiers/{ACME}/values?true_at=2026-04-01"
                                f"&as_of=2026-03-01T12:00:00%2B00:00")).json()
        assert early["fields"]["ceo"]["value"] == "Dana Ruiz"
        for bad in ("", "true_at=2025-02-30", "true_at=2025-6-1", "true_at=2025-06-01T00:00:00Z"):
            assert (await get(api, f"/dossiers/{ACME}/values?{bad}")).status_code == 422, bad
        r = await get(api, f"/dossiers/{ACME}/values?true_at=2025-06-01&as_of=2026-01-01T00:00:00Z")
        assert r.status_code == 404
    run(t)


# Export and import

def test_stage3_export_round_trips_history_feed_and_builds():
    async def t(api):
        u = "https://acme-robotics.test/about"
        await build(api, {"ceo": (cand("Dana Ruiz", u, "2021-04-01"),)}, refresh=False)
        await build(api, {"ceo": (cand("Lee Park", u, "2026-03-20"),)}, at=T1)
        paths = [f"/dossiers/{ACME}", f"/dossiers/{ACME}/history", "/changes",
                 f"/dossiers/{ACME}/values?true_at=2025-06-01&as_of={T1.replace('+', '%2B')}",
                 f"/dossiers/{ACME}?as_of=2026-03-01T12:00:00Z"]
        before = [(await get(api, p)).json() for p in paths]
        exported = (await api.http.get("/_test/export")).json()
        other = Api()
        await other.reset(FIXTURE)
        await other.http.post("/_test/clock", json={"now": T3})
        assert (await other.http.post("/_test/import", json=exported)).status_code == 204
        other.tokens = api.tokens
        after = [(await get(other, p)).json() for p in paths]
        assert after == before
        assert other.app.state.store.clock.now().isoformat() == T3  # import leaves the clock
    run(t)


def test_stage2_export_imports_as_one_ready_build():
    async def t(api):
        token = api.tokens["u_ada"]
        envelope = {"track": "dossier", "format_version": 1, "state": {
            "users": [{"id": "u_ada", "email": "ada@example.com", "display_name": "Ada",
                       "password_hash": "scrypt$16384$8$1$AA==$AA=="}],
            "tokens": [{"token": token, "user_id": "u_ada"}], "responses": [],
            "dossiers": [{"id": "d_1", "domain": ACME, "outcome": "ready", "researched_at": NOW,
                          "spent_units": 78, "fields": {"ceo": {"candidates": [
                              {"value": "Dana Ruiz", "url": "https://acme-robotics.test/team",
                               "excerpt": "Dana Ruiz is the CEO of Acme Robotics.",
                               "provider": "nimble", "kind": "own",
                               "published_at": "2025-03-01T23:30:00-05:00"}]}}}]}}
        assert (await api.http.post("/_test/import", json=envelope)).status_code == 204
        g = (await get(api, f"/dossiers/{ACME}")).json()
        ceo = g["fields"]["ceo"]
        assert ceo["true_from"] == "2025-03-02" and ceo["learned_at"] == NOW
        assert ceo["candidates"][0]["learned_at"] == NOW
        assert g["fields"]["executives"]["status"] == "unknown"
        h = (await get(api, f"/dossiers/{ACME}/history")).json()["fields"]
        assert [e["type"] for e in h["ceo"]] == ["initial"] and h["executives"] == []
        assert (await get(api, "/changes")).json()["changes"] == []
        assert (await get(api, f"/dossiers/{ACME}?as_of={NOW.replace('+', '%2B')}")).json()[
            "spent_units"] == 78
        assert (await get(api, f"/dossiers/{ACME}?as_of=2026-02-01T00:00:00Z")).status_code == 404
        v = (await get(api, f"/dossiers/{ACME}/values?true_at=2025-06-01")).json()
        assert v["fields"]["ceo"]["value"] == "Dana Ruiz"
    run(t)


@pytest.mark.parametrize("break_it", [
    lambda s: s["feed"].append({"seq": 0, "domain": ACME, "field": "ceo", "type": "change"}),
    lambda s: s["dossiers"][0]["builds"][0].update(time="yesterday"),
    lambda s: s["dossiers"][0]["history"]["ceo"][0].update(type="sideways"),
    lambda s: s.update(next_seq="1"),
    lambda s: s["dossiers"][0]["history"]["ceo"][0].update(build_seq=[1]),
    lambda s: s["dossiers"][0]["history"]["ceo"][0].update(value={"x": 1}),
    lambda s: s["feed"].append({"seq": 1, "domain": [ACME], "field": "ceo", "type": "change",
                                "learned_at": NOW}),
    lambda s: s["feed"].append({"seq": 1, "domain": ACME, "field": "ceo", "type": "change",
                                "from": {"x": 1}, "to": None, "learned_at": NOW}),
], ids=["feed-seq", "build-time", "history-type", "next-seq", "build-seq-list",
        "history-object", "feed-domain-list", "feed-from-object"])
def test_invalid_stage3_state_is_refused(break_it):
    async def t(api):
        await build(api, {"ceo": (cand("Dana Ruiz", "https://acme-robotics.test/a"),)},
                    refresh=False)
        exported = (await api.http.get("/_test/export")).json()
        break_it(exported["state"])
        assert (await api.http.post("/_test/import", json=exported)).status_code == 422
        assert (await get(api, f"/dossiers/{ACME}")).status_code == 200  # nothing changed
    run(t)


def test_extreme_valid_timestamps_never_raise():
    from dossier.clock import utc_date
    from dossier.research.pages import page_meta
    assert utc_date("0001-01-01T00:00:00+01:00") is None
    assert utc_date("9999-12-31T23:59:59-01:00") is None
    assert page_meta("Kind: news\nPublished: 0001-01-01T00:00:00+01:00\n\nx")[2] is None
