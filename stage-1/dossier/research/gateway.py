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

log = logging.getLogger("dossier.research")

T = TypeVar("T")

SEARCH_COST = {("nimble", "lite"): 1, ("nimble", "fast"): 5, ("nimble", "deep"): 15,
               ("tavily", "lite"): 8, ("tavily", "fast"): 16, ("tavily", "deep"): 16}
EXTRACT_COST = {"nimble": 1, "tavily": 2}
RESEARCH_COST = 25
BUDGET_UNITS = 80

REFUSED_RETRIES = 2        # further attempts after a 429/5xx refusal
RETRY_WAIT_SECONDS = 1.1   # a repeat within 1 s of a 429 is refused again


class CallFailed(Exception):
    """The call produced no answer: refused, unanswered, out of budget or out of time.
    ``lost`` is True when no answer arrived (timeout, connection), so trying the same call
    again may succeed."""

    def __init__(self, message: str, lost: bool = False) -> None:
        super().__init__(message)
        self.lost = lost


@dataclass(frozen=True)
class Hit:
    """One lite search result: its URL and the snippet served for it."""
    url: str
    snippet: str
    provider: str


@dataclass(frozen=True)
class Claim:
    """One research claim: a field's claimed value and an excerpt cited for it."""
    field: str
    value: Any
    url: str
    excerpt: str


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
                 tavily: bool) -> None:
        self._router = router
        self._job = job
        self.budget = Budget(job)
        self._deadline = deadline
        self._call_timeout = call_timeout
        self.tavily = tavily
        self._down: set[tuple[str, str]] = set()

    def remaining(self) -> float:
        return self._deadline - time.monotonic()

    async def _attempt(self, cost: int, call: Callable[[], Awaitable[T]], what: str,
                       method: tuple[str, str], retries: int = REFUSED_RETRIES) -> T | None:
        """Run ``call`` with its cost reserved; None for an extract with no page. A method
        whose call is refused on every attempt is not tried again in this build."""
        if method in self._down:
            raise CallFailed(f"{what}: refused earlier")
        for attempt in range(1 + retries):
            if attempt:
                if self.remaining() < RETRY_WAIT_SECONDS + 1:
                    break
                await asyncio.sleep(RETRY_WAIT_SECONDS)
            if self.remaining() <= 1 or not self.budget.reserve(cost):
                raise CallFailed(f"{what}: no budget or time left")
            charged = True
            try:
                result = await asyncio.wait_for(
                    call(), min(self._call_timeout + 5, max(self.remaining(), 1)))
            except ExtractFailedError:
                self.budget.settle(cost, charged=True)
                return None  # answered with no page: charged, not a success
            except ProviderError as exc:
                status = exc.status_code
                charged = status is None  # no answer arrived: timeout or connection
                self.budget.settle(cost, charged)
                if status is not None and (status == 429 or status >= 500):
                    log.info("%s refused with %s (attempt %d)", what, status, attempt + 1)
                    continue
                raise CallFailed(f"{what}: {exc}", lost=status is None) from exc
            except WebRouterError as exc:  # refused inside WebRouter: no request was sent
                self.budget.settle(cost, charged=False)
                raise CallFailed(f"{what}: {exc}") from exc
            except (asyncio.TimeoutError, OSError) as exc:
                self.budget.settle(cost, charged=True)
                raise CallFailed(f"{what}: no answer", lost=True) from exc
            except asyncio.CancelledError:
                self.budget.settle(cost, charged=True)
                raise
            self.budget.settle(cost, charged=True)
            self._job.succeeded = True
            return result
        self._down.add(method)
        raise CallFailed(f"{what}: refused")

    async def search(self, query: str, provider: str = "nimble",
                     retries: int = REFUSED_RETRIES) -> list[Hit]:
        """A lite search (title, URL and snippet): the cheapest search of each provider."""
        def call() -> Awaitable[Any]:
            return self._router.search(query, provider=provider, search_depth="lite",
                                       max_results=10, data_apis=False)

        response = await self._attempt(SEARCH_COST[(provider, "lite")], call,
                                       f"search {query!r} via {provider}",
                                       (provider, "search"), retries)
        return [Hit(url=r.url, snippet=r.content or r.description or "", provider=provider)
                for r in (response.results if response is not None else [])]

    async def extract(self, url: str, provider: str = "nimble") -> str | None:
        """The whole served text of ``url``, or None when the provider has no page."""
        def call() -> Awaitable[Any]:
            return self._router.extract(url, provider=provider, data_apis=False)

        response = await self._attempt(EXTRACT_COST[provider], call, f"extract {url}",
                                       (provider, "extract"))
        if response is None:
            return None
        for document in response.documents:
            return document.content or ""
        return None

    async def research(self, query: str, fields: tuple[str, ...]) -> list[Claim]:
        schema = {"type": "object",
                  "properties": {name: {"type": ["string", "integer", "null"]}
                                 for name in fields}}

        def call() -> Awaitable[Any]:
            return self._router.research(query, provider="nimble", output_schema=schema,
                                         timeout=None)

        response = await self._attempt(RESEARCH_COST, call, f"research {query!r}",
                                       ("nimble", "research"))
        structured = response.structured or {} if response is not None else {}
        claims = []
        for citation in response.citations if response is not None else []:
            name = (citation.field or "").removeprefix("$.")
            if name not in fields or structured.get(name) is None:
                continue
            excerpts = list((citation.extra or {}).get("excerpts") or [])
            if citation.snippet and citation.snippet not in excerpts:
                excerpts.append(citation.snippet)
            claims.extend(Claim(field=name, value=structured[name], url=citation.url,
                                excerpt=excerpt) for excerpt in excerpts)
        return claims
