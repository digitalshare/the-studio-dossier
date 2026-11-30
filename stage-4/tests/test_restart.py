"""Stage 3, Restarts: state survives an abrupt stop. A second app on the same data
directory stands in for the restarted container (the first is simply abandoned, as a
SIGKILL would leave it)."""
from __future__ import annotations

import asyncio
import json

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
       "https://user:" "pw@Sub_Domain.example.test/e",  # split: the repo secret scan reads user:pw@ as a credential
       # whitespace at either end of a host that is not a domain (WI-4.3 B1)
       "https://my_blog.test /p", "https:// lead_space.test/p", "https://nbsp_end.test\xa0/p",
       "https://\u3000ideo_space.test/p", "https://fs_end.test\x1c/p",
       # a 3,000-character host: its origin is kept whole, never cut (C-10)
       "https://" + "a" * 2990 + "_x.test/p"]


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
        assert {"my_blog.test", "lead_space.test", "nbsp_end.test", "ideo_space.test",
                "fs_end.test"} <= set(origins)  # stripped, so the loader takes them
        assert "a" * 2990 + "_x.test" in origins
    asyncio.run(body())


def test_every_origin_the_engine_can_make_passes_the_one_check():
    """R1: ``canonical_origin`` (what the engine records) never yields a value that
    ``is_origin`` (what an import and the journal accept) refuses."""
    import random

    from dossier.research.lineage import canonical_origin, is_origin

    rng = random.Random(7)
    alphabet = " \t\xa0\u3000\x1c\x1f_-.aZ09\u0130\u1e9e\u2126\u212a\u00df\u03a3"
    for _ in range(20000):
        host = "".join(rng.choice(alphabet) for _ in range(rng.randint(0, 14)))
        origin = canonical_origin(host)
        assert origin is None or is_origin(origin), (host, origin)
    assert canonical_origin(" \xa0") is None
    assert canonical_origin("x_" * 2000) == "x_" * 2000  # no length cap (C-10)


async def _with_batch(svc):
    await svc.http.post("/_test/reset", json=FIXTURE)
    token = (await svc.http.post("/auth/login", json={
        "email": "ada@example.com", "password": "correct horse"})).json()["token"]
    h = {"Authorization": f"Bearer {token}", "Idempotency-Key": "b"}
    r = await svc.http.post("/batches", json={"domains": [ACME], "budget_units": 50}, headers=h)
    assert r.status_code == 202
    await svc.settle()
    return h


def test_an_import_whose_next_batch_id_is_taken_is_refused(data_dir):
    """S4-096: a state holding b_1 with next_batch_seq 1 would let the next batch take
    b_1 and replace the imported one; it is refused, the state left as it was."""
    async def body():
        a = Service()
        h = await _with_batch(a)
        exported = (await a.http.get("/_test/export")).json()
        assert exported["state"]["next_batch_seq"] == 2
        for seq in (1, 0):
            bad = {**exported, "state": {**exported["state"], "next_batch_seq": seq}}
            assert (await a.http.post("/_test/import", json=bad)).status_code == 422
        renamed = {**exported["state"], "batches": [
            {**exported["state"]["batches"][0], "id": "b_7"}]}
        assert (await a.http.post("/_test/import",
                                  json={**exported, "state": renamed})).status_code == 422
        other = {**exported["state"], "batches": [
            {**exported["state"]["batches"][0], "id": "b_01"}]}  # not an id it issues
        assert (await a.http.post("/_test/import",
                                  json={**exported, "state": other})).status_code == 204
        assert (await a.http.post("/_test/import", json=exported)).status_code == 204
        h2 = {**h, "Idempotency-Key": "b2"}
        r = await a.http.post("/batches", json={"domains": ["bolt.test"], "budget_units": 9},
                              headers=h2)
        assert r.json()["batch_id"] == "b_2"
        assert (await a.http.get("/batches/b_1", headers=h)).json()["dossiers"][0]["domain"] == ACME
    asyncio.run(body())


class Unforeseen(Exception):
    pass


def _unforeseen_spend(sync):
    """Spend and outstanding changes of a build whose every provider call fails with an
    unforeseen error: raised while the request is built (``sync``), or after it was sent."""
    from dossier.research import BuildJob
    from dossier.research.engine import Settings, WebEngine

    from test_research import FULL, FakeRouter

    def failing(name):
        if sync:
            def method(self, *args, **kwargs):  # raises before any request exists
                raise Unforeseen(f"{name}: a request that could not be built")
        else:
            async def method(self, *args, **kwargs):  # raises once the request went
                raise Unforeseen(f"{name}: a reply nobody expected")
        return method

    Breaks = type("Breaks", (FakeRouter,), {n: failing(n) for n in
                                            ("search", "submit_research", "extract")})
    events, spent = [], []

    async def body():
        engine = WebEngine(Settings())
        engine._router = Breaks(FULL)  # noqa: SLF001
        job = BuildJob(domain=ACME, previous={}, record_spend=spent.append,
                       record_outstanding=lambda d, save: events.append(d))
        await asyncio.gather(engine.research(job), return_exceptions=True)
    asyncio.run(body())
    return events, spent


def test_an_error_before_sending_costs_nothing_and_leaves_nothing_outstanding():
    """S2a / F4: an error raised while a request is built (nothing has gone) is withdrawn:
    0 charged, nothing outstanding."""
    events, spent = _unforeseen_spend(sync=True)
    assert any(d > 0 for d in events) and sum(events) == 0 and sum(spent) == 0


def test_an_unforeseen_error_after_sending_is_charged_and_settled():
    """F4: once a request may have gone, any exit charges it (it may be billed), and its
    outstanding units are settled in the same step."""
    events, spent = _unforeseen_spend(sync=False)
    assert any(d > 0 for d in events) and sum(events) == 0 and sum(spent) > 0


def test_a_cancelled_sent_call_is_charged_and_settled():
    """Spec §9: once sent, a call costs, even when the build is cancelled meanwhile; its
    outstanding units are settled in the same step."""
    from dossier.research import BuildJob
    from dossier.research.engine import Settings, WebEngine

    from test_research import FULL, FakeRouter

    class Hangs(FakeRouter):
        async def search(self, query, **kwargs):
            await asyncio.Event().wait()

    async def body():
        engine = WebEngine(Settings())
        engine._router = Hangs(FULL)  # noqa: SLF001
        events, spent = [], []
        job = BuildJob(domain=ACME, previous={}, record_spend=spent.append,
                       record_outstanding=lambda d, save: events.append(d))
        task = asyncio.ensure_future(engine.research(job))
        while not events:
            await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        return events, spent
    events, spent = asyncio.run(body())
    assert sum(events) == 0 and sum(spent) >= 1


def test_a_restart_counts_every_billed_unit_and_loads_again(data_dir):
    """WI-4.3 S2, spec Restarts: should a journal hold more in flight than a batch has left,
    every unit is still counted (logged loudly), and the journal loads it again: a restart
    never fails on it. An import of such a state is refused."""
    from dossier.journal import _close_interrupted
    from dossier.snapshot import batch_doc, batch_from_doc
    from dossier.store import Batch, State

    state = State()
    dossier = state.add_dossier(ACME)
    batch = Batch(id="b_1", owner="u", budget_units=10, domains=[ACME], started=[ACME],
                  spent_completed=8)
    state.batches["b_1"] = batch
    _close_interrupted(state, dossier, {"started_at": NOW, "spent": 2, "outstanding": 3,
                                        "batch_id": "b_1"})
    assert dossier.spent_completed == 5 and batch.spent_completed == 13
    assert batch_from_doc(batch_doc(batch), journal=True).spent_completed == 13
    with pytest.raises(Exception):
        batch_from_doc(batch_doc(batch))


def test_evidence_records_nothing_for_a_url_with_no_host():
    """C-10: whatever path feeds it, Evidence records no page, candidate or version for a URL
    with no host, so nothing the loader refuses can be written."""
    from dossier.research.evidence import Evidence
    from dossier.research.pages import PageMeta
    from dossier.research.support import Company

    ev = Evidence(Company(ACME))
    ev.add_supported("https:///p", "nimble", [("Dana Ruiz is the CEO of Acme Robotics.",
                                               {"ceo": "Dana Ruiz"})], PageMeta())
    assert ev.pages == {} and not ev.has_candidates("https:///p")


def test_an_import_with_a_hostless_url_is_refused(data_dir):
    """C-10: a candidate (or citation) whose URL has no host is not a usable page; an
    imported state holding one is refused with 422, not given an origin."""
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
        assert (await a.http.post("/_test/import", json=exported)).status_code == 204
        text = json.dumps(exported).replace("https://acme-robotics.test/about", "https:///p")
        assert (await a.http.post("/_test/import", json=json.loads(text))).status_code == 422
    asyncio.run(body())


def test_a_surrogate_in_a_key_string_is_422_and_one_in_a_name_imports(data_dir):
    """C-14 (S4-096, S4-089): a lone surrogate in a string the journal stores as a key
    column (a token here) makes the state invalid: 422, nothing changed. One inside a display
    name is kept in a JSON document and is fine: the service's own export with it imports,
    and exports and imports again, with 204."""
    async def body():
        a = Service()
        await a.http.post("/_test/reset", json=FIXTURE)
        token = (await a.http.post("/auth/login", json={
            "email": "ada@example.com", "password": "correct horse"})).json()["token"]
        h = {"Authorization": f"Bearer {token}"}
        exported = (await a.http.get("/_test/export")).json()

        bad = json.loads(json.dumps(exported))
        bad["state"]["tokens"][0]["token"] = "\ud800"
        r = await a.http.post("/_test/import", content=json.dumps(bad),
                              headers={"Content-Type": "application/json"})
        assert r.status_code == 422, r.text
        assert (await a.http.get("/dossiers", headers=h)).status_code == 200  # unchanged

        named = json.loads(json.dumps(exported))
        named["state"]["users"][0]["display_name"] = "Ada \ud800"
        r = await a.http.post("/_test/import", content=json.dumps(named),
                              headers={"Content-Type": "application/json"})
        assert r.status_code == 204, r.text
        again = (await a.http.get("/_test/export")).text
        r = await a.http.post("/_test/import", content=again,
                              headers={"Content-Type": "application/json"})
        assert r.status_code == 204, r.text
        b = Service()  # the journal holds it and loads it
        assert (await b.http.get("/_test/export")).status_code == 200
    asyncio.run(body())
