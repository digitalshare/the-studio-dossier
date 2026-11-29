"""Kernel browser sessions shared by every build: the cheaper reader of a page's browser text
(1 unit a page against 3 for a Nimble render; stage-2 ruling B-10).

At most ``MAX_SESSIONS`` sessions are open across the whole service (stage 2, browser
vendors). Each loads one page at a time; a read waits for a free session, or opens one
while fewer are open. The gateway falls back to a Nimble render when the pool can't serve
a read: kernel is not configured, an open was refused (the pool then rests for
``OPEN_COOLDOWN``), a session died, the text does not look like a page's text, or no
session is free and the expected wait for one does not fit the gateway's queue limit. A
free session is always used. A burst of builds therefore queues for
kernel as long as kernel can serve it in time, and only the reads it could not serve in
time go to render (S3-KQ).
"""
from __future__ import annotations

import asyncio
import logging
import math
import os
import time
import weakref
from collections import deque
from typing import Any

log = logging.getLogger("dossier.research")

KERNEL_COST = 1          # units per page loaded in a session (opening a session is free)
MAX_SESSIONS = 4         # sessions open at once, across all builds
OPEN_COOLDOWN = 30.0     # after a refused open, the pool is not used for this long
BUSY_COOLDOWN = 1.1      # after an open answered 429 (sessions busy), only this long
IDLE_RELEASE = 20.0      # a session idle this long is released
LOAD_TIMEOUT = 15.0      # seconds for one page's load and read


def kernel_configured() -> bool:
    """Kernel is used only when the deployment names it (KERNEL_* variables)."""
    return bool(os.environ.get("KERNEL_API_KEY") or os.environ.get("KERNEL_BASE_URL"))


class KernelUnavailable(Exception):
    """The pool cannot serve this read; the caller reads the page another way."""


class KernelPool:
    """The service's kernel sessions. Created on the serving event loop, used only from it."""

    def __init__(self, router: Any) -> None:
        self._router = router
        self._idle: list[Any] = []
        self._open = 0
        self._waiters: deque[asyncio.Future[Any]] = deque()
        self._rest_until = 0.0
        self._no_open_until = 0.0  # after a 429 on open: use open sessions, open none (N2)
        self._load_times: deque[float] = deque(maxlen=50)
        self._last_used: dict[int, float] = {}
        self._queued_at: weakref.WeakKeyDictionary[asyncio.Future[Any], float] = \
            weakref.WeakKeyDictionary()  # when each waiting read first asked for a session
        self._from_idle: set[int] = set()  # sessions handed out after resting idle

    def usable(self) -> bool:
        return time.monotonic() >= self._rest_until

    def has_free_session(self) -> bool:
        """An idle session, or room to open one now."""
        return bool(self._idle) or self._can_open()

    def load_time(self, unmeasured: float) -> float:
        """The median time of the pool's recent loads; ``unmeasured`` before any."""
        if not self._load_times:
            return unmeasured
        return sorted(self._load_times)[len(self._load_times) // 2]

    def expected_wait(self, load_time: float) -> float:
        """Seconds a new read would expect to wait for a session: the reads already waiting
        go first, ``MAX_SESSIONS`` at a time, each taking ``load_time``."""
        if self._idle or self._can_open():
            return 0.0
        return math.ceil((len(self._waiters) + 1) / MAX_SESSIONS) * load_time

    async def acquire(self, wait_limit: float, queued_at: float | None = None) -> Any:
        """A session for one load: an idle one, a newly opened one while fewer than
        ``MAX_SESSIONS`` are open, or the next one given back, waiting at most
        ``wait_limit`` seconds. Waiting reads are served in the order they first asked
        (``queued_at``), so a read trying again after a failed session keeps its place. The
        caller must hand it back with ``give_back`` on every exit. Cancellation never loses
        a session: one handed over meanwhile goes back."""
        now = time.monotonic()
        deadline, queued_at = now + wait_limit, now if queued_at is None else queued_at
        while True:
            if not self.usable():
                raise KernelUnavailable("kernel is resting after a refused open")
            if self._idle:
                handle = self._idle.pop()
                self._from_idle.add(id(handle))
                return handle
            if self._can_open():
                self._open += 1
                try:
                    return await self._router.open_browser("kernel")
                except asyncio.CancelledError:
                    self._open -= 1
                    self._wake_one(None)
                    raise
                except Exception as exc:  # noqa: BLE001 - any refusal: read another way
                    self._open -= 1
                    self._refused(exc)
                    raise KernelUnavailable(f"kernel open refused: {exc}") from exc
            left = deadline - time.monotonic()
            if left <= 0:
                raise KernelUnavailable("no kernel session free in time")
            waiter = asyncio.get_running_loop().create_future()
            self._queued_at[waiter] = queued_at
            later = [i for i, w in enumerate(self._waiters)
                     if self._queued_at.get(w, 0.0) > queued_at]
            self._waiters.insert(later[0] if later else len(self._waiters), waiter)
            try:
                await asyncio.wait({waiter}, timeout=left)
            except asyncio.CancelledError:
                self._abandon(waiter)
                raise
            if not waiter.done():
                self._abandon(waiter)
                raise KernelUnavailable("no kernel session free in time")
            if waiter in self._waiters:
                self._waiters.remove(waiter)
            handle = waiter.result()
            if handle is not None:
                return handle
            # None: a session ended; loop to open a new one or wait again

    def _abandon(self, waiter: asyncio.Future[Any]) -> None:
        """A waiter gives up (cancelled or out of time): a session already handed to it goes
        back to the pool."""
        if waiter in self._waiters:
            self._waiters.remove(waiter)
        if waiter.done() and not waiter.cancelled():
            handle = waiter.result()
            if handle is not None:
                self.give_back(handle, healthy=True)
            else:
                self._wake_one(None)
        else:
            waiter.cancel()

    def _can_open(self) -> bool:
        return self._open < MAX_SESSIONS and time.monotonic() >= self._no_open_until

    def _refused(self, exc: Exception) -> None:
        """An open was refused. With other sessions open the pool goes on serving with
        those, opening no new one for a moment after a 429 (a repeat that soon is refused
        again); with none open, it rests (briefly when the vendor only said it is busy)."""
        busy = getattr(exc, "status_code", None) == 429 or "429" in str(exc)
        if self._open > 0:
            if busy:
                self._no_open_until = time.monotonic() + BUSY_COOLDOWN
                # Waiters re-check when the pause ends: a session that ended meanwhile
                # left room to open one, which nothing else would tell them.
                asyncio.get_running_loop().call_later(BUSY_COOLDOWN, self._pause_ended)
            return
        self._rest_until = time.monotonic() + (BUSY_COOLDOWN if busy else OPEN_COOLDOWN)
        self._wake_all()

    def _pause_ended(self) -> None:
        for _ in range(max(0, MAX_SESSIONS - self._open)):
            self._wake_one(None)

    def rested(self, handle: Any) -> bool:
        """Whether ``handle`` sat idle before this load (so it may have gone stale)."""
        return id(handle) in self._from_idle

    def give_back(self, handle: Any, healthy: bool, took: float | None = None) -> None:
        """Return a session after one load; an unhealthy one is released and not reused."""
        self._from_idle.discard(id(handle))
        if took is not None:
            self._load_times.append(took)
        if not healthy:
            self._last_used.pop(id(handle), None)
            asyncio.ensure_future(self._retire(handle))
            return
        while self._waiters:
            waiter = self._waiters.popleft()
            if not waiter.done():
                waiter.set_result(handle)
                return
        self._idle.append(handle)
        now = time.monotonic()
        self._last_used[id(handle)] = now
        asyncio.get_running_loop().call_later(IDLE_RELEASE, self._expire, handle, now)

    async def goto(self, handle: Any, url: str) -> int | None:
        """Load ``url``; the HTTP status of its response (None when there was none)."""
        state = await handle.goto(url, timeout=LOAD_TIMEOUT)
        return state.status_code

    async def read(self, handle: Any) -> str:
        """The loaded page's browser text."""
        document = await handle.read(format="text", timeout=LOAD_TIMEOUT)
        return document.content or ""

    def _expire(self, handle: Any, used: float) -> None:
        if handle in self._idle and self._last_used.get(id(handle)) == used:
            self._idle.remove(handle)
            self._last_used.pop(id(handle), None)
            asyncio.ensure_future(self._retire(handle))

    async def _retire(self, handle: Any) -> None:
        """Release a session, and only then free its place: the vendor counts a session
        until its release arrives, so opening a replacement earlier could be refused."""
        try:
            await self._release(handle)
        finally:
            self._open -= 1
            self._wake_one(None)

    def _wake_one(self, value: Any) -> None:
        while self._waiters:
            waiter = self._waiters.popleft()
            if not waiter.done():
                waiter.set_result(value)
                return

    def _wake_all(self) -> None:
        while self._waiters:
            waiter = self._waiters.popleft()
            if not waiter.done():
                waiter.set_result(None)

    @staticmethod
    async def _release(handle: Any) -> None:
        try:
            await handle.release()
        except Exception:  # noqa: BLE001 - a session that is already gone needs no release
            log.debug("kernel session release failed", exc_info=True)
