"""In-process API tests with a fake research engine (no provider is reached).

Run from the stage folder with Starlette, httpx and pytest installed:
    python -m pytest -q tests
"""
from __future__ import annotations

import asyncio
import json

import httpx
import pytest

from dossier.app import create_app
from dossier.research import Candidate, ResearchResult

NOW = "2026-03-01T09:00:00+00:00"
FIXTURE = {"now": NOW, "users": [
    {"id": "u_ada", "email": "ada@example.com", "password": "correct horse", "display_name": "Ada"},
    {"id": "u_bob", "email": "bob@example.com", "password": "correct horse", "display_name": "Bob"},
]}
ACME = "acme-robotics.test"
LEGAL = (Candidate("Acme Robotics, Inc.", "https://acme-robotics.test/about",
                   "Acme Robotics is registered as Acme Robotics, Inc. in Delaware.", "nimble",
                   "own", None, origin="acme-robotics.test"),)


class FakeEngine:
    """Answers from ``results`` (default: succeeded, nothing known) after ``gate`` opens,
    charging ``spend`` units per build."""

    def __init__(self) -> None:
        self.results: dict[str, ResearchResult] = {}
        self.gate = asyncio.Event()
        self.gate.set()
        self.spend = 3
        self.calls: list[str] = []
        self.previous: list[dict] = []

    async def research(self, job):
        self.calls.append(job.domain)
        self.previous.append(job.previous)
        job.record_spend(self.spend)
        await self.gate.wait()
        return self.results.get(job.domain, ResearchResult(succeeded=True))


class Api:
    def __init__(self, engine: FakeEngine | None = None) -> None:
        self.engine = engine or FakeEngine()
        self.app = create_app(self.engine)
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),
                                      base_url="http://test")
        self.tokens: dict[str, str] = {}

    async def reset(self, fixture=FIXTURE):
        r = await self.http.post("/_test/reset", json=fixture)
        assert r.status_code == 204, r.text
        for user in fixture["users"]:
            r = await self.http.post("/auth/login", json={"email": user["email"],
                                                         "password": user["password"]})
            self.tokens[user["id"]] = r.json()["token"]

    def auth(self, user="u_ada", key=None):
        headers = {"Authorization": f"Bearer {self.tokens[user]}"}
        if key is not None:
            headers["Idempotency-Key"] = key
        return headers

    async def create(self, domain, key="k1", user="u_ada", body=None):
        payload = body if body is not None else {"domain": domain}
        r = await self.http.post("/dossiers", json=payload, headers=self.auth(user, key))
        await asyncio.sleep(0)  # let a started build make its first step
        return r

    async def refresh(self, domain, key="r1", user="u_ada", **kwargs):
        r = await self.http.post(f"/dossiers/{domain}/refresh", headers=self.auth(user, key),
                                 **kwargs)
        await asyncio.sleep(0)
        return r

    async def get(self, domain, user="u_ada"):
        return await self.http.get(f"/dossiers/{domain}", headers=self.auth(user))

    async def settle(self):
        for _ in range(100):
            if not self.app.state.store.state.tasks:
                return
            await asyncio.sleep(0.01)
        raise AssertionError("builds did not finish")


def run(test):
    """Run an async test body against a fresh, reset service."""
    async def body():
        api = Api()
        await api.reset()
        await test(api)
    asyncio.run(body())


def code(response):
    return response.json()["error"]["code"]


# Create, read, build lifecycle

def test_create_build_and_read():
    async def t(api):
        api.engine.gate.clear()
        api.engine.results[ACME] = ResearchResult(True, {"legal_name": LEGAL})
        r = await api.create(" WWW.Acme-Robotics.TEST. ")
        assert r.status_code == 202
        assert r.json() == {"dossier_id": r.json()["dossier_id"], "domain": ACME,
                            "state": "building"}
        g = (await api.get(ACME)).json()
        assert g["state"] == "building" and g["researched_at"] is None
        assert g["spent_units"] == 3
        assert all(f == {"value": None, "status": "unknown", "true_from": None,
                         "learned_at": None, "citations": [], "candidates": [], "origins": [],
                         "corroborated": False, "corroborated_since": None}
                   for f in g["fields"].values())
        assert list(g["fields"]) == ["legal_name", "hq_city", "ceo", "founded_year",
                                     "headcount_range", "funding_total", "executives", "investors"]
        await api.http.post("/_test/clock", json={"now": "2026-03-01T10:00:00+00:00"})
        api.engine.gate.set()
        await api.settle()
        g = (await api.get("www.acme-robotics.test", user="u_bob")).json()
        assert g["state"] == "ready" and g["researched_at"] == NOW
        assert g["fields"]["legal_name"]["value"] == "Acme Robotics, Inc."
        assert g["fields"]["legal_name"]["citations"][0]["provider"] == "nimble"
        r = await api.create(ACME, key="k2")
        assert r.status_code == 200 and r.json()["state"] == "ready"
        assert api.engine.calls == [ACME]
    run(t)


def test_failed_refresh_keeps_fields_and_spend_accumulates():
    async def t(api):
        api.engine.results[ACME] = ResearchResult(True, {"legal_name": LEGAL})
        await api.create(ACME)
        await api.settle()
        before = (await api.get(ACME)).json()
        api.engine.results[ACME] = ResearchResult(False)
        await api.http.post("/_test/clock", json={"now": "2026-03-02T09:00:00+00:00"})
        assert (await api.refresh(ACME)).status_code == 202
        await api.settle()
        after = (await api.get(ACME)).json()
        assert after["state"] == "failed" and after["fields"] == before["fields"]
        assert after["researched_at"] == NOW and after["spent_units"] == 6
        # A failed dossier re-POSTed: 200 failed, no build.
        r = await api.create(ACME, key="k9")
        assert r.status_code == 200 and r.json()["state"] == "failed"
        assert len(api.engine.calls) == 2
        assert api.engine.previous == [{}, {"legal_name": LEGAL}]
    run(t)


def test_refresh_while_building_starts_no_second_build():
    async def t(api):
        api.engine.gate.clear()
        await api.create(ACME)
        r = await api.refresh("ACME-ROBOTICS.test", key="r1")
        assert r.status_code == 202 and r.json()["domain"] == ACME
        assert (await api.refresh(ACME, key="r2")).status_code == 202
        assert api.engine.calls == [ACME]
        assert (await api.refresh("nope.test")).status_code == 404
        assert code(await api.refresh("localhost", key="r3")) == "validation_failed"
        api.engine.gate.set()
    run(t)


# Idempotency

def test_replay_reuse_and_order_of_checks():
    async def t(api):
        api.engine.gate.clear()
        first = await api.create(ACME)
        api.engine.gate.set()
        await api.settle()
        replay = await api.http.post("/dossiers", content=json.dumps(
            {"zz": 1, "domain": ACME}), headers=api.auth(key="k1"))
        assert replay.status_code == 200 and replay.json() == first.json()
        assert replay.json()["state"] == "building"
        for body in ({"domain": "ACME-robotics.test"}, {}, {"domain": 5}, {"domain": None},
                     {"domain": "localhost"}):
            assert code(await api.create(ACME, body=body)) == "idempotency_key_reuse"
        r = await api.http.post("/dossiers", content="{bad", headers=api.auth(key="k1"))
        assert code(r) == "malformed_request"
        assert (await api.create(ACME)).json() == first.json()
        # Other user, same key: independent.
        assert (await api.create("other.test", user="u_bob")).status_code == 202
        # A key whose request failed is a first use.
        assert code(await api.create("localhost", key="k5")) == "validation_failed"
        assert (await api.create("second.test", key="k5")).status_code == 202
        # Missing and over-long keys; 401 first.
        r = await api.http.post("/dossiers", json={"domain": ACME})
        assert code(r) == "unauthenticated"
        r = await api.http.post("/dossiers", json={"domain": ACME}, headers=api.auth())
        assert code(r) == "missing_idempotency_key"
        assert code(await api.create(ACME, key="x" * 256)) == "validation_failed"
        assert (await api.create("third.test", key="x" * 255)).status_code == 202
        assert len(api.engine.calls) == 4
    run(t)


def test_refresh_replay_ignores_body_and_paths_are_independent():
    async def t(api):
        await api.create(ACME)
        await api.settle()
        first = await api.refresh(ACME, key="r1")
        await api.settle()
        again = await api.refresh(ACME, key="r1", content="{bad")
        assert again.status_code == 200 and again.json() == first.json()
        assert again.json()["state"] == "building"
        assert (await api.refresh("ACME-robotics.test", key="r1")).status_code == 202
        await api.settle()
        assert (await api.refresh("www.acme-robotics.test", key="k1")).status_code == 202
        assert len(api.engine.calls) == 4
        # Refresh of an unknown dossier fails 404; the key stays a first use.
        assert (await api.refresh("later.test", key="r9")).status_code == 404
        await api.create("later.test", key="c9")
        await api.settle()
        assert (await api.refresh("later.test", key="r9")).status_code == 202
    run(t)


def test_concurrent_identical_and_competing_requests():
    async def t(api):
        api.engine.gate.clear()
        same = await asyncio.gather(*(api.create(ACME, key="kk") for _ in range(30)))
        assert sorted(r.status_code for r in same) == [200] * 29 + [202]
        assert len({json.dumps(r.json(), sort_keys=True) for r in same}) == 1
        other = await asyncio.gather(*(api.create(d, key=f"k{i}", user=u) for i, (d, u) in
                                       enumerate([("WWW.b.test", "u_ada"), ("b.test", "u_bob"),
                                                  ("b.test.", "u_ada")] * 5)))
        assert sorted(r.status_code for r in other) == [200] * 14 + [202]
        assert len({r.json()["dossier_id"] for r in other}) == 1
        assert sorted(api.engine.calls) == [ACME, "b.test"]
        api.engine.gate.set()
    run(t)


# Reset and export/import

def test_reset_during_build_leaks_nothing():
    async def t(api):
        api.engine.gate.clear()
        await api.create(ACME)
        await api.reset()
        api.engine.gate.set()
        await asyncio.sleep(0.05)
        assert (await api.get(ACME)).status_code == 404
        assert (await api.create(ACME)).status_code == 202  # same key: first use again
        await api.settle()
        assert (await api.get(ACME)).json()["spent_units"] == 3
    run(t)


def test_export_import_round_trip_during_build():
    async def t(api):
        api.engine.results[ACME] = ResearchResult(True, {"legal_name": LEGAL})
        await api.create(ACME)
        await api.settle()
        ready = (await api.get(ACME)).json()
        api.engine.gate.clear()
        await api.create("new.test", key="k2")
        await api.http.post("/_test/clock", json={"now": "2026-04-01T09:00:00+00:00"})
        await api.refresh(ACME, key="r1")
        exported = (await api.http.get("/_test/export")).json()
        assert exported["track"] == "dossier" and exported["format_version"] == 1
        assert "correct horse" not in json.dumps(exported)

        other = Api()
        await other.reset({"now": NOW, "users": [{"id": "u_zed", "email": "z@e.st",
                                                  "password": "correct horse",
                                                  "display_name": "Z"}]})
        zed = other.tokens["u_zed"]
        body = json.dumps(exported, indent=2)
        for _ in range(2):
            r = await other.http.post("/_test/import", content=body)
            assert r.status_code == 204, r.text
        other.tokens = api.tokens
        assert (await other.get(ACME)).json() == ready
        fresh = (await other.get("new.test")).json()
        assert fresh["state"] == "failed" and fresh["researched_at"] is None
        assert fresh["spent_units"] == 0
        r = await other.http.get("/dossiers", headers={"Authorization": f"Bearer {zed}"})
        assert code(r) == "unauthenticated"
        replay = await other.refresh(ACME, key="r1")
        assert replay.status_code == 200 and replay.json()["state"] == "building"
        assert code(await other.create("x.test", key="k2")) == "idempotency_key_reuse"
        assert other.engine.calls == []
        r = await other.http.post("/auth/login", json={"email": "ada@example.com",
                                                      "password": "correct horse"})
        assert r.json()["user_id"] == "u_ada"
        api.engine.gate.set()
    run(t)


@pytest.mark.parametrize("envelope", [
    {}, {"track": "x", "format_version": 1, "state": {}},
    {"track": "dossier", "format_version": 2, "state": {}},
    {"track": "dossier", "format_version": 1, "state": {}},
    {"track": "dossier", "format_version": 1, "state": {
        "users": [], "tokens": [{"token": "t", "user_id": ["u"]}], "dossiers": [],
        "responses": []}},
])
def test_invalid_import_is_422_and_changes_nothing(envelope):
    async def t(api):
        r = await api.http.post("/_test/import", json=envelope)
        assert r.status_code == 422 and code(r) == "validation_failed"
        assert (await api.http.get("/dossiers", headers=api.auth())).status_code == 200
    run(t)


# Listing

def test_list_filter_order_and_paging():
    async def t(api):
        api.engine.results["zeta.test"] = ResearchResult(True, {"legal_name": (Candidate(
            "Zeta Zürich AG", LEGAL[0].url, LEGAL[0].excerpt, "nimble", "own", None,
            origin="acme-robotics.test"),)})
        for i, d in enumerate(["b-c.test", "zeta.test", "b.test", "a.test"]):
            await api.create(d, key=f"k{i}")
        await api.settle()
        h = api.auth()
        names = lambda r: [d["domain"] for d in r.json()["dossiers"]]  # noqa: E731
        r = await api.http.get("/dossiers", headers=h)
        assert names(r) == ["a.test", "b-c.test", "b.test", "zeta.test"]
        assert r.json()["has_more"] is False
        assert r.json()["dossiers"][3]["legal_name"] == "Zeta Zürich AG"
        assert names(await api.http.get("/dossiers?q=ZÜRICH", headers=h)) == ["zeta.test"]
        assert names(await api.http.get("/dossiers?q=B.T", headers=h)) == ["b.test"]
        assert names(await api.http.get("/dossiers?q=%25", headers=h)) == []
        r = await api.http.get("/dossiers?limit=2&offset=1&limit=50", headers=h)
        assert names(r) == ["b-c.test", "b.test"] and r.json()["has_more"] is True
        r = await api.http.get("/dossiers?offset=" + "9" * 5000, headers=h)
        assert r.status_code == 200 and r.json() == {"dossiers": [], "has_more": False}
        for bad in ("1e1", "4.0", "+4", "", " 5", "0", "201", "9" * 5000):
            r = await api.http.get(f"/dossiers?limit={bad}", headers=h)
            assert code(r) == "validation_failed", bad
    run(t)


# Domains and errors

@pytest.mark.parametrize("raw", ["acme.test..", "localhost", "http://acme.test", "acme.test/x",
                                 "a_b.test", "acme-.test", "acme.test:80", "ü.test", "",
                                 "a" * 64 + ".test", ("a" * 63 + ".") * 4 + "test"])
def test_invalid_domains(raw):
    async def t(api):
        assert code(await api.create(raw)) == "validation_failed"
    run(t)


def test_www_is_removed_once():
    async def t(api):
        r = await api.create("www.www.acme.test")
        assert r.json()["domain"] == "www.acme.test"
        assert (await api.get("www.www.acme.test")).status_code == 200
        assert (await api.get("acme.test")).status_code == 404
    run(t)


def test_errors_and_auth_rules():
    async def t(api):
        h = {"content-type": "application/json"}
        r = await api.http.post("/auth/signup", json={"email": None, "password": "correct horse",
                                                      "display_name": "D"})
        assert code(r) == "malformed_request"
        for body in ("[]", "5", "null", "\"x\"", "[" * 100000):
            r = await api.http.post("/auth/login", content=body, headers=h)
            assert code(r) == "malformed_request"
        r = await api.http.post("/auth/signup", headers=h, content=(
            '{"email": "Ada@example.com", "password": "1234567\\ud800", '
            '"display_name": "\\ud800"}'))
        assert r.status_code == 201  # emails compare exactly; a lone surrogate never 5xx
        r = await api.http.post("/auth/login", headers=h, content=(
            '{"email": "Ada@example.com", "password": "1234567\\ud800"}'))
        assert r.status_code == 200
        assert (await api.http.get("/_test/export")).status_code == 200
        r = await api.http.post("/auth/signup", json={"email": "s@x.test", "password": "12345678",
                                                      "display_name": "   "})
        assert r.status_code == 201
        for bad in ("2026-04-01T00:00+00:00", "2026-04-01T00:00:00+0000",
                    "2026-04-01T00:00:00+00", " 2026-04-01T00:00:00Z ",
                    "2026-04-01T00:00:00,5Z", "2026-W14-3T00:00:00Z", "2026-13-01T00:00:00Z",
                    "2026-04-01", "tomorrow"):
            r = await api.http.post("/_test/clock", json={"now": bad})
            assert code(r) == "validation_failed", bad
        r = await api.http.post("/_test/clock", json={"now": "2026-04-01t00:00:00.25z"})
        assert r.status_code == 204
        r = await api.http.delete("/health")
        assert r.status_code == 404 and code(r) == "not_found"
        assert r.headers["content-type"] == "application/json; charset=utf-8"
        r = await api.http.get("/dossiers/acme.test/extra", headers=api.auth())
        assert r.status_code == 404
        r = await api.http.get("/dossiers/localhost")
        assert code(r) == "unauthenticated"
    run(t)


def test_audit_fixes():
    async def t(api):
        h = api.auth()
        # Encoded slashes stay inside the domain segment: 422, not an unknown route.
        for path in ("/dossiers/https%3A%2F%2Facme.test", "/dossiers/a.test%2Fx",
                     "/dossiers/a.test%0Ax"):
            assert code(await api.http.get(path, headers=h)) == "validation_failed"
            r = await api.http.post(path + "/refresh", headers=api.auth(key="r"))
            assert code(r) == "validation_failed"
        await api.create("a.test", key="nl")
        r = await api.http.post("/dossiers/a.test%0A/refresh", headers=api.auth(key="r-nl"))
        assert r.status_code == 202 and r.json()["domain"] == "a.test"
        for path in ("/health/", "/dossiers/", "/dossiers/acme.test/", "/dossiers//refresh"):
            r = await api.http.get(path, headers=h)
            assert r.status_code == 404 and code(r) == "not_found", path
        # A once-normalised domain survives export/import.
        await api.create("www.www.acme.test")
        await api.create("www.www.test", key="k2")
        await api.settle()
        exported = (await api.http.get("/_test/export")).json()
        assert (await api.http.post("/_test/import", json=exported)).status_code == 204
        assert (await api.get("www.www.test")).json()["domain"] == "www.test"
        # NaN is not JSON.
        r = await api.http.post("/dossiers", content='{"domain":"a.test","x":NaN}',
                                headers=api.auth(key="k3"))
        assert code(r) == "malformed_request"
        # Key length in code points of the UTF-8 header.
        hk = {**h, "Idempotency-Key": "é" * 200}
        hk = [(k.encode(), v.encode("utf-8")) for k, v in hk.items()]
        r = await api.http.post("/dossiers", json={"domain": "e.test"}, headers=hk)
        assert r.status_code == 202
        # Leading zeros do not make a value long.
        r = await api.http.get("/dossiers?limit=0000000000000000001", headers=h)
        assert r.status_code == 200 and len(r.json()["dossiers"]) == 1
        # Reset: every 400 before any 422.
        for body in ({"now": "bad", "users": "x"},
                     {"now": NOW, "users": [FIXTURE["users"][0], FIXTURE["users"][0],
                                            {"id": 5}]}):
            assert code(await api.http.post("/_test/reset", json=body)) == "malformed_request"
        assert (await api.get("www.www.acme.test")).status_code == 200
    run(t)


def test_build_deadline_backstop(monkeypatch):
    import dossier.builds as builds
    monkeypatch.setattr(builds, "BUILD_DEADLINE_SECONDS", 0.05)

    class Hanging(FakeEngine):
        async def research(self, job):
            job.record_spend(4)
            job.succeeded = True
            job.fields["legal_name"] = LEGAL
            await asyncio.Event().wait()

    async def body():
        api = Api(Hanging())
        await api.reset()
        await api.create(ACME)
        await api.settle()
        g = (await api.get(ACME)).json()
        assert g["state"] == "ready" and g["spent_units"] == 4
        assert g["fields"]["legal_name"]["value"] == "Acme Robotics, Inc."
    asyncio.run(body())
