"""Stage 3, Restarts: state survives an abrupt stop. A second app on the same data
directory stands in for the restarted container (the first is simply abandoned, as a
SIGKILL would leave it)."""
from __future__ import annotations

import asyncio

import httpx
import pytest

from dossier.app import create_app
from dossier.research import Candidate, ResearchResult

from test_api import ACME, FIXTURE, NOW, FakeEngine

T1 = "2026-03-02T09:00:00+00:00"


@pytest.fixture
def data_dir(tmp_path, monkeypatch):
    monkeypatch.setenv("DOSSIER_DATA_DIR", str(tmp_path / "data"))
    return tmp_path


class Service:
    def __init__(self, engine=None):
        self.engine = engine or FakeEngine()
        self.app = create_app(self.engine)
        self.http = httpx.AsyncClient(transport=httpx.ASGITransport(app=self.app),
                                      base_url="http://test")

    async def settle(self):
        for _ in range(200):
            if not self.app.state.store.state.tasks:
                return
            await asyncio.sleep(0.01)


def ceo(name, url="https://acme-robotics.test/about", true_from="2021-04-01"):
    found = (Candidate(name, url, f"{name} is the CEO of Acme Robotics.", "nimble", "own", None,
                       true_from, origin="acme-robotics.test"),)
    return ResearchResult(True, {"ceo": found}, {url: (true_from, "nimble")})


async def snapshot(svc, token):
    h = {"Authorization": f"Bearer {token}"}
    paths = [f"/dossiers/{ACME}", f"/dossiers/{ACME}/history", "/changes", "/dossiers",
             f"/dossiers/{ACME}/values?true_at=2025-01-01",
             f"/dossiers/{ACME}?as_of=2026-03-01T12:00:00Z"]
    return [(p, (await svc.http.get(p, headers=h)).json()) for p in paths]


def test_everything_answered_survives_a_restart(data_dir):
    async def body():
        a = Service()
        assert (await a.http.post("/_test/reset", json=FIXTURE)).status_code == 204
        signup = await a.http.post("/auth/signup", json={
            "email": "new@example.com", "password": "correct horse", "display_name": "New"})
        token = signup.json()["token"]
        login = (await a.http.post("/auth/login", json={
            "email": "ada@example.com", "password": "correct horse"})).json()["token"]
        h = {"Authorization": f"Bearer {token}"}
        a.engine.results[ACME] = ceo("Dana Ruiz")
        await a.http.post("/dossiers", json={"domain": ACME}, headers={**h, "Idempotency-Key": "k"})
        await a.settle()
        await a.http.post("/_test/clock", json={"now": T1})
        a.engine.results[ACME] = ceo("Lee Park", true_from="2026-03-20")
        await a.http.post(f"/dossiers/{ACME}/refresh", headers={**h, "Idempotency-Key": "r"})
        await a.settle()
        before = await snapshot(a, token)

        b = Service()  # restarted
        assert await snapshot(b, token) == before
        assert (await b.http.get("/dossiers", headers={"Authorization": f"Bearer {login}"})
                ).status_code == 200
        assert (await b.http.post("/auth/login", json={
            "email": "new@example.com", "password": "correct horse"})).status_code == 200
        replay = await b.http.post("/dossiers", json={"domain": ACME},
                                   headers={**h, "Idempotency-Key": "k"})
        assert replay.status_code == 200 and replay.json()["domain"] == ACME
        assert (await b.http.post("/dossiers", json={"domain": "other.test"},
                                  headers={**h, "Idempotency-Key": "k"})).status_code == 409
        assert b.app.state.store.clock.now().isoformat() == T1  # the clock as before
        # a later feed entry gets a larger seq than every earlier one
        b.engine.results[ACME] = ceo("Ann Lee", true_from="2026-04-01")
        await b.http.post(f"/dossiers/{ACME}/refresh", headers={**h, "Idempotency-Key": "r2"})
        await b.settle()
        seqs = [c["seq"] for c in (await b.http.get("/changes", headers=h)).json()["changes"]]
        assert seqs == sorted(seqs) and len(set(seqs)) == len(seqs) == 2
        assert b.engine.calls == [ACME]  # startup made no provider call
    asyncio.run(body())


def test_a_build_cut_off_by_the_stop_ends_failed_with_its_fields_kept(data_dir):
    async def body():
        a = Service()
        await a.http.post("/_test/reset", json=FIXTURE)
        token = (await a.http.post("/auth/login", json={
            "email": "ada@example.com", "password": "correct horse"})).json()["token"]
        h = {"Authorization": f"Bearer {token}"}
        a.engine.results[ACME] = ceo("Dana Ruiz")
        await a.http.post("/dossiers", json={"domain": ACME}, headers={**h, "Idempotency-Key": "k"})
        await a.settle()
        a.engine.gate.clear()  # the next build never finishes
        r = await a.http.post(f"/dossiers/{ACME}/refresh", headers={**h, "Idempotency-Key": "r"})
        assert r.status_code == 202
        await asyncio.sleep(0.05)  # the build charges 3 units; no read shows them

        b = Service()
        g = (await b.http.get(f"/dossiers/{ACME}", headers=h)).json()
        # ended failed at once (H-12), logged for its time and spend; fields as they were
        assert g["state"] == "failed" and g["fields"]["ceo"]["value"] == "Dana Ruiz"
        assert g["spent_units"] == 6  # every charge is on disk as made
        h_ = (await b.http.get(f"/dossiers/{ACME}/history", headers=h)).json()["fields"]["ceo"]
        assert [e["type"] for e in h_] == ["initial"]  # no partial history
        replay = await b.http.post(f"/dossiers/{ACME}/refresh", headers={**h, "Idempotency-Key": "r"})
        assert replay.status_code == 200 and b.engine.calls == []  # starts nothing
        fresh = await b.http.post(f"/dossiers/{ACME}/refresh", headers={**h, "Idempotency-Key": "r3"})
        await b.settle()
        assert fresh.status_code == 202 and b.engine.calls == [ACME]
    asyncio.run(body())


def test_reset_and_import_are_durable_and_import_leaves_the_clock(data_dir):
    async def body():
        a = Service()
        await a.http.post("/_test/reset", json=FIXTURE)
        token = (await a.http.post("/auth/login", json={
            "email": "ada@example.com", "password": "correct horse"})).json()["token"]
        h = {"Authorization": f"Bearer {token}"}
        a.engine.results[ACME] = ceo("Dana Ruiz")
        await a.http.post("/dossiers", json={"domain": ACME}, headers={**h, "Idempotency-Key": "k"})
        await a.settle()
        exported = (await a.http.get("/_test/export")).json()
        await a.http.post("/_test/clock", json={"now": T1})
        assert (await a.http.post("/_test/import", json=exported)).status_code == 204
        b = Service()
        assert b.app.state.store.clock.now().isoformat() == T1  # import never set it
        assert (await b.http.get(f"/dossiers/{ACME}", headers=h)).status_code == 200
        await b.http.post("/_test/reset", json={"now": NOW, "users": []})
        c = Service()
        assert (await c.http.get("/dossiers", headers=h)).status_code == 401  # no old token
        assert c.app.state.store.state.dossiers == {}
    asyncio.run(body())


class InFlight(FakeEngine):
    """A build whose call is sent (its units outstanding on disk) and never answered."""

    async def research(self, job):
        self.calls.append(job.domain)
        job.record_spend(2)               # one answered call
        job.record_outstanding(3, True)   # one sent, still in flight at the stop
        await asyncio.Event().wait()


def test_units_in_flight_at_the_stop_are_counted_and_batches_survive(data_dir):
    async def body():
        a = Service(InFlight())
        await a.http.post("/_test/reset", json=FIXTURE)
        token = (await a.http.post("/auth/login", json={
            "email": "ada@example.com", "password": "correct horse"})).json()["token"]
        h = {"Authorization": f"Bearer {token}", "Idempotency-Key": "b"}
        r = await a.http.post("/batches", json={"domains": [ACME], "budget_units": 50}, headers=h)
        assert r.status_code == 202
        await asyncio.sleep(0.05)
        bid = r.json()["batch_id"]
        assert (await a.http.get(f"/batches/{bid}", headers=h)).json()["spent_units"] == 2

        b = Service()  # restarted: the build ended failed, with its outstanding units (H-13)
        g = (await b.http.get(f"/dossiers/{ACME}", headers=h)).json()
        assert g["state"] == "failed" and g["spent_units"] == 5
        batch = (await b.http.get(f"/batches/{bid}", headers=h)).json()
        assert batch["state"] == "done" and batch["spent_units"] == 5
        assert batch["dossiers"] == [{"domain": ACME, "state": "failed"}]
        replay = await b.http.post("/batches", json={"domains": [ACME], "budget_units": 50},
                                   headers=h)
        assert replay.status_code == 200 and replay.json()["batch_id"] == bid
        assert b.engine.calls == []  # nothing called after the restart
    asyncio.run(body())


def test_the_gateway_saves_units_before_a_call_and_settles_them_with_its_answer():
    from test_research import FULL, FakeRouter, run_engine_job

    events = []
    result, spent = run_engine_job(FakeRouter(FULL), record_outstanding=lambda d, save: events.append((d, save)))
    sends = [d for d, save in events if d > 0]
    assert sends and all(save for d, save in events if d > 0)  # on disk before each call
    assert sum(d for d, _ in events) == 0                    # every call settled


ODD = ["https://my_blog.example.test/post", "https://My_Site.TEST:8443/a", "https://1.2.3.4/x",
       "https://xn--bcher-kva.test/b", "https://münchen.test/c", "https://[::1]/d",
       "https://user:pw@Sub_Domain.example.test/e"]


def test_origins_from_odd_hosts_survive_export_import_and_restart(data_dir):
    """R1: every origin the engine can produce passes the import and journal check."""
    from dossier.research.lineage import is_origin, url_host

    async def body():
        a = Service()
        await a.http.post("/_test/reset", json=FIXTURE)
        token = (await a.http.post("/auth/login", json={
            "email": "ada@example.com", "password": "correct horse"})).json()["token"]
        h = {"Authorization": f"Bearer {token}"}
        found = tuple(Candidate("Dana Ruiz", url, "Dana Ruiz is the CEO of Acme Robotics.",
                                "nimble", "news", None, None, None, url_host(url))
                      for url in ODD)
        assert all(is_origin(c.origin) for c in found)
        a.engine.results[ACME] = ResearchResult(True, {"ceo": found},
                                                {c.url: (None, "nimble") for c in found})
        await a.http.post("/dossiers", json={"domain": ACME}, headers={**h, "Idempotency-Key": "k"})
        await a.settle()
        before = (await a.http.get(f"/dossiers/{ACME}", headers=h)).json()
        exported = (await a.http.get("/_test/export")).json()
        assert (await a.http.post("/_test/import", json=exported)).status_code == 204
        assert (await a.http.get(f"/dossiers/{ACME}", headers=h)).json() == before
        b = Service()  # restarted: the journal loads through the same check
        assert (await b.http.get(f"/dossiers/{ACME}", headers=h)).json() == before
        origins = sorted(c["origin"] for c in before["fields"]["ceo"]["candidates"])
        assert "my_blog.example.test" in origins and "my_site.test" in origins
    asyncio.run(body())
