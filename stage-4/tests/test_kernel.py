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
        self.forbidden: set = set()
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
                if url in router.forbidden:
                    return SimpleNamespace(status_code=403)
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
    assert ("render", dying) in router.calls  # it killed a session that was not stale
    assert ("render", flat) in router.calls  # text with its line breaks lost: rendered
    assert router.released >= 1  # a dead session is released, not reused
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


def test_the_expected_wait_counts_the_reads_ahead():
    from dossier.research.kernel import KernelPool

    async def body():
        pool = KernelPool(router=None)
        assert pool.expected_wait(0.1) == 0.0  # a session can be opened
        pool._open = MAX_SESSIONS  # every session busy  # noqa: SLF001
        loop = asyncio.get_running_loop()
        pool._waiters.extend(loop.create_future() for _ in range(7))  # noqa: SLF001
        assert pool.expected_wait(0.1) == pytest.approx(0.2)  # two rounds of loads ahead
        assert pool.load_time(0.5) == 0.5
        pool._load_times.extend([0.05, 0.08, 0.3])  # noqa: SLF001
        assert pool.load_time(0.5) == 0.08
    asyncio.run(body())


def _many(n):
    return [_page(f"https://acme-robotics.test/p{i:02d}",
                  f"Acme Robotics was founded in {1990 + i}.") for i in range(n)]


def test_a_queue_that_kernel_serves_in_time_waits_for_it(kernel_env, monkeypatch):
    """S3-KQ: however long the queue, a read waits for kernel while the wait still lets the
    build load the page before its cut-off; none goes to a 3-unit render. (Ten loads one at
    a time take 2.5 s, past any fixed 2 s wait limit.)"""
    import dossier.research.kernel as kernel
    monkeypatch.setenv("NIMBLE_BASE_URL", "http://nimble.test")  # the fast regime (R-04)
    monkeypatch.setattr(kernel, "MAX_SESSIONS", 1)
    pages = _many(10)
    router = KernelRouter(pages, slow=0.25)
    _, spent = run_engine(router)
    assert calls(router, "render") == []
    assert len(calls(router, "kernel")) == len(pages)
    assert spent == len(calls(router, "search")) + 25 + len(pages)


def test_reads_kernel_cannot_serve_in_time_go_to_render(kernel_env, monkeypatch):
    """S3-KQ: the reads whose wait would run past the cut-off are rendered instead, and the
    build still ends in time."""
    import time

    import dossier.research.gateway as gateway
    import dossier.research.kernel as kernel
    monkeypatch.setenv("NIMBLE_BASE_URL", "http://nimble.test")  # the fast regime (R-04)
    monkeypatch.setattr(kernel, "MAX_SESSIONS", 1)
    monkeypatch.setattr(gateway, "FAST_CUTOFF", 2.0)
    router = KernelRouter(_many(10), slow=0.3)
    started = time.monotonic()
    _, spent = run_engine(router)
    assert calls(router, "render") and calls(router, "kernel")
    assert time.monotonic() - started < 3.0 and spent <= 80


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


def test_other_error_statuses_are_rendered(kernel_env):
    """N4: only 404 and 410 mean no page; a 403 to kernel may still render."""
    router = KernelRouter(FULL)
    router.forbidden = {FULL[0]["url"]}
    result, _ = run_engine(router)
    assert ("render", FULL[0]["url"]) in router.calls and FULL[0]["url"] in result.pages


def test_a_busy_vendor_is_not_asked_again_at_once():
    """N2: after a 429 on open, with a session open, no new open for a moment."""
    from dossier.research.kernel import KernelPool, KernelUnavailable

    class Busy:
        def __init__(self):
            self.opens = 0

        async def open_browser(self, provider):
            self.opens += 1
            if self.opens > 1:
                raise RuntimeError("HTTP 429: too many open sessions")
            return object()

    async def body():
        vendor = Busy()
        pool = KernelPool(vendor)
        first = await pool.acquire(0.1)          # one open session, in use
        for _ in range(5):
            try:
                await pool.acquire(0.05)
            except KernelUnavailable:
                pass
        pool.give_back(first, healthy=True)
        return vendor.opens, await pool.acquire(0.1) is first
    opens, reused = asyncio.run(body())
    assert opens == 2 and reused  # one refused open, then the open session served


def test_a_timed_out_kernel_read_keeps_its_place_in_the_budget(kernel_env, monkeypatch):
    """N1: a kernel read that falls back to render keeps its reserved unit and tops it up,
    so lower-priority overflow reads cannot take its budget first."""
    import dossier.research.kernel as kernel
    monkeypatch.setattr(kernel, "MAX_SESSIONS", 1)
    pages = [_page(f"https://acme-robotics.test/p{i:02d}", f"Acme Robotics was founded in {2000 + i}.")
             for i in range(8)]
    router = KernelRouter(pages, slow=0.7)
    result, spent = run_engine(router)
    assert spent <= 80
    read = {u for k, u in router.calls if k in ("kernel", "render")}
    assert pages[0]["url"] in read  # the highest-ranked page is read whatever the route


def test_a_free_session_is_used_whatever_the_time(kernel_env, monkeypatch):
    """B1: the 8.8 s arithmetic bounds only queued reads; past it, against live providers, a
    free session still serves every read (none goes to a 3-unit render)."""
    import dossier.research.gateway as gateway
    monkeypatch.setattr(gateway, "FAST_CUTOFF", -100.0)  # long past the fast cut-off
    router = KernelRouter(FULL)
    _, spent = run_engine(router)  # NIMBLE_BASE_URL unset: the live regime
    assert calls(router, "render") == [] and len(calls(router, "kernel")) == len(FULL)
    assert spent == len(calls(router, "search")) + 25 + len(FULL)


def read_in_priority_order(n_pages, units, load, expected, cutoff=None):
    """N1 probe: ``n_pages`` reads started together in priority order through a real pool
    whose loads take ``load`` s while ``expected`` s is what it measured before, on a budget
    of ``units``. Returns one letter per page: K kernel, n render, - not read."""
    import time as _time

    import dossier.research.gateway as gateway
    from dossier.research import BuildJob
    from dossier.research.gateway import Budget, CallFailed, Gateway
    from dossier.research.kernel import KernelPool

    urls = [f"https://acme-robotics.test/p{i:02d}" for i in range(n_pages)]
    router = KernelRouter([_page(u, "Acme Robotics was founded in 2014.") for u in urls],
                          slow=load)
    saved = gateway.FAST_CUTOFF
    if cutoff is not None:
        gateway.FAST_CUTOFF = cutoff

    async def body():
        job = BuildJob(domain="acme-robotics.test", previous={}, record_spend=lambda u: None)
        pool = KernelPool(router)
        pool._load_times.extend([expected] * 5)  # noqa: SLF001 - what it measured before
        gw = Gateway(router, job, _time.monotonic() + 300, 30.0, False, False,
                     asyncio.Semaphore(64), kernel=pool)
        gw.budget = Budget(job, units)

        async def one(url):
            try:
                await gw.read_page(url)
            except CallFailed:
                pass
        await asyncio.gather(*(one(u) for u in urls))
        return gw.budget.spent
    try:
        spent = asyncio.run(body())
    finally:
        gateway.FAST_CUTOFF = saved
    kernel = {u for k, u in router.calls if k == "kernel"}
    render = {u for k, u in router.calls if k == "render"}
    return "".join("K" if u in kernel else "n" if u in render else "-" for u in urls), spent


def _in_priority_order(pattern):
    """No page is left unread while a lower-priority page was rendered."""
    return all("n" not in pattern[i + 1:] for i, c in enumerate(pattern) if c == "-")


@pytest.mark.parametrize("units", [24, 30])
def test_a_slow_kernel_never_lets_a_lower_priority_render_take_a_pages_budget(units):
    """B2/N1 (the supervisor's probe, at half its times: 0.75 s loads against 0.35 s
    measured, a 4.4 s cut-off): a timed-out read's render keeps its turn."""
    pattern, spent = read_in_priority_order(24, units, load=0.75, expected=0.35, cutoff=4.4)
    assert _in_priority_order(pattern), pattern
    assert spent <= units


def test_waiters_retry_when_the_pause_after_a_429_ends():
    """If the last session ends during the 1.1 s pause after a 429, the reads waiting for one
    open a new session once the pause is over, rather than waiting out their limit."""
    from dossier.research.kernel import KernelPool

    class Vendor:
        def __init__(self):
            self.opens = 0

        async def open_browser(self, provider):
            self.opens += 1
            if self.opens == 2:
                raise RuntimeError("HTTP 429: too many open sessions")
            return object()

    async def body():
        pool = KernelPool(Vendor())
        first = await pool.acquire(0.1)
        try:
            await pool.acquire(0.1)  # this open is refused with a 429: the pause starts
        except Exception:  # noqa: BLE001 - KernelUnavailable: that read renders instead
            pass
        waiting = asyncio.ensure_future(pool.acquire(5.0))  # queued: no open during the pause
        await asyncio.sleep(0.1)
        pool.give_back(first, healthy=False)  # the only session ends during the pause
        started = asyncio.get_running_loop().time()
        await asyncio.wait_for(waiting, 3.0)
        return asyncio.get_running_loop().time() - started
    took = asyncio.run(body())
    assert took < 1.5


@pytest.mark.parametrize("failure", ["timeout", "dies", "503"])
def test_c07_queued_reads_give_way_to_an_earlier_pages_render(failure):
    """C-07: 24 reads, 24 units; the first two kernel loads fail after 1 s while the rest
    take 0.3 s. Their renders take units back from the lowest-ranked reads still queued
    (never sent), so u0 and u1 are rendered and the last pages give way."""
    import time

    from dossier.research import BuildJob
    from dossier.research.gateway import Budget, CallFailed, Gateway
    from dossier.research.kernel import KernelPool

    class Handle:
        async def goto(self, url, timeout=None):
            self.url = url
            slow = url in ("u0", "u1")
            await asyncio.sleep(1.0 if slow else 0.3)
            if slow and failure == "timeout":
                raise asyncio.TimeoutError()
            if slow and failure == "dies":
                raise RuntimeError("session gone")
            return SimpleNamespace(status_code=503 if slow else 200)

        async def read(self, format="text", timeout=None):
            return SimpleNamespace(content="Kind: news\n\nAcme Robotics was founded in 2014.")

        async def release(self):
            pass

    class Router:
        async def open_browser(self, provider):
            return Handle()

        async def extract(self, url, **kwargs):
            await asyncio.sleep(0.3)
            return SimpleNamespace(documents=[SimpleNamespace(content="Acme Robotics x.")])

    async def body():
        job = BuildJob(domain="acme-robotics.test", previous={}, record_spend=lambda u: None)
        router = Router()
        pool = KernelPool(router)
        pool._load_times.extend([0.3] * 5)  # noqa: SLF001
        gw = Gateway(router, job, time.monotonic() + 270, 30.0, False, False,
                     asyncio.Semaphore(256), pool)
        gw._answer_times = [0.5]  # noqa: SLF001
        gw.budget = Budget(job, 24)

        async def one(i):
            try:
                return "K" if (await gw.read_page(f"u{i}"))[1] == "kernel" else "n"
            except CallFailed:
                return "-"
        marks = "".join(await asyncio.gather(*(one(i) for i in range(24))))
        return marks, gw.budget
    marks, budget = asyncio.run(body())
    assert marks[:2] == "nn", marks
    first_unread = marks.find("-")
    assert first_unread < 0 or "K" not in marks[first_unread:] and "n" not in marks[first_unread:]
    assert budget.spent <= 24 and budget.reserved == 0 and not budget._held  # noqa: SLF001


def test_c07_an_evicted_read_keeps_its_turn_when_units_come_free(monkeypatch):
    """N1 with C-07 (the flake of the B2 probe under load): a queued read that gave its
    unit up to an earlier render still renders before a lower-priority page once units
    come free. 8 units, reads a1 a2 b c d in that order: d's kernel read fails at once, b's
    after 0.05 s while c is still queued (b's render takes c's unit back), and a1 a2 are
    served at 0.1 s, which frees their claims: 5 units are left, enough for one render, and
    it is c's, not d's."""
    import time

    import dossier.research.gateway as gateway
    from dossier.research import BuildJob
    from dossier.research.gateway import Budget, CallFailed, Gateway

    async def attempts(self, pool, url, load, ticket, evicted):
        if url == "d":
            return None
        if url == "b":
            await asyncio.sleep(0.05)
            return None
        if url == "c":  # waits for a session, unsent, until its unit is taken back
            self.budget.queue(ticket, evicted)
            await evicted.wait()
            return gateway._EVICTED  # noqa: SLF001
        await asyncio.sleep(0.1)
        self.budget.sent(gateway.KERNEL_COST)
        self.budget.answered(gateway.KERNEL_COST, charged=True, ticket=ticket)
        return "Acme Robotics was founded in 2014."

    monkeypatch.setattr(Gateway, "_kernel_attempts", attempts)
    rendered = []

    class Router:
        async def extract(self, url, **kwargs):
            rendered.append(url)
            return SimpleNamespace(documents=[SimpleNamespace(content="Acme Robotics x.")])

    async def body():
        job = BuildJob(domain="acme-robotics.test", previous={}, record_spend=lambda u: None)
        pool = SimpleNamespace(usable=lambda: True, has_free_session=lambda: True)
        gw = Gateway(Router(), job, time.monotonic() + 270, 30.0, False, False,
                     asyncio.Semaphore(64), kernel=pool)
        gw.budget = Budget(job, 8)

        async def one(url):
            try:
                return (await gw.read_page(url))[1][0]
            except CallFailed:
                return "-"
        marks = await asyncio.gather(*(one(u) for u in ("a1", "a2", "b", "c", "d")))
        return "".join(marks), gw.budget
    marks, budget = asyncio.run(body())
    assert marks == "kknn-", marks
    assert sorted(rendered) == ["b", "c"]
    assert (budget.spent, budget.reserved, budget._held) == (8, 0, {})  # noqa: SLF001


def _session_harness(goto, units, sessions_idle=0, idle_goto=None):
    """A Gateway over a fake kernel whose loads run ``goto(url)``; ``sessions_idle``
    sessions sit idle at the start and load with ``idle_goto`` (stale ones)."""
    import time

    from dossier.research import BuildJob
    from dossier.research.gateway import Budget, Gateway
    from dossier.research.kernel import KernelPool

    class Handle:
        def __init__(self, load):
            self.load = load

        async def goto(self, url, timeout=None):
            return await self.load(url)

        async def read(self, format="text", timeout=None):
            return SimpleNamespace(content="Kind: news\n\nAcme Robotics was founded in 2014.")

        async def release(self):
            pass

    class Router:
        opened = 0

        async def open_browser(self, provider):
            Router.opened += 1
            return Handle(goto)

        async def extract(self, url, **kwargs):
            await asyncio.sleep(0.05)
            return SimpleNamespace(documents=[SimpleNamespace(content="Acme Robotics x.")])

    job = BuildJob(domain="acme-robotics.test", previous={}, record_spend=lambda u: None)
    router = Router()
    pool = KernelPool(router)
    pool._load_times.extend([0.05] * 5)  # noqa: SLF001
    pool._idle = [Handle(idle_goto) for _ in range(sessions_idle)]  # noqa: SLF001
    pool._open = sessions_idle  # noqa: SLF001
    gw = Gateway(router, job, time.monotonic() + 270, 30.0, False, True,
                 asyncio.Semaphore(256), pool)
    gw._answer_times = [0.5]  # noqa: SLF001
    gw.budget = Budget(job, units)
    return gw, router


def test_a_page_that_kills_its_session_renders_in_its_turn():
    """A load that dies at once on a session that did not sit idle is the page's doing, not
    a stale session: it renders at once, ahead of later pages (which give way, C-07), rather
    than queue again behind them and be priced out."""
    from dossier.research.gateway import CallFailed

    async def load(url):
        await asyncio.sleep(0.05)
        if url == "u4":
            raise RuntimeError("session gone")
        return SimpleNamespace(status_code=200)

    async def body():
        gw, _ = _session_harness(load, 14)

        async def one(i):
            try:
                return "K" if (await gw.read_page(f"u{i}"))[1] == "kernel" else "n"
            except CallFailed:
                return "-"
        return "".join(await asyncio.gather(*(one(i) for i in range(16))))
    marks = asyncio.run(body())
    assert marks[4] == "n", marks
    first_unread = marks.find("-")
    assert first_unread > 4 and "K" not in marks[first_unread:], marks


def test_stale_idle_sessions_are_passed_over_for_a_fresh_one():
    """Sessions that sat idle may have gone stale and fail at once: the read tries the next
    session, so it is still read through kernel."""
    async def stale(url):
        raise RuntimeError("session expired")

    async def fresh(url):
        await asyncio.sleep(0.01)
        return SimpleNamespace(status_code=200)

    async def body():
        gw, router = _session_harness(fresh, 5, sessions_idle=3, idle_goto=stale)
        _, provider = await gw.read_page("u0")
        return provider, router.opened, gw.budget.spent
    provider, opened, spent = asyncio.run(body())
    assert (provider, opened, spent) == ("kernel", 1, 1)


# E1 (C-09, C-10): one record settles each unit; cancellation loses no unit or session.

class _FakeSession:
    def __init__(self, router):
        self.router = router

    async def goto(self, url, timeout=None):
        took, outcome = self.router.plan(url)
        await asyncio.sleep(took)
        if outcome == "timeout":
            raise asyncio.TimeoutError()
        if outcome == "dies":
            raise RuntimeError("session gone")
        return SimpleNamespace(status_code=503 if outcome == "503" else 200)

    async def read(self, format="text", timeout=None):
        return SimpleNamespace(content="Kind: news\n\nAcme Robotics was founded in 2014.")

    async def release(self):
        await asyncio.sleep(0)


class _FakeKernelRouter:
    def __init__(self, plan, render=0.05, opens=None):
        self.plan, self.render, self.opens = plan, render, opens

    async def open_browser(self, provider):
        if self.opens is not None:
            await self.opens.wait()
        return _FakeSession(self)

    async def extract(self, url, **kwargs):
        await asyncio.sleep(self.render)
        return SimpleNamespace(documents=[SimpleNamespace(content="Acme Robotics x.")])


def _checked_gateway(router, pool, units, domain="acme-robotics.test", batch=None, live=True):
    """A Gateway whose budget checks the ledgers after every change: spent + reserved
    within the budget, reserved never below 0, and, in a batch, the pool's count for this
    build equal to spent + reserved and the pool never past its units."""
    import time

    from dossier.research import BuildJob
    from dossier.research.gateway import Budget, Gateway

    class Checked(Budget):
        def settle(self, cost, charged, ticket=None):
            super().settle(cost, charged, ticket)
            self.check()

        def reserve(self, cost, ticket=None, render=False):
            ok = super().reserve(cost, ticket, render)
            self.check()
            return ok

        def check(self):
            assert 0 <= self.reserved and self.spent + self.reserved <= self._units
            assert all(v > 0 for v in self._held.values())
            if self._pool is not None:
                assert self._pool._used[domain] == self.spent + self.reserved  # noqa: SLF001
                assert sum(self._pool._used.values()) <= self._pool.units  # noqa: SLF001

    job = BuildJob(domain=domain, previous={}, record_spend=lambda u: None, pool=batch)
    gw = Gateway(router, job, time.monotonic() + 270, 30.0, False, live,
                 asyncio.Semaphore(256), pool)
    gw._answer_times = [0.05]  # noqa: SLF001
    gw.budget = Checked(job, units)
    return gw


def test_a_read_evicted_then_cancelled_settles_its_unit_once():
    """C-10: take-back settles the unit through the held record; the cancelled read then
    finds nothing to give back, so neither ledger counts the unit twice."""
    from dossier.research.kernel import KernelPool
    from dossier.research.pool import BudgetPool

    async def body():
        opens = asyncio.Event()  # sessions never open: the read stays unsent
        router = _FakeKernelRouter(lambda url: (0.01, "ok"), opens=opens)
        batch = BudgetPool(10, 1)
        batch.join("acme-robotics.test")
        gw = _checked_gateway(router, KernelPool(router), 10, batch=batch)
        read = asyncio.ensure_future(gw.read_page("u1"))
        await asyncio.sleep(0.01)
        assert gw.budget.reserved == 1 and batch._used["acme-robotics.test"] == 1  # noqa: SLF001
        gw.budget.take_back(0, lambda: False)  # an earlier need takes the unit back
        read.cancel()  # and the read is cancelled before it sees that
        await asyncio.gather(read, return_exceptions=True)
        return gw.budget, batch
    budget, batch = asyncio.run(body())
    assert (budget.reserved, budget.spent, budget._held) == (0, 0, {})  # noqa: SLF001
    assert batch._used["acme-robotics.test"] == 0  # noqa: SLF001


def test_random_cancellation_loses_no_session_and_no_unit():
    """E1b: 300 rounds of reads cancelled at random moments (waiting, loading, rendering);
    afterwards no unit is reserved, and all four sessions serve reads again."""
    import random

    from dossier.research.kernel import KernelPool

    rng = random.Random(3)

    async def body():
        router = _FakeKernelRouter(lambda url: (rng.choice((0.0, 0.002, 0.01)),
                                                rng.choices(("ok", "dies", "503"), (8, 1, 1))[0]),
                                   render=0.003)
        pool = KernelPool(router)
        for _ in range(300):
            gw = _checked_gateway(router, pool, 80)
            reads = [asyncio.ensure_future(gw.read_page(f"u{i}")) for i in range(rng.randint(1, 9))]
            await asyncio.sleep(rng.choice((0.0, 0.001, 0.003, 0.008)))
            for r in reads:
                if rng.random() < 0.7:
                    r.cancel()
            await asyncio.gather(*reads, return_exceptions=True)
            assert gw.budget.reserved == 0 and not gw.budget._held  # noqa: SLF001
        await asyncio.sleep(0.05)
        assert pool._open == len(pool._idle) and pool._open <= 4  # noqa: SLF001
        router.plan = lambda url: (0.02, "ok")
        gw = _checked_gateway(router, pool, 80)
        served = await asyncio.gather(*(gw.read_page(f"v{i}") for i in range(4)))
        return [provider for _, provider in served]
    assert asyncio.run(body()) == ["kernel"] * 4


@pytest.mark.parametrize("seed", range(40))
def test_ledgers_hold_at_every_step_in_a_tight_two_build_batch(seed):
    """E1a: two builds share a tight batch; their reads fail, time out or are served at
    random, renders take units back from queued reads (C-07). At every change of either
    budget: spent + reserved within it, reserved never below 0, the pool's count equal to
    spent + reserved; at the end nothing is reserved and the pool's count is what was spent."""
    import random

    from dossier.research.gateway import CallFailed
    from dossier.research.kernel import KernelPool
    from dossier.research.pool import BudgetPool

    rng = random.Random(seed)
    outcomes = {f"{b}{i}": (rng.choice((0.005, 0.02, 0.06)),
                            rng.choices(("ok", "dies", "503"), (7, 1, 1))[0])
                for b in "ab" for i in range(12)}

    async def body():
        router = _FakeKernelRouter(lambda url: outcomes[url], render=0.01)
        pool = KernelPool(router)
        batch = BudgetPool(rng.randint(6, 24), 2)
        gws = {}
        for b, domain in (("a", "a.test"), ("b", "b.test")):
            batch.join(domain)
            gws[b] = _checked_gateway(router, pool, 80, domain=domain, batch=batch)

        async def one(b, i):
            try:
                await gws[b].read_page(f"{b}{i}")
            except CallFailed:
                pass
        await asyncio.gather(*(one(b, i) for b in "ab" for i in range(12)))
        return gws, batch
    gws, batch = asyncio.run(body())
    for b, domain in (("a", "a.test"), ("b", "b.test")):
        budget = gws[b].budget
        assert budget.reserved == 0 and not budget._held  # noqa: SLF001
        assert batch._used[domain] == budget.spent  # noqa: SLF001
    assert sum(g.budget.spent for g in gws.values()) <= batch.units
