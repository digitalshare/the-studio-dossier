"""The kernel reader: pooled sessions at 1 unit a page, and the fallbacks to a Nimble render."""
from __future__ import annotations

import asyncio
from types import SimpleNamespace

import pytest

from dossier.research.kernel import MAX_SESSIONS
from test_research import FULL, FakeRouter, _page, calls, run_engine


class KernelRouter(FakeRouter):
    """FakeRouter with kernel sessions. ``open_fails``: opens refused; ``die_on``: URLs whose
    load kills the session; ``flat``: URLs whose kernel text loses its line breaks."""

    def __init__(self, pages, claims=(), open_fails=False, die_on=(), flat=(), merged=(),
                 missing=(), slow=0.0, **kwargs):
        super().__init__(pages, claims, **kwargs)
        self.open_fails, self.die_on, self.flat = open_fails, set(die_on), set(flat)
        self.merged, self.missing, self.slow = set(merged), set(missing), slow
        self.opened = self.released = 0
        self.live = 0
        self.most_live = 0

    async def open_browser(self, provider):
        assert provider == "kernel"
        self.calls.append(("open", provider))
        if self.open_fails:
            raise RuntimeError("the browser did not start")
        self.opened += 1
        router = self

        class Handle:
            dead = False

            async def goto(self, url, timeout=None):
                if self.dead or url in router.die_on:
                    self.dead = True
                    raise RuntimeError("Target page, context or browser has been closed")
                router.calls.append(("load", url))
                if router.slow:
                    await asyncio.sleep(router.slow)
                if url in router.missing:
                    return SimpleNamespace(status_code=404)
                router.live += 1
                router.most_live = max(router.most_live, router.live)
                self.url = url
                return SimpleNamespace(status_code=200)

            async def read(self, format="text", timeout=None):
                router.live -= 1
                router.calls.append(("kernel", self.url))
                for page in router.pages:
                    if page["url"] == self.url:
                        text = page["text"]
                        if self.url in router.merged:  # header lines run together
                            header, _, prose = text.partition("\n\n")
                            text = " ".join(header.splitlines()) + "\n\n" + prose
                        return SimpleNamespace(content=" ".join(text.split()) * 20
                                               if self.url in router.flat else text)
                return SimpleNamespace(content="")

            async def release(self):
                router.released += 1
        return Handle()


@pytest.fixture
def kernel_env(monkeypatch):
    monkeypatch.setenv("KERNEL_BASE_URL", "http://kernel.test")


def test_pages_are_read_through_kernel_at_one_unit(kernel_env):
    router = KernelRouter(FULL)
    result, spent = run_engine(router)
    assert {u for _, u in calls(router, "kernel")} == {p["url"] for p in FULL}
    assert calls(router, "render") == []
    assert {c.provider for found in result.fields.values() for c in found} == {"kernel"}
    assert spent == len(calls(router, "search")) + 25 + len(FULL)
    assert router.opened <= MAX_SESSIONS


def test_a_refused_open_falls_back_to_render(kernel_env):
    router = KernelRouter(FULL, open_fails=True)
    result, spent = run_engine(router)
    assert {u for _, u in calls(router, "render")} == {p["url"] for p in FULL}
    assert len(calls(router, "open")) == 1  # the pool rests after a refused open
    assert {c.provider for found in result.fields.values() for c in found} == {"nimble"}
    assert spent == len(calls(router, "search")) + 25 + 3 * len(FULL)


def test_a_dead_session_is_replaced_and_flat_text_is_rendered(kernel_env):
    dying, flat = FULL[0]["url"], FULL[1]["url"]
    router = KernelRouter(FULL, die_on={dying}, flat={flat})
    result, _ = run_engine(router)
    assert ("render", dying) in router.calls  # failed in two sessions: rendered
    assert ("render", flat) in router.calls  # text with its line breaks lost: rendered
    assert router.released >= 2  # dead sessions are released, not reused
    assert set(result.fields)  # the rendered text still made candidates


def test_kernel_is_not_used_unless_configured(monkeypatch):
    monkeypatch.delenv("KERNEL_BASE_URL", raising=False)
    monkeypatch.delenv("KERNEL_API_KEY", raising=False)
    router = KernelRouter(FULL)
    run_engine(router)
    assert calls(router, "open") == [] and len(calls(router, "render")) == len(FULL)


def test_at_most_four_sessions_however_many_pages(kernel_env):
    pages = [_page(f"https://acme-robotics.test/p{i}", "Acme Robotics was founded in 2014.")
             for i in range(10)]
    router = KernelRouter(pages)
    run_engine(router)
    assert router.opened <= MAX_SESSIONS and router.most_live <= MAX_SESSIONS


def test_a_burst_beyond_the_queue_limit_overflows_to_render():
    import asyncio
    import math

    from dossier.research.kernel import MAX_WAITING, KernelPool

    async def body():
        pool = KernelPool(router=None)
        pool._open = MAX_SESSIONS  # every session busy  # noqa: SLF001
        assert pool.expected_wait() < math.inf
        loop = asyncio.get_running_loop()
        pool._waiters.extend(loop.create_future() for _ in range(MAX_WAITING))  # noqa: SLF001
        assert pool.expected_wait() == math.inf
    asyncio.run(body())


def test_merged_header_lines_are_rendered_instead(kernel_env):
    merged = FULL[0]["url"]
    router = KernelRouter(FULL, merged={merged})
    result, _ = run_engine(router)
    assert ("render", merged) in router.calls  # its kind and dates would be misread
    assert {c.kind for found in result.fields.values() for c in found if c.url == merged} == {"own"}


def test_looks_like_page_text():
    from dossier.research.pages import looks_like_page_text
    assert looks_like_page_text("Kind: own\nEffective: 2024-02-15\n\nAcme was founded in 2014.")
    assert looks_like_page_text("A page without a header.\nSecond line.")
    assert not looks_like_page_text("")
    assert not looks_like_page_text("Kind: own Effective: 2024-02-15\n\nAcme was founded.")
    assert not looks_like_page_text("Welcome Kind: own\nEffective: 2024-02-15\n\nAcme.")
    assert not looks_like_page_text("word " * 100)
    # a header with no blank line ending it: the reader lost the header/prose break
    assert not looks_like_page_text("Kind: own\nEffective: 2024-02-15\nAcme was founded in 2014.")


def test_a_missing_page_gives_no_version_and_costs_nothing(kernel_env):
    gone = _page("https://acme-robotics.test/gone", "Acme Robotics was founded in 1999.")
    router = KernelRouter(FULL + [gone], missing={gone["url"]})
    result, spent = run_engine(router)
    assert gone["url"] not in result.pages and ("render", gone["url"]) not in router.calls
    assert spent == len(calls(router, "search")) + 25 + len(FULL)  # the 404 load is free


def test_cancelled_reads_give_their_sessions_back(kernel_env):
    """Ruling K1: a build cancelled mid-load (reset, import, deadline) loses no session."""
    from dossier.research import BuildJob
    from dossier.research.engine import Settings, WebEngine

    pages = [_page(f"https://acme-robotics.test/p{i}", "Acme Robotics was founded in 2014.")
             for i in range(8)]
    router = KernelRouter(pages, slow=0.5)

    async def body():
        engine = WebEngine(Settings())
        engine._router = router  # noqa: SLF001
        job = BuildJob(domain="acme-robotics.test", previous={}, record_spend=lambda u: None)
        task = asyncio.ensure_future(engine.research(job))
        while not calls(router, "load"):
            await asyncio.sleep(0.01)
        task.cancel()
        await asyncio.gather(task, return_exceptions=True)
        await asyncio.sleep(0.05)
        pool = engine._kernel  # noqa: SLF001
        assert pool._open == len(pool._idle) + 0 or pool._open <= len(pool._idle)  # noqa: SLF001
        router.slow = 0.0
        job2 = BuildJob(domain="acme-robotics.test", previous={}, record_spend=lambda u: None)
        loads_before = len(calls(router, "kernel"))
        await asyncio.wait_for(engine.research(job2), 20)
        return len(calls(router, "kernel")) - loads_before, pool
    read_after, pool = asyncio.run(body())
    assert read_after > 0 and pool._open <= 4  # noqa: SLF001  # the next build reads through kernel


def test_running_out_of_time_keeps_healthy_sessions(kernel_env, monkeypatch):
    """K3: a build at its cut-off gives its session back; it does not retire it."""
    import dossier.research.gateway as gateway

    router = KernelRouter(FULL)
    run_engine(router)
    opened = router.opened
    monkeypatch.setattr(gateway.Gateway, "out_of_time", lambda self: True)
    run_engine(router)  # a fresh engine: its own pool; nothing may be released on the way
    assert router.released == 0 and opened >= 1
