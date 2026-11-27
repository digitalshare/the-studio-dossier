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
import re
import time
from dataclasses import dataclass
from urllib.parse import urlsplit
from typing import Any

from dossier.research import FIELD_NAMES, BuildJob, ResearchResult
from dossier.research.evidence import Evidence
from dossier.research.gateway import BUDGET_UNITS, EXTRACT_COST, SEARCH_COST, CallFailed
from dossier.research.gateway import PROVIDER_SLOTS, Gateway, Hit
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
    max_blind_reads: int = 3         # ruling R-05: reads per build of pages that do not
                                     # name the company; negative reads them all (R-05 off)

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
            max_blind_reads=int(_env_float("DOSSIER_MAX_BLIND_READS", 3)),
        )


SNIPPET_LENGTH = 300  # a lite snippet shows at most this much prose
SLOW_ANSWER = 0.5  # a build whose calls take longer than this (median) has slow providers
BATCH_AFTER_SECONDS = 3.0  # a build this old runs a field's remaining phrases at once
FAST_ANSWER_SECONDS = 0.5  # a search answered this quickly comes from a fast provider
READ_RESERVE_UNITS = 10  # a slow build's phrase searches leave this much for reading
                         # the pages they return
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
        self.blind_reads = 0                 # reads of pages that do not name the company
        words = [re.escape(w) for w in self.company.name.split()]
        self._url_name = re.compile(r"(?<![a-z0-9])" + r"(?:-|_|\+|%20)".join(words)
                                    + r"(?![a-z0-9])", re.IGNORECASE)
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
        if self.evidence.missing():  # ruling R-06: only after the cheap steps, in every regime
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

    async def _searches(self, queries: list[str], keep: int = 0) -> list[str]:
        """Run the queries not run yet, as many as the budget allows while ``keep`` units
        stay free for reading what they return; the ones answered."""
        chosen: list[str] = []
        for query in queries:
            if query not in self.queries and query not in chosen and self.gw.budget.can_afford(
                    SEARCH_COST[("nimble", "lite")] * (len(chosen) + 1) + keep):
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
        unread = [u for u in self._unread() if self._may_read_early(u)]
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
        sentences = self.texts.get(claim.url, [])
        if excerpt in sentences:
            return False  # a whole sentence of the page
        for sentence in sentences:
            if excerpt in sentence:
                return supported_value(sentence, claim.field, self.company) != \
                    supported_value(excerpt, claim.field, self.company)
        return False

    async def _widen(self) -> None:
        """For fields still unsupported: search further (cheap) and read every unread page
        that names the company, then search phrase by phrase and read what that adds; only
        then, up to ``max_blind_reads`` pages that do not name it (ruling R-05). A slow build
        merges steps to stay inside its time, but still reads the pages it holds before it
        spends on phrase searches (R2)."""
        missing = self.evidence.missing
        if self._started_slow():
            # Slow providers: the widening searches run in at most two steps, each beside a
            # read of the pages already held (which reserves its units first, and the
            # searches leave some for reading their own results). Step one: the first
            # MIN_DRY_ANSWERS phrases of every missing field (placed first), then the
            # by-domain and by-name searches. Step two, field by field: phrases to make up
            # MIN_DRY_ANSWERS answered ones, and the rest of a field's phrases if its
            # searches turned up new pages naming the company. Then the blind reads.
            if missing():
                before = set(self._unread_counted())
                fields = missing()
                # Every field's first phrases are owed whatever the read reserve.
                await asyncio.gather(
                    self._read_signalled(),
                    self._searches([q for f in fields
                                    for q in self._widening_queries(2, f)[:MIN_DRY_ANSWERS]]),
                    self._searches([q for f in fields for r in (0, 1)
                                    for q in self._widening_queries(r, f)],
                                   keep=READ_RESERVE_UNITS))
                owed, extra = [], []
                for f in missing():
                    due = self._phrases_still_due(f, before)
                    owed += [q for q in due if q in self._owed_phrases(f)]
                    extra += [q for q in due if q not in self._owed_phrases(f)]
                if missing() and (owed or extra):
                    await asyncio.gather(self._read_signalled(), self._searches(owed),
                                         self._searches(extra, keep=READ_RESERVE_UNITS))
            if missing():
                await self._read_signalled(blind=True)
            return
        for round_ in (0, 1):
            if not missing():
                return
            await self._searches([q for f in missing() for q in self._widening_queries(round_, f)])
        if missing():
            await self._read_signalled()
        if missing() and self.settings.widen_until_dry:
            await asyncio.gather(*(self._phrase_searches(f) for f in missing()))
        elif missing():
            await self._searches([q for f in missing() for q in self._widening_queries(2, f)])
        if missing():
            await self._read_signalled(blind=True)

    def _phrases_still_due(self, field: str, before: set[str]) -> list[str]:
        """A slow build's second step for one field: its phrase queries not yet answered,
        all of them if its answered phrase searches returned new pages naming the company,
        else only enough to reach MIN_DRY_ANSWERS answered ones."""
        phrases = self._widening_queries(2, field)
        answered = [q for q in phrases if q in self.queries]
        pending = [q for q in phrases if q not in self.queries]
        returned = {u for q in answered for u in self.ranking.get(q, [])}
        if returned & (set(self._unread_counted()) - before):
            return pending
        return pending[:max(0, MIN_DRY_ANSWERS - len(answered))]

    def _owed_phrases(self, field: str) -> list[str]:
        """The phrase queries that would bring the field to MIN_DRY_ANSWERS answered ones."""
        pending = [q for q in self._widening_queries(2, field) if q not in self.queries]
        answered = sum(1 for q in self._widening_queries(2, field) if q in self.queries)
        return pending[:max(0, MIN_DRY_ANSWERS - answered)]

    async def _phrase_searches(self, field: str) -> None:
        """The field's phrase-by-phrase searches, one at a time, stopping for this field
        once it is supported or, after at least ``MIN_DRY_ANSWERS`` answered searches, at
        an answered search that returns no unread page. When the build turns slow, or has
        run BATCH_AFTER_SECONDS (refusal waits make it late without slow answers), the rest
        run at once."""
        queries = self._widening_queries(2, field)
        answered = 0
        for index, query in enumerate(queries):
            if field not in self.evidence.missing():
                return
            if self._started_slow() or time.monotonic() - self.started > BATCH_AFTER_SECONDS:
                await self._searches(queries[index:])
                return
            before = set(self._unread_counted())
            if not await self._searches([query]):
                continue  # refused, lost or not affordable: it proves nothing
            answered += 1
            if answered >= MIN_DRY_ANSWERS and not set(self._unread_counted()) - before:
                return

    def _started_slow(self) -> bool:
        """Slow providers: this build's provider calls answer slowly (by their median, so
        a busy service or one retry does not change the strategy)."""
        return self.gw.median_answer() > SLOW_ANSWER

    async def _read_signalled(self, blind: bool = False) -> None:
        """Read every unread page that names the company (R-05), as the budget allows; with
        ``blind``, then, while a field is still missing, up to the build's remaining blind
        reads of pages that do not, in rank order."""
        signalled = [u for u in self._unread() if self._may_read_early(u)]
        await self._read(signalled[:self._room()])
        if not blind or not self.evidence.missing():
            return
        others = [u for u in self._unread() if not self._signalled(u)]
        if self.settings.max_blind_reads >= 0:
            others = others[:max(0, self.settings.max_blind_reads - self.blind_reads)]
        others = others[:self._room()]
        self.blind_reads += len(others)
        await self._read(others)

    def _room(self) -> int:
        budget = self.gw.budget
        return max(0, (BUDGET_UNITS - budget.spent - budget.reserved) // EXTRACT_COST["nimble"])

    def _may_read_early(self, url: str) -> bool:
        """Whether a page may be read before the blind reads: it names the company, or
        R-05 is off."""
        return self.settings.max_blind_reads < 0 or self._signalled(url)

    def _unread_counted(self) -> list[str]:
        """Unread pages that count as new for the dry stop (R-05: those naming the company)."""
        return [u for u in self._unread() if self._may_read_early(u)]

    def _signalled(self, url: str) -> bool:
        """Ruling R-05: a returned page names the company in its URL (the domain in the host
        or path, or the name's words joined by -, _, + or %20), title or snippet."""
        try:
            parts = urlsplit(url)
            location = f"{parts.hostname or ''}{parts.path}".lower()
        except ValueError:  # a malformed URL: judged by its title and snippet only
            location = ""
        if self.company.domain in location or self._url_name.search(location):
            return True
        hit = self.hits.get(url)
        return hit is not None and bool(self.company.name_or_domain.search(hit.title)
                                        or self.company.name_or_domain.search(hit.snippet))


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
        self._slots: asyncio.Semaphore | None = None  # created on the serving event loop
        self._tavily = bool(os.environ.get("TAVILY_API_KEY"))

    def _get_router(self) -> Any:
        if self._router is None:
            from web_router import AsyncWebRouter

            # An empty NIMBLE_BASE_URL counts as set for the SDK and breaks every call;
            # unset, the SDK uses Nimble's live endpoint.
            if os.environ.get("NIMBLE_BASE_URL") == "":
                del os.environ["NIMBLE_BASE_URL"]
            config: dict[str, dict[str, Any]] = {"nimble": {"async_client": self._nimble_client()}}
            if self._tavily:
                tavily: dict[str, Any] = {"timeout": self._settings.call_timeout}
                if os.environ.get("TAVILY_BASE_URL"):
                    tavily["api_base_url"] = os.environ["TAVILY_BASE_URL"]
                config["tavily"] = tavily
            self._router = AsyncWebRouter("nimble", provider_config=config,
                                          timeout_cooldown=False)
        return self._router

    def _nimble_client(self) -> Any:
        """The one Nimble SDK client every build shares: no SDK retries (every attempt is
        priced by the gateway, spec §9), and a connection pool larger than the requests the
        gateway lets fly at once, so no request ever waits in the pool."""
        import httpx
        from nimble_python import AsyncNimble, DefaultAioHttpClient

        # The aiohttp transport (nimble-python's `aiohttp` extra): httpx's own connection
        # pool rescans every idle connection on each request, which at hundreds of
        # concurrent requests cost more CPU than the builds themselves.
        limits = httpx.Limits(max_connections=PROVIDER_SLOTS + 64,
                              max_keepalive_connections=PROVIDER_SLOTS + 64)
        return AsyncNimble(api_key=os.environ.get("NIMBLE_API_KEY"), max_retries=0,
                           timeout=self._settings.call_timeout,
                           http_client=DefaultAioHttpClient(limits=limits))

    async def research(self, job: BuildJob) -> ResearchResult:
        deadline = time.monotonic() + self._settings.build_seconds
        try:
            router = self._get_router()
        except Exception:  # noqa: BLE001 - e.g. no credential: no call can be made
            log.exception("cannot build the WebRouter client")
            return job.result()
        if self._slots is None:
            self._slots = asyncio.Semaphore(PROVIDER_SLOTS)
        gateway = Gateway(router, job, deadline, self._settings.call_timeout, self._tavily,
                          live=_live_endpoint(), slots=self._slots)
        build = _Build(gateway, job, self._settings)
        try:
            await asyncio.wait_for(build.run(), max(1.0, gateway.remaining()))
        except asyncio.TimeoutError:
            log.warning("%s: research stopped at the build deadline", job.domain)
        return job.result()
