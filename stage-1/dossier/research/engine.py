"""The provider-backed research engine: what a build asks the web, in what order.

A build stops as soon as every field has a supporting excerpt, and otherwise climbs from
the cheapest reads to the dearest (costs from spec §9):

1. The one search whose query is exactly the domain (mandatory; lite, 1 unit). On a first
   build, at the same time, one lite search naming the company and every field's key
   word. On a refresh, then, a re-read of one cited URL per field the domain search left
   unsupported (ruling R-02b; at once with the search when the provider is slow).
2. One lite search naming the company and each still-unsupported field's phrases.
3. The full text (extract, 1 unit) of the best-ranked unread page for each such field.
4. One Nimble research run asking all six fields (25 units).
5. For fields still unsupported: further searches (by domain, by name, then phrase by
   phrase, each field stopping after two answered searches once a search adds no unread
   page), and the full text of every unread page any search returned, so that a field
   left unknown had its evidence read.

Only pages that a search of this build returned (and on a refresh, the URLs the last
ready build cited) and research claims are evidence (spec §4).
"""
from __future__ import annotations

import asyncio
import logging
import os
import time
from dataclasses import dataclass
from urllib.parse import urlsplit
from typing import Any

from dossier.research import FIELD_NAMES, BuildJob, ResearchResult
from dossier.research.evidence import Evidence
from dossier.research.gateway import BUDGET_UNITS, EXTRACT_COST, SEARCH_COST, CallFailed
from dossier.research.gateway import Gateway, Hit
from dossier.research.pages import all_sentences, full_text_sentences, snippet_sentences
from dossier.research.support import STATEMENT_PHRASES, Company, collapse, supported_value

log = logging.getLogger("dossier.research")

# Words added to the company's domain to aim a search at one field, and the single most
# telling word per field for one search aimed at several.
FIELD_QUERY_TERMS: dict[str, str] = {
    "legal_name": "registered legal name entity",
    "hq_city": "headquartered headquarters based office",
    "ceo": "chief executive officer CEO",
    "founded_year": "founded established incorporated founding",
    "headcount_range": "employees employs staff headcount workforce people",
    "funding_total": "raised funding investment invested",
}
FIELD_KEYWORD: dict[str, str] = {
    "legal_name": "registered", "hq_city": "headquartered", "ceo": "CEO",
    "founded_year": "founded", "headcount_range": "employees", "funding_total": "raised",
}
assert set(FIELD_QUERY_TERMS) == set(STATEMENT_PHRASES) == set(FIELD_KEYWORD)


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Strategy knobs, read from the environment; the defaults are the measured best."""
    combined_search: bool = True     # step 2: one search aimed at all missing fields
    field_searches: bool = True      # step 3: one search aimed at each missing field
    extract_per_field: int = 1       # step 4: pages read per missing field
    call_timeout: float = 40.0       # per provider request (A-09: at least 30 s)
    build_seconds: float = 270.0     # the engine's own end (A-09: < 300 s; at least 150 s,
                                     # so calls may start for the first 120 s)
    short_snippet_is_whole: bool = False  # a snippet shorter than 300 chars is all prose
    tavily_fallback: bool = True     # domain search via Tavily if Nimble cannot answer
    max_citations: int = 1           # excerpts cited per field
    merged_field_search: bool = False  # step 2 as one search for all missing fields
    reread_after_search: bool = True   # refresh: re-read cited URLs only for fields the
                                       # domain search leaves unsupported
    widen_until_dry: bool = True     # phrase-by-phrase widening of a field stops at an
                                     # answered search that adds no unread page

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            combined_search=os.environ.get("DOSSIER_COMBINED_SEARCH", "1") != "0",
            field_searches=os.environ.get("DOSSIER_FIELD_SEARCHES", "1") != "0",
            extract_per_field=int(_env_float("DOSSIER_EXTRACT_PER_FIELD", 1)),
            call_timeout=max(30.0, _env_float("DOSSIER_CALL_TIMEOUT", 40.0)),
            build_seconds=min(280.0, max(150.0, _env_float("DOSSIER_BUILD_SECONDS", 270.0))),
            short_snippet_is_whole=os.environ.get("DOSSIER_SHORT_SNIPPET_IS_WHOLE") == "1",
            tavily_fallback=os.environ.get("DOSSIER_TAVILY_FALLBACK", "1") != "0",
            max_citations=int(_env_float("DOSSIER_MAX_CITATIONS", 1)),
            merged_field_search=os.environ.get("DOSSIER_MERGED_FIELD_SEARCH") == "1",
            reread_after_search=os.environ.get("DOSSIER_REREAD_AFTER_SEARCH", "1") != "0",
            widen_until_dry=os.environ.get("DOSSIER_WIDEN_UNTIL_DRY", "1") != "0",
        )


SNIPPET_LENGTH = 300  # a lite snippet shows at most this much prose
SLOW_AFTER_SECONDS = 3.0  # a build this far in before widening has slow providers
FAST_ANSWER_SECONDS = 0.5  # a search answered this quickly comes from a fast provider
MIN_DRY_ANSWERS = 2  # answered phrase searches per field before one that adds no page
                     # may end that field's widening


class _Build:
    """The state of one build's research."""

    def __init__(self, gateway: Gateway, job: BuildJob, settings: Settings) -> None:
        self.gw = gateway
        self.job = job
        self.settings = settings
        self.company = Company(job.domain)
        self.evidence = Evidence(self.company, settings.max_citations)
        self.hits: dict[str, Hit] = {}       # every URL a search returned, first hit kept
        self.ranking: dict[str, list[str]] = {}  # query -> result URLs, best first
        self.read: set[str] = set()          # URLs whose full text was asked for
        self.texts: dict[str, list[str]] = {}  # URL -> every sentence of its full text, held
        self.claims: list[Any] = []          # research claims received
        self.queries: set[str] = set()
        self.started = time.monotonic()

    def _publish(self) -> None:
        self.job.fields = self.evidence.findings()

    # Steps

    async def run(self) -> None:
        await self._first_reads()
        if self.settings.field_searches and self.evidence.missing():
            await self._field_searches(self.evidence.missing())
        if self.evidence.missing():
            await self._read(self._best_unread(self.evidence.missing()))
        if self.evidence.missing():
            await self._research()
        await self._widen()

    async def _first_reads(self) -> None:
        """The domain search, at once with what is nearly always needed next: on a first
        build one search aimed at every field (a domain search's top ten has never held
        all the company's evidence), on a refresh a re-read of the URLs the last ready
        build cited (ruling R-02)."""
        if self.job.previous:
            await self._refresh_reads()
            return
        tasks = [self._domain_search()]
        if self.settings.combined_search:
            tasks.append(self._search(self._combined_query(list(FIELD_NAMES))))
        await asyncio.gather(*tasks)

    async def _refresh_reads(self) -> None:
        """The domain search and the re-read of what the last ready build cited (R-02).
        The re-read waits for the search, to skip fields its snippets already support,
        unless the provider is slow to answer: then both run at once to keep the build
        inside its time."""
        search = asyncio.ensure_future(self._domain_search())
        if self.settings.reread_after_search:
            try:
                done, _ = await asyncio.wait({search}, timeout=FAST_ANSWER_SECONDS)
            except asyncio.CancelledError:
                search.cancel()  # asyncio.wait does not cancel what it waits on (A-22)
                await asyncio.gather(search, return_exceptions=True)
                raise
            if done:
                await search
                if self.evidence.missing():
                    await self._read(self._cited(self.evidence.missing()))
                return
        await asyncio.gather(search, self._read(self._cited(list(FIELD_NAMES))))

    def _cited(self, fields: list[str]) -> list[str]:
        """One URL per field that the last ready build cited for it, preferring URLs
        cited for several fields, so a refresh re-reads as few pages as it can."""
        cited = {name: [c.url for c in f.citations] for name, f in self.job.previous.items()}
        shared: dict[str, int] = {}
        for urls in cited.values():
            for url in set(urls):
                shared[url] = shared.get(url, 0) + 1
        return sorted({min(cited[name], key=lambda u: (-shared[u], u))
                       for name in fields if cited.get(name)})

    async def _domain_search(self) -> None:
        """The build's one successful search whose query is exactly the domain."""
        if await self._search(self.company.domain, retry_lost=True):
            return
        if self.gw.tavily and self.settings.tavily_fallback:
            await self._search(self.company.domain, provider="tavily", retry_lost=True)

    async def _search(self, query: str, provider: str = "nimble",
                      retry_lost: bool = False) -> bool:
        if query in self.queries:
            return True
        attempts = 3 if retry_lost else 1
        for _ in range(attempts):
            try:
                hits = await self.gw.search(query, provider=provider)
            except CallFailed as exc:
                log.info("%s: %s", self.company.domain, exc)
                if not exc.lost:
                    return False
                continue  # no answer arrived (ruling A-07): it may be tried again
            self.queries.add(query)
            self.ranking[query] = [h.url for h in hits]
            for hit in hits:
                self.hits.setdefault(hit.url, hit)
                self.evidence.add_snippet(hit.url, hit.provider, self._snippet(hit))
            self._publish()
            return True
        return False

    def _snippet(self, hit: Hit) -> list[str]:
        if self._complete_in_snippet(hit.url):
            return full_text_sentences(hit.snippet)
        return snippet_sentences(hit.snippet)

    def _complete_in_snippet(self, url: str) -> bool:
        """Whether the snippet is known to be the whole prose (only with the mock-rule
        knob: a lite snippet shorter than its maximum length)."""
        return self.settings.short_snippet_is_whole and len(self.hits[url].snippet) < SNIPPET_LENGTH

    def _aimed_query(self, field: str) -> str:
        return f"{self.company.domain} {FIELD_QUERY_TERMS[field]}"

    def _combined_query(self, fields: list[str]) -> str:
        return " ".join([self.company.domain, *(FIELD_KEYWORD[f] for f in fields)])

    def _widening_queries(self, round_: int, field: str) -> list[str]:
        """Further queries naming the company, each round reaching pages the earlier ones
        may have ranked below the top ten: the field aimed at by domain, then by name, then
        by name and one statement phrase at a time."""
        name = self.company.name.title()
        if round_ == 0:
            return [self._aimed_query(field)]
        if round_ == 1:
            return [f"{name} {FIELD_QUERY_TERMS[field]}"]
        return [f"{name} {phrase}" for phrase in STATEMENT_PHRASES[field]]

    async def _searches(self, queries: list[str]) -> list[str]:
        """Run the queries not run yet, as many as the budget allows; the ones answered."""
        chosen: list[str] = []
        for query in queries:
            if query not in self.queries and query not in chosen and self.gw.budget.can_afford(
                    SEARCH_COST[("nimble", "lite")] * (len(chosen) + 1)):
                chosen.append(query)
        answered = await asyncio.gather(*(self._search(q) for q in chosen))
        return [q for q, ok in zip(chosen, answered) if ok]

    async def _field_searches(self, fields: list[str]) -> list[str]:
        """One search aimed at each field, or one aimed at them all."""
        if self.settings.merged_field_search and len(fields) > 1:
            merged = " ".join([self.company.domain, *(FIELD_QUERY_TERMS[f] for f in fields)])
            return await self._searches([merged])
        return await self._searches([self._aimed_query(f) for f in fields])

    def _unread(self) -> list[str]:
        """Result URLs not read in full yet, in order of their best rank in any search."""
        best: dict[str, tuple[int, int]] = {}
        for order, urls in enumerate(self.ranking.values()):
            for rank, url in enumerate(urls):
                if url in self.read or self._complete_in_snippet(url):
                    continue
                key = (rank, order)
                if url not in best or key < best[url]:
                    best[url] = key
        return sorted(best, key=best.__getitem__)

    def _best_unread(self, missing: list[str]) -> list[str]:
        """Up to ``extract_per_field`` unread pages per missing field, best ranked first in
        the search aimed at that field, else in any search."""
        unread = self._unread()
        chosen: list[str] = []
        for field in missing:
            query = self._aimed_query(field)
            ranking = self.ranking.get(query, [])
            picks = [u for u in ranking if u in unread and u not in chosen]
            picks += [u for u in unread if u not in chosen and u not in picks]
            chosen.extend(picks[:self.settings.extract_per_field])
        return chosen

    async def _read(self, urls: list[str]) -> None:
        urls = [u for u in urls if u not in self.read]
        self.read.update(urls)
        await asyncio.gather(*(self._read_one(url) for url in urls))
        self._publish()

    async def _read_one(self, url: str) -> None:
        try:
            text = await self.gw.extract(url)
        except CallFailed as exc:
            log.info("%s: %s", self.company.domain, exc)
            self.read.discard(url)  # not read: a later step may try again
            return
        if text is not None and text.strip():
            self.texts[url] = all_sentences(text)
            # The whole page replaces what its snippet suggested, and shows whether a
            # research claim citing it quoted only part of a sentence (A-02).
            self.evidence.replace_page(url, "nimble", full_text_sentences(text))
            for claim in self.claims:
                if claim.url == url and self._cut_from_unsupporting(claim):
                    self.evidence.drop(claim.field, url, collapse(claim.excerpt))
            self._publish()

    async def _research(self) -> None:
        query = (f"Company profile of {self.company.domain}: registered legal name, "
                 "headquarters city, chief executive officer, founding year, employee "
                 "headcount and total equity funding raised in US dollars.")
        try:
            claims = await self.gw.research(query, FIELD_NAMES)
        except CallFailed as exc:
            log.info("%s: %s", self.company.domain, exc)
            return
        self.claims.extend(claims)
        for claim in claims:
            if self._cut_from_unsupporting(claim):
                continue
            self.evidence.add_claim(claim.field, claim.value, claim.url, claim.excerpt)
        self._publish()

    def _cut_from_unsupporting(self, claim: Any) -> bool:
        """Ruling A-02: a claim whose excerpt the held full page shows to be only part of
        a sentence that does not support the claimed value."""
        excerpt = collapse(claim.excerpt)
        for sentence in self.texts.get(claim.url, []):
            if excerpt != sentence and excerpt in sentence:
                return supported_value(sentence, claim.field, self.company) != \
                    supported_value(excerpt, claim.field, self.company)
        return False

    async def _widen(self) -> None:
        """For fields still unsupported: search further (cheap), then read every page about
        the company that a search returned and is not read yet (an unknown field must have
        had all of them read), then search once more phrase by phrase and read what that
        adds."""
        # With slow providers, the rounds run together to stay inside the build's time.
        rounds = [(0, 1, 2)] if self._started_slow() else [(0,), (1,), (2,)]
        for index, group in enumerate(rounds):
            missing = self.evidence.missing()
            if not missing:
                return
            if group == (2,) and self.settings.widen_until_dry:
                await asyncio.gather(*(self._phrase_searches(f) for f in missing))
            else:
                await self._searches([q for r in group for f in missing
                                      for q in self._widening_queries(r, f)])
            if self.evidence.missing() and index >= len(rounds) - 2:
                await self._read_all_unread()

    async def _phrase_searches(self, field: str) -> None:
        """The field's phrase-by-phrase searches, one at a time, stopping for this field
        once it is supported or, after at least ``MIN_DRY_ANSWERS`` answered searches, at
        an answered search that returns no unread page. When the build turns slow, the
        rest run at once."""
        queries = self._widening_queries(2, field)
        answered = 0
        for index, query in enumerate(queries):
            if field not in self.evidence.missing():
                return
            if self._started_slow():
                await self._searches(queries[index:])
                return
            before = set(self._unread())
            if not await self._searches([query]):
                continue  # refused, lost or not affordable: it proves nothing
            answered += 1
            if answered >= MIN_DRY_ANSWERS and not set(self._unread()) - before:
                return

    def _started_slow(self) -> bool:
        return time.monotonic() - self.started > SLOW_AFTER_SECONDS

    async def _read_all_unread(self) -> None:
        """Every unread page a search returned (each search named the company, so each is
        evidence), the likeliest ones about the company first, as the budget allows."""
        budget = self.gw.budget
        room = (BUDGET_UNITS - budget.spent - budget.reserved) // EXTRACT_COST["nimble"]
        unread = sorted(self._unread(), key=lambda u: not self._about_company(u))
        await self._read(unread[:max(0, room)])

    def _about_company(self, url: str) -> bool:
        """Whether a search naming the company's domain returned the page (the provider
        ranks the company's own pages first for such a search), or its snippet names the
        company."""
        if any(url in urls for query, urls in self.ranking.items()
               if self.company.domain in query.split()):
            return True
        return bool(self.company.name_or_domain.search(self.hits[url].snippet))


def _live_endpoint() -> bool:
    """Nimble's live endpoint: NIMBLE_BASE_URL unset, or on host sdk.nimbleway.com."""
    base = os.environ.get("NIMBLE_BASE_URL")
    return not base or urlsplit(base).hostname == "sdk.nimbleway.com"


class WebEngine:
    """Researches companies through WebRouter (``web_router``), in this process.

    The router is built on first use, so the service starts (and answers /health) without
    provider credentials."""

    def __init__(self, settings: Settings | None = None) -> None:
        self._settings = settings or Settings.from_env()
        self._router: Any = None
        self._tavily = bool(os.environ.get("TAVILY_API_KEY"))

    def _get_router(self) -> Any:
        if self._router is None:
            from web_router import AsyncWebRouter

            # An empty NIMBLE_BASE_URL counts as set for the SDK and breaks every call;
            # unset, the SDK uses Nimble's live endpoint.
            if os.environ.get("NIMBLE_BASE_URL") == "":
                del os.environ["NIMBLE_BASE_URL"]
            config: dict[str, dict[str, Any]] = {
                # No SDK retries: every attempt is priced by the gateway (spec §9).
                "nimble": {"max_retries": 0, "timeout": self._settings.call_timeout}}
            if self._tavily:
                tavily: dict[str, Any] = {"timeout": self._settings.call_timeout}
                if os.environ.get("TAVILY_BASE_URL"):
                    tavily["api_base_url"] = os.environ["TAVILY_BASE_URL"]
                config["tavily"] = tavily
            self._router = AsyncWebRouter("nimble", provider_config=config,
                                          timeout_cooldown=False)
        return self._router

    async def research(self, job: BuildJob) -> ResearchResult:
        deadline = time.monotonic() + self._settings.build_seconds
        try:
            router = self._get_router()
        except Exception:  # noqa: BLE001 - e.g. no credential: no call can be made
            log.exception("cannot build the WebRouter client")
            return job.result()
        gateway = Gateway(router, job, deadline, self._settings.call_timeout, self._tavily,
                          live=_live_endpoint())
        build = _Build(gateway, job, self._settings)
        try:
            await asyncio.wait_for(build.run(), max(1.0, gateway.remaining()))
        except asyncio.TimeoutError:
            log.warning("%s: research stopped at the build deadline", job.domain)
        return job.result()
