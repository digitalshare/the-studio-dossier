"""F1 (stage 4): one booking, exactly one settle. A copy whose original is a page this build
already read and was served nothing gives its booked unit back once; it never fetches that
page again "as reserved", so neither the build budget nor the batch pool gains a unit."""
from __future__ import annotations

import asyncio

import pytest

from dossier.research.pool import BudgetPool

from test_api import ACME
from test_lineage import _round, copy_of, page, plain

GONE = [f"https://gone{i}.test/story" for i in range(6)]


def ghost_pages():
    """Six pages that serve nothing (cited, read first), six copies naming one of them each
    as Canonical, and many plain pages so the budget binds."""
    copies = [copy_of(f"https://copy{i}.test/a", GONE[i]) for i in range(6)]
    plains = [plain(f"https://p{i}.test/a") for i in range(80)]
    return copies, plains


@pytest.mark.parametrize("kernel", [True, False], ids=["kernel", "render"])
def test_an_original_already_read_empty_is_not_fetched_again_or_settled_twice(kernel,
                                                                           monkeypatch):
    """One round: the empty page and its copy are read together; the copy books a unit,
    finds its original read already with no page, and gives the unit back once."""
    from test_kernel import KernelRouter
    from test_research import FakeRouter

    copy = copy_of("https://copy.test/a", GONE[0])
    gone = page(GONE[0], "Kind: news", "Acme Robotics was founded in 2014.")  # found, not served
    hits = [gone, copy] + [plain(f"https://p{i}.test/a") for i in range(8)]
    served = [p for p in hits if p is not gone]
    router = (KernelRouter(served, missing={GONE[0]}) if kernel else FakeRouter(served))
    units = 6 if kernel else 12
    pool = BudgetPool(units, 1)
    origins, budget, router = asyncio.run(_round(hits, 80, monkeypatch, kernel=kernel,
                                                 sessions=4, router=router, pool=pool))
    assert budget.reserved == 0
    assert pool._used[ACME] == budget.spent <= units  # noqa: SLF001
    assert [u for k, u in router.calls if k == "extract" and u == GONE[0]] == []


def ghost_router(domain, kernel):
    from test_kernel import KernelRouter
    from test_research import FakeRouter

    copies, plains = ghost_pages()
    name = domain.split(".")[0].replace("-", " ").title()
    claims = [{"field": "ceo", "value": "Dana Ruiz", "url": url,
               "excerpt": f"Dana Ruiz is the CEO of {name}."} for url in GONE]
    pages = copies + plains
    if kernel:
        return KernelRouter(pages, claims=claims, missing=set(GONE))
    return FakeRouter(pages, claims=claims)


@pytest.mark.parametrize("budget_units", [50, 60])
def test_a_batch_never_spends_over_its_budget_when_originals_were_read_empty(budget_units,
                                                                            monkeypatch):
    """The editor's case (probe_s4_doublerelease), kernel route, a batch of 50 or 60 units:
    six pages that serve nothing are read first, six copies name one each, and many plain
    pages make the budget bind. Spent stays within budget_units, nothing stays reserved,
    the pool's count equals what was spent, and no empty original is fetched again."""
    from test_kernel import KernelRouter

    copies, plains = ghost_pages()
    gone = [page(url, "Kind: news", "Acme Robotics was founded in 2014.") for url in GONE]
    hits = gone + copies + plains
    router = KernelRouter(copies + plains, missing=set(GONE))
    pool = BudgetPool(budget_units, 1)
    _, budget, router = asyncio.run(_round(hits, 80, monkeypatch, kernel=True, sessions=4,
                                           router=router, pool=pool))
    assert budget.reserved == 0
    assert pool._used[ACME] == budget.spent <= budget_units  # noqa: SLF001
    assert not [u for k, u in router.calls if k == "extract" and u in GONE]


@pytest.mark.parametrize("kernel", [True, False], ids=["kernel", "render"])
def test_a_single_build_never_passes_80_when_originals_were_read_empty(kernel, monkeypatch):
    """The same trigger on one build at the 80-unit cap, on both routes."""
    from test_research import run_engine_job

    if kernel:
        monkeypatch.setenv("KERNEL_API_KEY", "local")
        monkeypatch.setenv("KERNEL_BASE_URL", "http://kernel.test")
    router = ghost_router(ACME, kernel)
    _, spent = run_engine_job(router)
    assert spent <= 80
    assert not [u for k, u in router.calls if k == "extract" and u in GONE]  # read once


def test_a_settle_beyond_the_reservation_is_refused_and_logged(caplog):
    """Budget never lets reserved go below 0, in either ledger: giving back more than is
    reserved is refused and logged; a charge beyond it is still counted, as it was billed."""
    from dossier.research import BuildJob
    from dossier.research.gateway import Budget

    pool = BudgetPool(10, 1)
    pool.join(ACME)
    spent = []
    budget = Budget(BuildJob(domain=ACME, previous={}, record_spend=spent.append, pool=pool), 10)
    assert budget.reserve(1)
    budget.settle(1, charged=False)
    with caplog.at_level("ERROR"):
        budget.settle(1, charged=False)  # a second give-back of the same unit
    assert budget.reserved == 0 and pool._used[ACME] == 0  # noqa: SLF001
    assert "refused beyond the reservation" in caplog.text
    budget.settle(2, charged=True)  # billed with nothing reserved: counted in full
    assert budget.reserved == 0 and budget.spent == 2 == sum(spent)
    assert pool._used[ACME] == 2  # noqa: SLF001


def test_a_batch_over_ghost_originals_through_the_service_stays_in_budget_and_reimports(
        monkeypatch):
    """Test (a) through the service, kernel route, the editor's corpus shape: a batch of one
    company at budget 50 whose research cites six pages that serve nothing, six copies name
    them, and plain pages make the budget bind. The batch spends at most 50, and the
    service's own export imports again (S4-089, S4-095; c2a07ff spent past 50, and its
    export was then refused with 'batch spent_units')."""
    from types import SimpleNamespace

    from dossier.research.engine import Settings, WebEngine

    from test_api import Api
    from test_kernel import KernelRouter

    monkeypatch.setenv("KERNEL_API_KEY", "local")
    monkeypatch.setenv("KERNEL_BASE_URL", "http://kernel.test")

    class EveryHit(KernelRouter):  # a search lists every page; copies' snippets show nothing
        async def search(self, query, **kwargs):
            self.calls.append(("search", query))
            return SimpleNamespace(results=[
                SimpleNamespace(url=p["url"], title="", description=None,
                                content="" if "copy" in p["url"] else p["text"].split("\n\n")[1])
                for p in self.pages if p["searchable"]])

    domain = "ghost-orig.test"
    facts = ["Ghost Orig was founded in 2014.", "Ghost Orig is based in Porto.",
             "Ghost Orig has 120 employees.", "Ghost Orig has raised $5M in total funding."]
    copies = [copy_of(f"https://copy{i}.test/a", GONE[i], "Nadia Brook is the CEO of Ghost Orig.")
              for i in range(6)]
    # few enough plain pages that the copies are read in the last round, as the budget binds
    plains = [plain(f"https://p{i}.test/a", facts[i % 4]) for i in range(4)]
    claims = [{"field": "ceo", "value": "Nadia Brook", "url": url,
               "excerpt": "Nadia Brook is the CEO of Ghost Orig."} for url in GONE]

    router = EveryHit(copies + plains, claims=claims, missing=set(GONE))

    async def body():
        engine = WebEngine(Settings())
        engine._router = router  # noqa: SLF001
        api = Api(engine)
        await api.reset()
        r = await api.http.post("/batches", json={"domains": [domain], "budget_units": 50},
                                headers=api.auth(key="b"))
        assert r.status_code == 202, r.text
        for _ in range(1000):
            if not api.app.state.store.state.tasks:
                break
            await asyncio.sleep(0.01)
        batch = (await api.http.get(f"/batches/{r.json()['batch_id']}",
                                    headers=api.auth())).json()
        exported = (await api.http.get("/_test/export")).json()
        imported = await api.http.post("/_test/import", json=exported)
        return batch, imported.status_code, imported.text
    batch, status, text = asyncio.run(body())
    # the trigger happened: copies were read whose originals this build had read and been
    # served no page (each answered 404)
    gone_loaded = {u for k, u in router.calls if k == "load" and u in GONE}
    copies_read = [u for k, u in router.calls if k == "kernel" and "copy" in u]
    assert gone_loaded and copies_read
    assert not [u for k, u in router.calls if k == "extract" and u in GONE]  # not re-fetched
    # billed units, from the vendor's side: lite searches 1, research 25, a served kernel
    # load 1, a render 3, a plain extract 1 (404 loads cost nothing)
    price = {"search": 1, "research": 25, "kernel": 1, "render": 3, "extract": 1}
    billed = sum(price.get(kind, 0) for kind, _ in router.calls)
    assert billed == batch["spent_units"] <= 50
    assert batch["state"] == "done"
    assert status == 204, text
