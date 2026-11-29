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
from dossier.research.lineage import usable_url
from dossier.research.pages import looks_like_page_text

_MISSING = object()  # a kernel load answered with an error status: no such page
_EVICTED = object()  # a queued kernel read gave its unit up to an earlier need (C-07)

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
STALE_FAILURE_SECONDS = 0.25  # a session failing sooner than this was stale: try a fresh one
LIVE_QUEUE_WAIT = 10.0     # seconds a read may wait for a kernel session against live providers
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
    again may succeed; ``refused`` when the provider (or WebRouter for it) refused it, as
    opposed to this build running out of budget or time."""

    def __init__(self, message: str, lost: bool = False, refused: bool = False) -> None:
        super().__init__(message)
        self.lost = lost
        self.refused = refused


@dataclass(frozen=True)
class Hit:
    """One lite search result: its URL, title and the snippet served for it."""
    url: str
    title: str
    snippet: str
    provider: str


class Budget:
    """A build's units: reserved before a call starts, charged once its cost is known.

    Page reads keep their priority order, given by their tickets (N1). A kernel read that
    may still fall back claims the 2 further units its render would need; a render waiting
    for units is a request for its whole cost. A render may reserve only what the claims
    and requests of earlier tickets leave, and a kernel read only what their requests
    leave, so a lower-priority page never takes the budget a higher-priority page's render
    needs. A request waits while earlier tickets are open or later reads still hold units
    that may come free. Calls that are not page reads ignore all this.

    Take-back (ruling C-07): a kernel read that holds its unit but has not been sent (it is
    queued for a session) gives the unit up to an earlier ticket's need, the lowest-ranked
    such read first: a render after a kernel failure, or the fetch of an original for that
    ticket's page. The unit leaves this budget and the batch's together, and the read
    leaves the queue without loading; nothing is sent without a reserved unit."""

    def __init__(self, job: BuildJob, units: int = BUDGET_UNITS) -> None:
        self._job = job
        self._units = units
        self._pool = job.pool  # a batch build reserves against the batch's budget too
        self.outstanding = 0  # units of calls sent and not yet answered (ruling H-13)
        self.reserved = 0
        self.spent = 0
        self._claims: dict[int, int] = {}    # read ticket -> units its render may still need
        self._requests: dict[int, int] = {}  # read ticket -> units its waiting render needs
        self._held: dict[int, int] = {}      # read ticket -> units it has reserved
        self._queued: dict[int, asyncio.Event] = {}  # unsent kernel reads -> set to evict
        self._changed: asyncio.Event | None = None

    def reserve(self, cost: int, ticket: int | None = None, render: bool = False) -> bool:
        """Reserve ``cost``; for a page read's ``ticket``, only within what earlier tickets
        leave (their requests, and for a render also their claims). A kernel read's unit
        is held under its ticket until settled with it."""
        if not self._fits(cost, ticket, render):
            return False
        if self._pool is not None:
            self._pool.reserve(self._job.domain, cost)
        self.reserved += cost
        if ticket is not None and not render:
            self._held[ticket] = self._held.get(ticket, 0) + cost
        return True

    def _fits(self, cost: int, ticket: int | None, render: bool) -> bool:
        ahead = 0 if ticket is None else self._ahead(ticket, render)
        if self.spent + self.reserved + cost + ahead > self._units:
            return False
        return self._pool is None or self._pool.can_afford(self._job.domain, cost + ahead)

    def queue(self, ticket: int, evicted: asyncio.Event) -> None:
        """A kernel read holding its unit waits for a session: it may be asked to give the
        unit up (``evicted`` is set) until it is sent."""
        self._queued[ticket] = evicted

    def unqueue(self, ticket: int) -> None:
        self._queued.pop(ticket, None)

    def take_back(self, ticket: int, fits: Callable[[], bool]) -> None:
        """Free units for ``ticket``'s need from unsent reads ranked below it, the lowest
        first, until ``fits()``: each gives its unit back (in both ledgers) and its claim
        up, and is told to leave the queue."""
        for later in sorted((t for t in self._queued if t > ticket), reverse=True):
            if fits():
                return
            evicted = self._queued.pop(later)
            units = self._held.get(later, 0)
            if units:
                self.settle(units, charged=False, ticket=later)
            self.unclaim(later)
            evicted.set()

    def release(self, ticket: int) -> None:
        """Give back whatever a kernel read still holds under ``ticket``, uncharged. The held
        record is the one account of who owns a read's unit: a unit taken back is no longer
        in it, so it is never settled twice (C-07, C-10)."""
        units = self._held.get(ticket, 0)
        if units:
            self.settle(units, charged=False, ticket=ticket)

    def reserve_ahead(self, cost: int, ticket: int) -> bool:
        """Reserve ``cost`` for a need of ``ticket``'s page that goes ahead of unsent reads
        (an original's fetch), taking units back from those ranked below it if need be."""
        if self.reserve(cost):
            return True
        self.take_back(ticket, lambda: self._fits(cost, None, False))
        return self.reserve(cost)

    def settle(self, cost: int, charged: bool, ticket: int | None = None) -> None:
        """A reservation of ``cost`` ends, spent (charged) or given back. More than is
        reserved can never be given back: that would hand the build (and the batch) units
        it never had. Such a settle is refused and logged loudly; a charge is still counted
        in full, since it was billed."""
        if cost > self.reserved:
            log.error("%s: settling %d units with %d reserved (charged %s): refused beyond "
                      "the reservation", self._job.domain, cost, self.reserved, charged)
            unreserved = cost - self.reserved
            cost = self.reserved
            if charged:
                self.spent += unreserved
                self._job.record_spend(unreserved)
                if self._pool is not None:
                    self._pool.charge_unreserved(self._job.domain, unreserved)
        self.reserved -= cost
        if self._pool is not None:
            self._pool.settle(self._job.domain, cost, charged)
        if ticket is not None:
            left = self._held.get(ticket, 0) - cost
            if left > 0:
                self._held[ticket] = left
            else:
                self._held.pop(ticket, None)
        if charged:
            self.spent += cost
            self._job.record_spend(cost)
        self._notify()

    def room(self) -> int:
        """Units this build may still reserve (within the batch's budget too)."""
        own = max(0, self._units - self.spent - self.reserved)
        return own if self._pool is None else min(own, self._pool.available(self._job.domain))

    def sent(self, cost: int) -> None:
        """A call's units are on disk as outstanding before it goes out (H-13)."""
        if cost:
            self.outstanding += cost
            self._job.record_outstanding(cost, True)

    def withdrawn(self, cost: int) -> None:
        """A sent call turned out to cost nothing; its units stay reserved for a retry."""
        if cost:
            self.outstanding -= cost
            self._job.record_outstanding(-cost, True)

    def answered(self, cost: int, charged: bool, ticket: int | None = None) -> None:
        """A sent call was answered (or will never be): charged, or its units go back. One
        write either way: a charge carries the outstanding change with it."""
        if cost:
            self.outstanding -= cost
            self._job.record_outstanding(-cost, not charged)
        self.settle(cost, charged, ticket)

    def can_afford(self, cost: int) -> bool:
        return self.spent + self.reserved + cost <= self._units and (
            self._pool is None or self._pool.can_afford(self._job.domain, cost))

    def claim(self, ticket: int, units: int) -> None:
        self._claims[ticket] = units

    def unclaim(self, ticket: int) -> None:
        if self._claims.pop(ticket, None) is not None:
            self._notify()

    async def reserve_render(self, cost: int, ticket: int, stop: Callable[[], bool]) -> bool:
        """Reserve a render's ``cost`` for read ``ticket`` in its turn (see the class);
        False when the units will not be there, or ``stop()`` says no call may start any
        more."""
        self._requests[ticket] = cost
        try:
            while True:
                if self.reserve(cost, ticket, render=True):
                    return True
                self.take_back(ticket, lambda: self._fits(cost, ticket, True))
                if self.reserve(cost, ticket, render=True):
                    return True
                if stop() or not (self._ahead(ticket, True) or any(
                        units for t, units in self._held.items() if t > ticket)):
                    return False
                if self._changed is None:
                    self._changed = asyncio.Event()
                try:
                    await asyncio.wait_for(self._changed.wait(), 0.5)
                except asyncio.TimeoutError:
                    pass
        finally:
            del self._requests[ticket]
            self._notify()

    def _ahead(self, ticket: int, render: bool) -> int:
        ahead = sum(units for t, units in self._requests.items() if t < ticket)
        if render:
            ahead += sum(units for t, units in self._claims.items() if t < ticket)
        return ahead

    def _notify(self) -> None:
        if self._changed is not None:
            self._changed.set()
            self._changed = None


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
        self._live = live
        self._tickets = 0  # page reads started, in order
        self._ticket_by_url: dict[str, int] = {}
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

    def _retry_ends_in_time(self, last_status: int | None) -> bool:
        """In the fast regime (R-04), a refused call is repeated only when the wait before
        it (none on the clock after a 429, B-09) and a typical answer still end before the
        cut-off; a repeat that could only end past it would just hold the build there."""
        if not self._fast:
            return True
        wait = 0.0 if last_status == 429 else RETRY_WAIT_SECONDS
        return self.elapsed() + wait + self.median_answer() <= FAST_CUTOFF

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
            if sent:
                self.budget.answered(cost, charged=True)
            else:
                self.budget.settle(cost, charged=True)
            held = False

        def unsent() -> None:
            """A sent attempt cost nothing (refused, or never left WebRouter)."""
            nonlocal sent
            if sent:
                self.budget.withdrawn(cost)
                sent = False

        try:
            if self._method_down(method):
                raise CallFailed(f"{what}: {method[1]} refused throughout earlier", refused=True)
            server_errors = 0
            last_status: int | None = None
            for attempt in range(1 + retries):
                if attempt:
                    if not self._retry_ends_in_time(last_status):
                        break  # a repeat could not end before the cut-off: refused, as is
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
                        self.budget.sent(cost)
                        sent = True
                        try:
                            request = call()  # built here; nothing has gone yet
                        except Exception:
                            unsent()  # it never went: nothing outstanding or charged
                            raise
                        started = time.monotonic()
                        result = await asyncio.wait_for(
                            request, min(self._call_timeout + 5, self.remaining()))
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
                        unsent()
                        log.info("%s refused with %s (attempt %d)", what, status, attempt + 1)
                        last_status = status
                        server_errors += status >= 500
                        continue
                    unsent()
                    raise CallFailed(f"{what}: {exc}", refused=True) from exc
                except WebRouterError as exc:  # refused inside WebRouter: no request was sent
                    unsent()
                    raise CallFailed(f"{what}: {exc}", refused=True) from exc
                except (asyncio.TimeoutError, OSError) as exc:
                    self._fast = False
                    charge()
                    raise CallFailed(f"{what}: no answer", lost=True) from exc
                except asyncio.CancelledError:
                    if sent:
                        charge()  # once sent, it costs (spec §9); nothing stays outstanding
                    raise
                except Exception:  # unforeseen, once the request may have gone
                    if sent:
                        charge()  # sent: it may be billed, so it is counted (S2a)
                    raise
                self._timed(started)
                self._answered.add(method)
                charge()
                if success:
                    self._job.succeeded = True
                return result
            if server_errors:  # a 429 never takes a method down (ruling B-09)
                self._refused[method] = self._refused.get(method, 0) + 1
            raise CallFailed(f"{what}: refused", refused=True)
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
        # a hit whose URL has no host is not a usable page: skipped, at no charge (C-10)
        return [Hit(url=r.url, title=r.title or "", snippet=r.content or r.description or "",
                    provider=provider)
                for r in (response.results if response is not None else [])
                if usable_url(r.url)]

    def read_cost(self) -> int:
        """Units one page's browser text is expected to cost now."""
        return KERNEL_COST if self._kernel is not None and self._kernel.usable() else RENDER_COST

    async def read_page(self, url: str,
                        on_text: Callable[[str], None] | None = None) -> tuple[str | None, str]:
        """A page's browser text and the provider that served it. A kernel session is
        preferred whenever one can serve the page in time (ruling R3-1); otherwise, or when
        the session fails or its text does not look like a page's, a Nimble render. None
        when the page does not exist (an error status from kernel: no text, no version, no
        charge). Raises CallFailed when no reader answered. ``on_text`` sees the text as it
        arrives, before anything else can run (so a need it reveals is booked first)."""
        self._tickets += 1
        ticket = self._tickets  # read order: earlier reads are the higher-priority pages
        self._ticket_by_url.setdefault(url, ticket)
        try:
            text = await self._kernel_read(url, ticket)
            if text is _MISSING:
                return None, "kernel"
            if text is not None:
                if on_text is not None:
                    on_text(text)
                return text, "kernel"
            # A render, in the page's turn (N1): the kernel unit (given back as the kernel
            # read ended) and claim give way to a request for the render's whole cost, which
            # no lower-priority read can pass. Nothing is awaited between them, so no other
            # read takes the units meanwhile. A read whose queued kernel read gave its unit
            # up to an earlier need (C-07) asks here too: should units come free later, they
            # go to this page before any lower-priority page's render.
            self.budget.unclaim(ticket)
            if not await self.budget.reserve_render(RENDER_COST, ticket, self.out_of_time):
                raise CallFailed(f"render {url}: no budget left")
            text = await self.extract(url, render=True, reserved=True)
            if text and on_text is not None:
                on_text(text)
            return text, "nimble"
        finally:
            self.budget.unclaim(ticket)

    async def _kernel_read(self, url: str, ticket: int) -> Any:
        """The page's kernel text, ``_MISSING`` for a page that does not exist, or None to
        read it another way (also when, still queued, it gave its unit up to a higher-ranked
        page's need, C-07: it leaves the queue without loading).

        A free session (idle, or one that may be opened) is always used. With none free the
        read joins the queue only when its expected wait fits ``_queue_wait_limit``. Its
        unit is reserved before it waits or loads, and charged once a page was served; the
        2 further units a fallback render would need are claimed meanwhile (see Budget)."""
        pool = self._kernel
        if pool is None or not pool.usable() or self.out_of_time():
            return None
        if not pool.has_free_session() and (
                pool.expected_wait(self._kernel_load_time()) > self._queue_wait_limit()):
            return None
        if not self.budget.reserve(KERNEL_COST, ticket):
            return None
        self.budget.claim(ticket, RENDER_COST - KERNEL_COST)
        evicted = asyncio.Event()  # set when it gives its unit up while unsent (C-07)
        load = {"charged": False}
        try:
            value = await self._kernel_attempts(pool, url, load, ticket, evicted)
            return None if evicted.is_set() else value
        finally:
            # On every exit, cancellation included: whatever the read still holds goes
            # back, through the held record only (a unit taken back is not in it).
            self.budget.unqueue(ticket)
            self.budget.release(ticket)

    def _kernel_load_time(self) -> float:
        """How long one kernel load is expected to take: the pool's recent loads, or before
        any, this build's provider answers so far (0.5 s before any answer)."""
        assert self._kernel is not None
        return self._kernel.load_time(self.median_answer() or 0.5)

    def _queue_wait_limit(self) -> float:
        """Seconds a read with no free session may wait in the kernel queue (S3-KQ).

        Against Nimble's live endpoint, a bounded wait (``LIVE_QUEUE_WAIT``, and never past
        the engine's last call). Otherwise the wait must leave time to load the page, and
        for a render if the wait runs out (``RENDER_FALLBACK`` beyond this build's median
        answer time), before the fast regime's cut-off (R-04), whichever regime the build
        is in: a queue for kernel never makes such a build longer than the 10 s bound
        allows, even once a slow answer under load has ended the fast regime. Within that,
        waiting is preferred to a render, which costs three times as much."""
        last_call = self.remaining() - MIN_CALL_SECONDS
        if self._live:
            return min(LIVE_QUEUE_WAIT, last_call)
        left = min(FAST_CUTOFF - self.elapsed(), last_call)
        return left - RENDER_FALLBACK - self.median_answer() - self._kernel_load_time()

    async def _acquire_unless_evicted(self, pool: KernelPool, evicted: asyncio.Event,
                                      queued_at: float) -> Any:
        """A session, or ``_EVICTED`` when the read gave its unit up while it waited (any
        session handed over meanwhile goes back). Raises KernelUnavailable."""
        acquiring = asyncio.ensure_future(
            pool.acquire(max(0.0, self._queue_wait_limit()), queued_at))
        giving_up = asyncio.ensure_future(evicted.wait())

        def end_both() -> Any:
            """Stop both waits, without awaiting anything (so no cancellation can land in
            between); the session acquired, if any. A cancelled acquire gives back any
            session it is handed itself (KernelPool.acquire)."""
            giving_up.cancel()
            if not acquiring.done():
                acquiring.cancel()
                return None
            if acquiring.cancelled() or acquiring.exception() is not None:
                return None
            return acquiring.result()

        try:
            await asyncio.wait({acquiring, giving_up}, return_when=asyncio.FIRST_COMPLETED)
        except BaseException:  # cancelled: a session already handed over goes back
            handle = end_both()
            if handle is not None:
                pool.give_back(handle, healthy=True)
            raise
        handle = end_both()
        if evicted.is_set():  # its unit is gone already: whatever the wait came to, no load
            if handle is not None:
                pool.give_back(handle, healthy=True)
            return _EVICTED
        return acquiring.result()  # a session, or KernelUnavailable

    async def _kernel_attempts(self, pool: KernelPool, url: str, load: dict[str, bool],
                               ticket: int, evicted: asyncio.Event) -> Any:
        """Text, ``_MISSING``, ``_EVICTED`` or None; ``load["charged"]`` once a served load
        is charged."""
        queued_at = time.monotonic()  # a retry keeps the read's place among waiting reads
        for _ in range(MAX_SESSIONS + 1):  # past every stale session to a fresh one
            self.budget.queue(ticket, evicted)  # unsent again: its unit may be taken back
            try:
                handle = await self._acquire_unless_evicted(pool, evicted, queued_at)
            except KernelUnavailable as exc:
                log.info("%s: %s", url, exc)
                return None
            if handle is _EVICTED:
                return _EVICTED
            healthy, started = False, time.monotonic()
            try:
                if self.out_of_time():
                    healthy = True  # this build's limit, not the session's
                    return None
                async with self._slots:
                    if evicted.is_set():  # gave its unit up while waiting for a slot
                        healthy = True
                        return _EVICTED
                    self.budget.unqueue(ticket)  # sent from here: its unit stays (C-07)
                    self.budget.sent(KERNEL_COST)  # on disk before the load goes (H-13)
                    try:
                        status = await asyncio.wait_for(pool.goto(handle, url),
                                                        LOAD_TIMEOUT + 5)
                    except BaseException:
                        self.budget.withdrawn(KERNEL_COST)  # no page served: no charge
                        raise
                    if status is not None and status >= 400:
                        self.budget.withdrawn(KERNEL_COST)
                        healthy = True
                        if status in (404, 410):  # no such page: no text, version or charge
                            return _MISSING
                        return None  # refused or failing for kernel: try a render (N4)
                    self.budget.answered(KERNEL_COST, charged=True, ticket=ticket)  # served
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
                if not pool.rested(handle) or time.monotonic() - started > STALE_FAILURE_SECONDS:
                    # Only a session that sat idle can have gone stale, and then it fails at
                    # once; otherwise the page itself failed it: render now, in its turn.
                    return None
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

    async def original_text(self, url: str, ticket: int | None,
                            reserved: bool = False) -> str | None:
        """The served text of a page fetched only for its header (an original, stage 4;
        ruling H-03): the cheapest read, a plain Nimble extract (1 unit); when Nimble
        refuses throughout, Tavily's extract (2 units). Its units go ahead of the unsent
        reads ranked below ``ticket`` (the read of the page that needs it), which give
        theirs up if need be (C-07). None when a provider answered that there is no page;
        raises CallFailed when none could answer. With ``reserved`` its unit is booked already."""
        cost = EXTRACT_COST["nimble"]
        reserved = reserved or (ticket is not None and self.budget.reserve_ahead(cost, ticket))
        try:
            return await self.extract(url, reserved=reserved)
        except CallFailed as exc:
            if not self.tavily or not (exc.refused or exc.lost):
                raise
        cost = EXTRACT_COST["tavily"]
        reserved = ticket is not None and self.budget.reserve_ahead(cost, ticket)

        def call() -> Awaitable[Any]:
            return self._router.extract(url, provider="tavily", format="markdown",
                                        data_apis=False)

        response = await self._attempt(cost, call, f"extract {url} via tavily",
                                       ("tavily", "extract"), reserved=reserved)
        if response is None:
            return None
        for document in response.documents:
            return document.content or ""
        return None

    def ticket_of(self, url: str) -> int | None:
        """The ticket of this build's browser read of ``url``, if it started one."""
        return self._ticket_by_url.get(url)

    def expected_read_cost(self) -> int:
        """What reading one page is expected to cost now: kernel's unit when a session is
        free or the queue would serve it in time, else a render's 3 units."""
        pool = self._kernel
        if pool is None or not pool.usable():
            return RENDER_COST
        if pool.has_free_session() or (
                pool.expected_wait(self._kernel_load_time()) <= self._queue_wait_limit()):
            return KERNEL_COST
        return RENDER_COST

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
            if (name in fields and citation.url and usable_url(citation.url)
                    and citation.url not in urls):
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
