"""Stage 4, batches: the third idempotent write path, a shared budget, and batch state."""
from __future__ import annotations

import asyncio
import json

import pytest

from dossier.research import BuildJob
from dossier.research.pool import BudgetPool

from test_api import ACME, run
from test_research import FakeRouter, _page, calls


async def post(api, body, key="b1", user="u_ada", raw=None):
    headers = api.auth(user, key)
    if raw is not None:
        headers["Content-Type"] = "application/json"
        r = await api.http.post("/batches", content=raw, headers=headers)
    else:
        r = await api.http.post("/batches", json=body, headers=headers)
    await asyncio.sleep(0)
    return r


@pytest.mark.parametrize("body,status", [
    ({"budget_units": 100}, 422),
    ({"domains": [], "budget_units": 100}, 422),
    ({"domains": [f"d{i}.test" for i in range(51)], "budget_units": 100}, 422),
    ({"domains": ["not a domain"], "budget_units": 100}, 422),
    ({"domains": ["A.test", "www.a.test."], "budget_units": 100}, 422),  # same once normalised
    ({"domains": ["a.test"]}, 422),
    ({"domains": ["a.test"], "budget_units": "10"}, 422),  # any non-integer type is 422
    ({"domains": ["a.test"], "budget_units": True}, 422),
    ({"domains": ["a.test"], "budget_units": 1.5}, 422),
    ({"domains": ["a.test"], "budget_units": None}, 422),
    ({"domains": ["a.test"], "budget_units": [1]}, 422),
    ({"domains": ["a.test"], "budget_units": 0}, 422),
    ({"domains": ["a.test"], "budget_units": 100001}, 422),
    ({"domains": "a.test", "budget_units": 100}, 400),  # domains of the wrong type
    ({"domains": ["a.test", 3], "budget_units": 100}, 400),
    ({"domains": "a.test", "budget_units": "x"}, 400),  # type checks come first (A-13)
])
def test_refused_batches(body, status):
    async def t(api):
        r = await post(api, body)
        assert r.status_code == status, r.text
        assert api.app.state.store.state.dossiers == {} and api.engine.calls == []
        assert api.app.state.store.state.batches == {}
    run(t)


def test_integer_literals_only_and_the_limits():
    async def t(api):
        assert (await post(api, None, raw=b'{"domains": ["a.test"], "budget_units": 1.0}')
                ).status_code == 422
        assert (await post(api, None, raw=b'{"domains": ["a.test"], "budget_units": 1e2}')
                ).status_code == 422
        assert (await post(api, {"domains": ["a.test"], "budget_units": 1}, key="k1")
                ).status_code == 202
        assert (await post(api, {"domains": ["b.test"], "budget_units": 100000}, key="k2")
                ).status_code == 202
        fifty = [f"d{i}.test" for i in range(50)]
        assert (await post(api, {"domains": fifty, "budget_units": 500}, key="k3")
                ).status_code == 202
        assert (await api.http.post("/batches", json={"domains": ["c.test"], "budget_units": 5},
                                    headers=api.auth())).status_code == 400  # no key
        assert (await api.http.post("/batches", json={})).status_code == 401
    run(t)


def test_a_batch_researches_new_domains_only_and_reports_its_state():
    async def t(api):
        await api.create(ACME, key="c")
        await api.settle()
        before = len(api.engine.calls)
        api.engine.gate.clear()
        r = await post(api, {"domains": [" B.test ", ACME], "budget_units": 50})
        assert r.status_code == 202
        body = r.json()
        assert body["batch_id"].startswith("b_") and body["state"] == "running"
        assert body["budget_units"] == 50 and body["spent_units"] == 0  # nothing called yet
        assert body["dossiers"] == [{"domain": "b.test", "state": "building"},
                                    {"domain": ACME, "state": "ready"}]
        assert api.engine.calls[before:] == ["b.test"]  # the existing dossier costs nothing
        api.engine.gate.set()
        await api.settle()
        done = (await api.http.get(f"/batches/{body['batch_id']}", headers=api.auth())).json()
        assert done["state"] == "done" and done["spent_units"] == 3
        assert done["dossiers"][0]["state"] == "ready"
        # a later refresh by anyone is not the batch's: it stays done, its spend final
        await api.refresh("b.test", key="r")
        await api.settle()
        again = (await api.http.get(f"/batches/{body['batch_id']}", headers=api.auth())).json()
        assert again["state"] == "done" and again["spent_units"] == 3
    run(t)


def test_replays_are_type_strict_and_other_users_see_nothing():
    async def t(api):
        first = await post(api, {"domains": ["b.test"], "budget_units": 1})
        assert first.status_code == 202
        replay = await post(api, {"domains": ["b.test"], "budget_units": 1})
        assert replay.status_code == 200 and replay.json() == first.json()
        assert len(api.app.state.store.state.batches) == 1
        assert (await post(api, {"domains": ["b.test"], "budget_units": True})).status_code == 409
        assert (await post(api, {"domains": ["c.test"], "budget_units": 1})).status_code == 409
        bid = first.json()["batch_id"]
        assert (await api.http.get(f"/batches/{bid}", headers=api.auth("u_bob"))).status_code == 404
        assert (await api.http.get("/batches/b_999", headers=api.auth())).status_code == 404
        assert (await api.http.get(f"/batches/{bid}")).status_code == 401
        everything_known = await post(api, {"domains": ["b.test"], "budget_units": 9}, key="k9")
        assert everything_known.json()["state"] == "done" and everything_known.json()["spent_units"] == 0
    run(t)


def test_the_pool_splits_evenly_and_lends_what_no_build_was_granted():
    pool = BudgetPool(100, 3)  # 33 each, 1 free
    for build in "abc":
        pool.join(build)
    assert pool.reserve("a", 33) and pool.reserve("a", 1)   # the free unit
    assert not pool.reserve("a", 1)                          # nothing more
    assert pool.reserve("b", 30)
    pool.settle("b", 10, charged=False)
    pool.finish("b")                                         # 20 used: 13 go back
    assert pool.reserve("a", 13) and not pool.reserve("a", 1)
    assert pool.reserve("c", 33) and not pool.reserve("c", 1)
    assert BudgetPool(1000, 3)._share == 80                  # never more than a build's 80


def run_pooled(pool, routers):
    """Builds of several domains at once, sharing ``pool``."""
    from dossier.research.engine import Settings, WebEngine

    async def body():
        spent = {d: [] for d in routers}

        async def one(domain, router):
            engine = WebEngine(Settings())
            engine._router = router  # noqa: SLF001
            pool.join(domain)
            job = BuildJob(domain=domain, previous={}, record_spend=spent[domain].append,
                           pool=pool)
            try:
                return await engine.research(job)
            finally:
                pool.finish(domain)
        results = await asyncio.gather(*(one(d, r) for d, r in routers.items()))
        return dict(zip(routers, results)), {d: sum(s) for d, s in spent.items()}
    return asyncio.run(body())


def corpus(domain):
    name = domain.split(".")[0].replace("-", " ").title()
    return FakeRouter([_page(f"https://{domain}/about", f"{name} was founded in 2014.\n"
                             f"{name} is headquartered in Lisbon.")])


def test_builds_share_the_batch_budget_and_skip_research_they_cannot_follow():
    domains = ["acme-robotics.test", "bolt-labs.test", "cedar-works.test"]
    routers = {d: corpus(d) for d in domains}
    results, spent = run_pooled(BudgetPool(30, 3), routers)  # 10 units a build at first
    assert sum(spent.values()) <= 30  # a build may use what builds that ended gave back
    for d, router in routers.items():
        assert calls(router, "research") == []  # 25 + 6 renders cannot fit (H-09)
        assert len([c for c in calls(router, "search") if c[1] == d]) == 1  # its domain search
        assert results[d].succeeded


def test_a_build_left_with_no_budget_ends_failed():
    """H-10: with 1 unit for 3 builds, one can make its domain search; the others obtain
    nothing and end failed."""
    domains = ["acme-robotics.test", "bolt-labs.test", "cedar-works.test"]
    results, spent = run_pooled(BudgetPool(1, 3), {d: corpus(d) for d in domains})
    assert sum(spent.values()) <= 1
    assert sum(r.succeeded for r in results.values()) <= 1
    assert all(r.succeeded == (spent[d] > 0) for d, r in results.items())


class ByProvider(FakeRouter):
    """Records each search's provider; Nimble refuses every search when ``nimble_down``."""

    def __init__(self, pages, nimble_down=False):
        super().__init__(pages)
        self.nimble_down, self.providers = nimble_down, []

    async def search(self, query, provider="nimble", **kwargs):
        self.providers.append(provider)
        if provider == "nimble" and self.nimble_down:
            from test_research import _refusal
            raise _refusal(500)
        return await super().search(query, **kwargs)


def test_tavily_searches_only_after_nimble_refuses(monkeypatch):
    monkeypatch.setenv("TAVILY_API_KEY", "local")
    down = ByProvider(corpus("acme-robotics.test").pages, nimble_down=True)
    from test_research import run_engine
    run_engine(down)
    assert "tavily" in down.providers  # Nimble refused the domain search
    poor = ByProvider(corpus("acme-robotics.test").pages)
    results, spent = run_pooled(BudgetPool(0, 1), {"acme-robotics.test": poor})
    assert poor.providers == [] and spent["acme-robotics.test"] == 0  # no budget: no Tavily


def test_the_stage4_export_is_marked_carries_batches_and_round_trips():
    async def t(api):
        r = await post(api, {"domains": ["b.test", "c.test"], "budget_units": 40})
        await api.settle()
        bid = r.json()["batch_id"]
        before = (await api.http.get(f"/batches/{bid}", headers=api.auth())).json()
        exported = (await api.http.get("/_test/export")).json()
        assert exported["state"]["stage"] == 4 and len(exported["state"]["batches"]) == 1
        assert (await api.http.post("/_test/import", json=exported)).status_code == 204
        after = (await api.http.get(f"/batches/{bid}", headers=api.auth())).json()
        assert after == before
        again = (await api.http.get("/_test/export")).json()
        assert again["state"] == exported["state"] | {"clock": again["state"]["clock"]}
        replay = await post(api, {"domains": ["b.test", "c.test"], "budget_units": 40})
        assert replay.status_code == 200 and replay.json()["batch_id"] == bid
        nxt = await post(api, {"domains": ["d.test"], "budget_units": 5}, key="b2")
        assert nxt.json()["batch_id"] != bid
    run(t)


def test_only_a_stage4_export_holds_batches():
    async def t(api):
        await post(api, {"domains": ["b.test"], "budget_units": 40})
        await api.settle()
        exported = (await api.http.get("/_test/export")).json()
        wrong = json.loads(json.dumps(exported))
        wrong["state"]["stage"] = 3
        assert (await api.http.post("/_test/import", json=wrong)).status_code == 422
        unmarked = json.loads(json.dumps(exported))
        del unmarked["state"]["stage"]  # a stage-3 shape never has batches (H-15)
        assert (await api.http.post("/_test/import", json=unmarked)).status_code == 422
    run(t)


def test_an_integer_of_any_length_out_of_range_is_422():
    async def t(api):
        for digits in ("1" + "0" * 5000, "-" + "9" * 5000, "1" + "0" * 30):
            raw = ('{"domains": ["a.test"], "budget_units": ' + digits + "}").encode()
            assert (await post(api, None, raw=raw)).status_code == 422
        assert api.app.state.store.state.batches == {}
    run(t)


class Dropping(ByProvider):
    """Nimble never answers the searches (a lost call, not a refusal)."""

    async def search(self, query, provider="nimble", **kwargs):
        if provider == "nimble":
            self.providers.append(provider)
            from web_router import ProviderError
            error = ProviderError("nimble", "connection dropped")
            error.status_code = None
            raise error
        return await super().search(query, provider=provider, **kwargs)


def test_tavily_answers_a_domain_search_nimble_lost(monkeypatch):
    """B1 (S1-064): a domain search Nimble never answers goes to Tavily too, as a refused
    one does; one for want of budget does not (above)."""
    monkeypatch.setenv("TAVILY_API_KEY", "local")
    from test_research import run_engine
    lost = Dropping(corpus("acme-robotics.test").pages)
    run_engine(lost)
    assert "tavily" in lost.providers


def test_a_build_whose_every_call_fails_ends_well_inside_the_bound(monkeypatch):
    """Every call refused after 0.95 s (fast regime): no repeat that could only end past
    the cut-off is started, so the build ends failed with room to spare."""
    import time

    from test_research import FULL, _refusal, run_engine_job

    monkeypatch.setenv("NIMBLE_BASE_URL", "http://nimble.test")  # the fast regime (R-04)
    monkeypatch.setenv("TAVILY_API_KEY", "local")

    class AllFail(FakeRouter):
        async def search(self, query, **kwargs):
            await asyncio.sleep(0.95)
            raise _refusal(500)

        async def extract(self, url, **kwargs):
            await asyncio.sleep(0.95)
            raise _refusal(500)

        async def submit_research(self, query, **kwargs):
            await asyncio.sleep(0.95)
            raise _refusal(500)

    started = time.monotonic()
    result, spent = run_engine_job(AllFail(FULL))
    assert not result.succeeded and spent == 0
    assert time.monotonic() - started < 8.5
