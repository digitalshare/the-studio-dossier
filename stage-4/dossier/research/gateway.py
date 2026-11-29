"""Every provider call, made through WebRouter, priced, budgeted and retried in one place.

- Cost (spec §9) is reserved against the build's 80-unit budget before a call starts,
  in-flight calls included, and recorded only once known: a call the provider refuses
  with an error status costs nothing; an answered call, a call that timed out or lost its
  connection, and an extract answered with no page cost the table price.
- The SDK's own retries are off, so every attempt is seen and priced here. A refused call
  (429 or 5xx) is tried again after more than a second, a few times.
- A call that the provider answered without an error marks the build as having
  succeeded (ruling A-08).
"""
from __future__ import annotations

import asyncio
import logging
import time
from collections.abc import Awaitable, Callable
from dataclasses import dataclass
from typing import Any, TypeVar

from web_router import ExtractFailedError, ProviderError, WebRouterError

from dossier.research import BuildJob
from dossier.research.kernel import (KERNEL_COST, LOAD_TIMEOUT, MAX_SESSIONS, KernelPool,
                                     KernelUnavailable)
from dossier.research.pages import looks_like_page_text

_MISSING = object()  # a kernel load answered with an error status: no such page

log = logging.getLogger("dossier.research")

T = TypeVar("T")

SEARCH_COST = {("nimble", "lite"): 1, ("nimble", "fast"): 5, ("nimble", "deep"): 15,
               ("tavily", "lite"): 8, ("tavily", "fast"): 16, ("tavily", "deep"): 16}
EXTRACT_COST = {"nimble": 1, "tavily": 2}
RENDER_COST = 3  # a Nimble extract that loads the page in a browser, per URL (stage 2)
RESEARCH_COST = 25
BUDGET_UNITS = 80

REFUSED_RETRIES = 3        # further attempts after a 429/5xx refusal: a call refused
                           # three times in a row is answered on its next attempt
RETRY_WAIT_SECONDS = 1.1   # a repeat within 1 s of a 429 is refused again
METHOD_DOWN_AFTER = 2      # distinct calls of one method refused on every attempt before
                           # the method is not tried again in this build
MIN_CALL_SECONDS = 30.0    # no call starts with less than this left (ruling A-09)
RESEARCH_SECONDS = 240.0   # how long a research run is waited for (live runs take minutes)
FAST_ANSWER = 1.0          # ruling R-04: while every answer arrives within this, the build
FAST_CUTOFF = 8.8          # starts no call or attempt after this many seconds
RENDER_FALLBACK = 1.0      # seconds, beyond this build's typical answer time, that a read
                           # giving up on kernel keeps for its render and the page's reading
MAX_STATUS_RECHECKS = 30   # refused or unreadable status checks of one run before giving up
# Provider requests in flight across all builds. Enough that 50 concurrent builds whose
# calls take about a second never queue (spec §8, 10 s; §2, 50 requests in flight), and
# below the shared client's connection pool, so no request waits in the pool, where a pool
# timeout would look like a lost call.
PROVIDER_SLOTS = 256


class CallFailed(Exception):
    """The call produced no answer: refused, unanswered, out of budget or out of time.
    ``lost`` is True when no answer arrived (timeout, connection), so trying the same call
    again may succeed."""

    def __init__(self, message: str, lost: bool = False) -> None:
        super().__init__(message)
        self.lost = lost


@dataclass(frozen=True)
class Hit:
    """One lite search result: its URL, title and the snippet served for it."""
    url: str
    title: str
    snippet: str
    provider: str


class Budget:
    def __init__(self, job: BuildJob, units: int = BUDGET_UNITS) -> None:
        self._job = job
        self._units = units
        self.reserved = 0
        self.spent = 0

    def reserve(self, cost: int) -> bool:
        if self.spent + self.reserved + cost > self._units:
            return False
        self.reserved += cost
        return True

    def settle(self, cost: int, charged: bool) -> None:
        self.reserved -= cost
        if charged:
            self.spent += cost
            self._job.record_spend(cost)

    def can_afford(self, cost: int) -> bool:
        return self.spent + self.reserved + cost <= self._units


class Gateway:
    """The provider calls of one build."""

    def __init__(self, router: Any, job: BuildJob, deadline: float, call_timeout: float,
                 tavily: bool, live: bool, slots: asyncio.Semaphore,
                 kernel: KernelPool | None = None) -> None:
        self._router = router
        self._kernel = kernel  # shared by every build; None when kernel is not configured
        self._slots = slots  # shared by every build: provider requests in flight
        self._job = job
        self.budget = Budget(job)
        self._deadline = deadline
        self._call_timeout = call_timeout
        self.tavily = tavily
        self.started = time.monotonic()
        # Ruling R-04: against non-live endpoints that have answered every call within a
        # second, the build stops starting calls at FAST_CUTOFF (spec §8's 10 s bound);
        # otherwise ruling A-09's slow-provider timing applies.
        self._fast = not live
        self._refused: dict[tuple[str, str], int] = {}  # method -> calls refused throughout
        self._answered: set[tuple[str, str]] = set()     # methods with an answered call
        self._answer_times: list[float] = []             # seconds each answer took
        self.rate_limit_waits = 0.0                        # seconds spent waiting after 429s
        self._waiting = 0                                  # calls waiting after a 429 now
        self._wait_started = 0.0

    def remaining(self) -> float:
        return self._deadline - time.monotonic()

    def _method_down(self, method: tuple[str, str]) -> bool:
        """A method none of whose calls was ever answered, and whose calls were refused
        throughout at least ``METHOD_DOWN_AFTER`` times."""
        return method not in self._answered and self._refused.get(method, 0) >= METHOD_DOWN_AFTER

    async def _rate_limit_wait(self) -> None:
        """Wait before repeating a call answered 429. While any call of the build waits so,
        the build's clock for the 10 s bound stands still (ruling B-09)."""
        if self._waiting == 0:
            self._wait_started = time.monotonic()
        self._waiting += 1
        try:
            await asyncio.sleep(RETRY_WAIT_SECONDS)
        finally:
            self._waiting -= 1
            if self._waiting == 0:
                self.rate_limit_waits += time.monotonic() - self._wait_started

    def elapsed(self) -> float:
        """Seconds since the build started, not counting waits to repeat a call after a
        429 (stage 2, Rate limits; ruling B-09)."""
        return time.monotonic() - self.started - self.rate_limit_waits

    def out_of_time(self) -> bool:
        """No new call or attempt may start: too close to the engine's end (A-09), or past
        the fast-regime cut-off (R-04, 429 waits excluded)."""
        if self.remaining() < MIN_CALL_SECONDS:
            return True
        return self._fast and self.elapsed() > FAST_CUTOFF

    def median_answer(self) -> float:
        """The median time this build's provider calls took to answer (0 before any)."""
        times = sorted(self._answer_times)
        return times[len(times) // 2] if times else 0.0

    def _timed(self, started: float) -> None:
        took = time.monotonic() - started
        self._answer_times.append(took)
        if took > FAST_ANSWER:
            self._fast = False

    async def _attempt(self, cost: int, call: Callable[[], Awaitable[T]], what: str,
                       method: tuple[str, str], retries: int = REFUSED_RETRIES,
                       success: bool = True, reserved: bool = False) -> T | None:
        """Run ``call`` with its cost reserved; None for an extract with no page. With
        ``success`` False an answer does not yet make the build a success (a research run
        that is only accepted). With ``reserved`` the caller has reserved the cost already.

        The cost stays reserved from the first attempt until the call is answered or
        finally fails, through the waits before repeating a refused attempt: no other call
        of the build can take those units meanwhile, so a refused call is repeated rather
        than lost for want of budget."""
        held = reserved

        def release() -> None:
            nonlocal held
            if held:
                self.budget.settle(cost, charged=False)
                held = False

        def charge() -> None:
            nonlocal held
            self.budget.settle(cost, charged=True)
            held = False

        try:
            if self._method_down(method):
                raise CallFailed(f"{what}: {method[1]} refused throughout earlier")
            server_errors = 0
            last_status: int | None = None
            for attempt in range(1 + retries):
                if attempt:
                    if last_status == 429:
                        await self._rate_limit_wait()
                    else:
                        await asyncio.sleep(RETRY_WAIT_SECONDS)
                if self.out_of_time():
                    raise CallFailed(f"{what}: no time left")
                if not held:
                    if not self.budget.reserve(cost):
                        raise CallFailed(f"{what}: no budget left")
                    held = True
                sent = False
                try:
                    async with self._slots:
                        if self.out_of_time():  # the wait for a slot may have used the time
                            raise CallFailed(f"{what}: no time left")
                        sent = True
                        started = time.monotonic()
                        result = await asyncio.wait_for(
                            call(), min(self._call_timeout + 5, self.remaining()))
                except ExtractFailedError:
                    self._timed(started)
                    self._answered.add(method)
                    charge()
                    return None  # answered with no page: charged, not a success
                except ProviderError as exc:
                    self._timed(started)
                    status = exc.status_code
                    if status is None or status < 400:  # no answer, or an unusable answer
                        charge()
                        raise CallFailed(f"{what}: {exc}", lost=status is None) from exc
                    if status == 429 or status >= 500:  # refused, free: repeated, units held
                        log.info("%s refused with %s (attempt %d)", what, status, attempt + 1)
                        last_status = status
                        server_errors += status >= 500
                        continue
                    raise CallFailed(f"{what}: {exc}") from exc
                except WebRouterError as exc:  # refused inside WebRouter: no request was sent
                    raise CallFailed(f"{what}: {exc}") from exc
                except (asyncio.TimeoutError, OSError) as exc:
                    self._fast = False
                    charge()
                    raise CallFailed(f"{what}: no answer", lost=True) from exc
                except asyncio.CancelledError:
                    if sent:
                        charge()  # once sent, it costs (spec §9)
                    raise
                self._timed(started)
                self._answered.add(method)
                charge()
                if success:
                    self._job.succeeded = True
                return result
            if server_errors:  # a 429 never takes a method down (ruling B-09)
                self._refused[method] = self._refused.get(method, 0) + 1
            raise CallFailed(f"{what}: refused")
        finally:
            release()  # not charged: the units go back to the build

    async def search(self, query: str, provider: str = "nimble",
                     retries: int = REFUSED_RETRIES, reserved: bool = False) -> list[Hit]:
        """A lite search (title, URL and snippet): the cheapest search of each provider."""
        def call() -> Awaitable[Any]:
            return self._router.search(query, provider=provider, search_depth="lite",
                                       max_results=10, data_apis=False)

        response = await self._attempt(SEARCH_COST[(provider, "lite")], call,
                                       f"search {query!r} via {provider}",
                                       (provider, "search"), retries, reserved=reserved)
        return [Hit(url=r.url, title=r.title or "", snippet=r.content or r.description or "",
                    provider=provider)
                for r in (response.results if response is not None else [])]

    def read_cost(self) -> int:
        """Units one page's browser text is expected to cost now."""
        return KERNEL_COST if self._kernel is not None and self._kernel.usable() else RENDER_COST

    async def read_page(self, url: str, rounds_after: int = 0) -> tuple[str | None, str]:
        """A page's browser text and the provider that served it. A kernel session is
        preferred whenever one can serve the page in time (ruling R3-1); otherwise, or when
        the session fails or its text does not look like a page's, a Nimble render. None
        when the page does not exist (an error status from kernel: no text, no version, no
        charge). Raises CallFailed when no reader answered. ``rounds_after``: the rounds of
        calls the build still makes after this read, which a wait for kernel leaves time for."""
        text, held = await self._kernel_read(url, rounds_after)
        if text is _MISSING:
            return None, "kernel"
        if text is not None:
            return text, "kernel"
        if held:
            # The kernel unit is still reserved: top it up to a render's cost, so the page
            # keeps its place in the budget ahead of later, lower-priority reads (N1).
            if not self.budget.reserve(RENDER_COST - KERNEL_COST):
                self.budget.settle(KERNEL_COST, charged=False)
            else:
                return await self.extract(url, render=True, reserved=True), "nimble"
        return await self.extract(url, render=True), "nimble"

    async def _kernel_read(self, url: str, rounds_after: int) -> tuple[Any, bool]:
        """The page's kernel text, ``_MISSING`` for a page that does not exist, or None to
        read it another way; and whether its kernel unit is still reserved (for the caller
        to keep for a render). The unit is reserved before waiting for a session (so later,
        cheaper reads cannot take it) and charged once a page was served."""
        pool = self._kernel
        if pool is None or not pool.usable() or self.out_of_time():
            return None, False
        if (pool.expected_wait(self._kernel_load_time()) > self._kernel_wait_limit(rounds_after)
                or not self.budget.reserve(KERNEL_COST)):
            return None, False
        load = {"charged": False}
        keep = False
        try:
            value = await self._kernel_attempts(pool, url, load, rounds_after)
            keep = value is None and not load["charged"]
            return value, keep
        finally:
            if not load["charged"] and not keep:
                self.budget.settle(KERNEL_COST, charged=False)

    def _kernel_load_time(self) -> float:
        """How long one kernel load is expected to take: the pool's recent loads, or before
        any, this build's provider answers so far (0.5 s before any answer)."""
        assert self._kernel is not None
        return self._kernel.load_time(self.median_answer() or 0.5)

    def _kernel_wait_limit(self, rounds_after: int) -> float:
        """Seconds a page read may wait for a kernel session: the wait must leave time to
        load the page, for a render if the wait runs out (``RENDER_FALLBACK`` beyond this
        build's median answer time) and for the ``rounds_after`` rounds of calls that
        follow, all before the fast regime's cut-off (R-04), whichever regime the build is
        in: a queue for kernel never makes a build longer than the 10 s bound allows, even
        once a slow answer under load has ended the fast regime. Within that, waiting is
        preferred to a render, which costs three times as much (S3-KQ)."""
        left = min(FAST_CUTOFF - self.elapsed(), self.remaining() - MIN_CALL_SECONDS)
        answer = self.median_answer()
        return left - RENDER_FALLBACK - (1 + rounds_after) * answer - self._kernel_load_time()

    async def _kernel_attempts(self, pool: KernelPool, url: str, load: dict[str, bool],
                               rounds_after: int) -> Any:
        """Text, ``_MISSING`` or None; ``load["charged"]`` once a served load is charged."""
        for _ in range(MAX_SESSIONS + 1):  # past every stale session to a fresh one
            try:
                handle = await pool.acquire(self._kernel_wait_limit(rounds_after))
            except KernelUnavailable as exc:
                log.info("%s: %s", url, exc)
                return None
            healthy, started = False, time.monotonic()
            try:
                if self.out_of_time():
                    healthy = True  # this build's limit, not the session's
                    return None
                async with self._slots:
                    status = await asyncio.wait_for(pool.goto(handle, url), LOAD_TIMEOUT + 5)
                    if status in (404, 410):  # no such page: no text, version or charge
                        healthy = True
                        return _MISSING
                    if status is not None and status >= 400:
                        healthy = True  # refused or failing for kernel: try a render (N4)
                        return None
                    self.budget.settle(KERNEL_COST, charged=True)  # a page was served
                    load["charged"] = True
                    text = await asyncio.wait_for(pool.read(handle), LOAD_TIMEOUT + 5)
                healthy = True
                self._timed(started)
                self._answered.add(("kernel", "load"))
                self._job.succeeded = True
                if looks_like_page_text(text):
                    return text
                log.info("kernel text of %s does not look like a page; rendering", url)
                return None
            except asyncio.TimeoutError:
                self._fast = False
                return None  # no answer in time: render rather than wait again
            except Exception as exc:  # noqa: BLE001 - the session failed (gone, crashed)
                log.info("kernel session failed on %s: %s", url, exc)
                if load["charged"]:
                    return None  # served but unread: render it
            finally:
                pool.give_back(handle, healthy=healthy, took=time.monotonic() - started)
        return None

    async def extract(self, url: str, render: bool = False, reserved: bool = False) -> str | None:
        """The served text of ``url`` through Nimble, or None when it has no page. With
        ``render`` Nimble loads the page in a browser and serves the text the browser shows
        once it has loaded, with no control activated: the page's text in stage 2."""
        options = {"render": True} if render else None

        def call() -> Awaitable[Any]:
            # Markdown, asked for by name: Nimble serves no plain text, and markdown is
            # closer to what a browser shows than HTML (pages.visible_text strips the rest).
            return self._router.extract(url, provider="nimble", format="markdown",
                                        provider_options=options, data_apis=False)

        cost = RENDER_COST if render else EXTRACT_COST["nimble"]
        response = await self._attempt(cost, call, f"extract {url}", ("nimble", "extract"),
                                       reserved=reserved)
        if response is None:
            return None
        for document in response.documents:
            return document.content or ""
        return None

    async def research(self, query: str, fields: tuple[str, ...],
                       reserved: bool = False) -> list[str]:
        """One research run: started once (25 units once accepted, never restarted), then
        waited for; a refused or lost status check is simply asked again. The URLs its
        claims for these fields cite, in order: each is evidence to be read (stage 2)."""
        schema = {"type": "object",
                  "properties": {name: {"type": ["string", "integer", "null"]}
                                 for name in fields}}
        what = f"research {query!r}"

        def submit() -> Awaitable[Any]:
            return self._router.submit_research(query, provider="nimble", output_schema=schema)

        run = await self._attempt(RESEARCH_COST, submit, what, ("nimble", "research"),
                                  success=False, reserved=reserved)
        response = await self._research_result(run, what)
        self._job.succeeded = True
        urls: list[str] = []
        for citation in response.citations:
            name = (citation.field or "").removeprefix("$.")
            if name in fields and citation.url and citation.url not in urls:
                urls.append(citation.url)
        return urls

    async def _research_result(self, run: Any, what: str) -> Any:
        """The accepted run's answer. A refused or lost status check of a run still queued
        or running is asked again, a bounded number of times; a run that ended without an
        answer (failed or cancelled) is not waited for. A run that has not answered within
        a second of being looked at is an answer slower than a second, so the build leaves
        the fast regime (R-04) and the run is waited for under A-09; while the build is
        fast, later looks stop at its cut-off."""
        give_up = time.monotonic() + min(RESEARCH_SECONDS, max(self.remaining() - 1, 1))
        for check in range(1 + MAX_STATUS_RECHECKS):
            left = give_up - time.monotonic()
            if self._fast:
                if check and self.elapsed() > FAST_CUTOFF:
                    break
                wait = min(left, FAST_ANSWER)
            else:
                wait = left
            if wait <= 0:
                break
            started = time.monotonic()
            try:
                answer = await asyncio.wait_for(run.aresult(timeout=None), wait)
                self._timed(started)
                return answer
            except ProviderError as exc:
                self._timed(started)
                status = exc.status_code
                progress = getattr(run, "progress", None)
                ended = progress is not None and progress.is_terminal
                if ended or (status is not None and status != 429 and status < 500):
                    raise CallFailed(f"{what}: the run failed: {exc}") from exc
                log.info("%s: status check answered %s; asking again", what, status)
                if status == 429:
                    await self._rate_limit_wait()
                    continue
            except asyncio.TimeoutError as exc:
                if wait < left:  # still queued or running after a second (ruling N1)
                    self._fast = False
                    continue
                raise CallFailed(f"{what}: no result in time") from exc
            except WebRouterError as exc:
                raise CallFailed(f"{what}: no result in time") from exc
            await asyncio.sleep(RETRY_WAIT_SECONDS)
        raise CallFailed(f"{what}: no result in time")
