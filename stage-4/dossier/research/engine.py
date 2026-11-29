"""The provider-backed research engine (stage 2): what a build asks the web, in what order.

Every candidate matters now (a missed page can turn a contested field known or change the
selected value), so a build gathers all the evidence it can within its budget instead of
stopping once each field is supported:

1. At once: the one search whose query is exactly the domain (mandatory; lite, 1 unit), a
   lite search naming the company and every field's key word, and the research run (25
   units), which is needed in every build because the pages its claims cite are evidence
   (ruling B-08).
2. Lite searches aimed at each field, beside the reading of what step 1 returned.
3. The pages the research claims cite, and the rest of what the searches returned.
4. If budget remains: lite searches by the company's name, and their pages.

Candidates come only from a page's browser text (ruling B-03): a kernel session's text,
1 unit a page, or Nimble's rendered extract, 3 units a URL (gateway.read_page). Search snippets serve discovery only. Reads go in this order while the
budget lasts (ruling B-19): pages the research cites, pages the last ready build's
candidates came from (on a refresh, when this build's searches or research return them;
ruling B-06), pages whose snippet shows field evidence, pages on the company's own host,
the other pages that name the company, then at most ``max_blind_reads`` pages that do not
(ruling B-07). With ``read_unpromising`` off, pages that name the company but whose
snippet shows no field evidence (and are not on its own host) are skipped.

Budget: the research's 25 units are reserved before anything else and held through its
retries; until it answers, six renders' worth of units stay free for the pages it cites;
the searches aimed at each field reserve their units before the first reads start.
"""
from __future__ import annotations

import asyncio
import logging
import os
import re
import time
from concurrent.futures import ThreadPoolExecutor
from dataclasses import dataclass
from typing import Any, Awaitable, TypeVar
from urllib.parse import urlsplit

from dossier.research import (EXECUTIVES, FIELD_NAMES, SUPPORT_FIELDS, BuildJob,
                              ResearchResult)
from dossier.research.evidence import Evidence, supported_sentences
from dossier.research.gateway import (EXTRACT_COST, PROVIDER_SLOTS, RESEARCH_COST,
                                      SEARCH_COST, CallFailed, Gateway, Hit)
from dossier.research.kernel import KernelPool, kernel_configured
from dossier.research.lineage import Lineage, needs_original, origin_of
from dossier.research.pages import header_meta, page_sentences, snippet_sentences
from dossier.research.support import (INVESTOR_PHRASES, STATEMENT_PHRASES, Company,
                                      investor_names, supported_values)

T = TypeVar("T")
PAGE, NO_PAGE, FAILED = "page", "no page", "failed"  # a browser read's outcome
log = logging.getLogger("dossier.research")

# Words added to the company's domain or name to aim a search at one field, and the most
# telling word per field for one search aimed at all of them.
FIELD_QUERY_TERMS: dict[str, str] = {
    "legal_name": "registered legal name entity",
    "hq_city": "headquartered headquarters based office",
    "ceo": "chief executive officer CEO",
    "founded_year": "founded established incorporated founding",
    "headcount_range": "employees employs staff headcount workforce people",
    "funding_total": "raised funding investment invested",
    # Stage 3: one search aimed at all three executive titles (often one team page).
    EXECUTIVES: "CFO COO CTO chief financial operating technology officer",
}
FIELD_KEYWORD: dict[str, str] = {
    "legal_name": "registered", "hq_city": "headquartered", "ceo": "CEO",
    "founded_year": "founded", "headcount_range": "employees", "funding_total": "raised",
    EXECUTIVES: "CFO",
}
AIMED_AT: tuple[str, ...] = (*FIELD_NAMES, EXECUTIVES)  # one aimed search each
assert set(FIELD_QUERY_TERMS) == set(FIELD_KEYWORD) == set(AIMED_AT)
# Stage 4: investors get no aimed search of their own; their key word joins the combined
# search, and their phrases count as snippet signals.
COMBINED_KEYWORDS: tuple[str, ...] = (*(FIELD_KEYWORD[f] for f in AIMED_AT), "investors")
assert set(STATEMENT_PHRASES) == set(SUPPORT_FIELDS)
LITE = SEARCH_COST[("nimble", "lite")]
# Units kept back for the pages the research cites until it answers (rulings B-07, B-19:
# those pages are read first, and some are found no other way): six renders.
CITED_READS = 6
FIRST_SEARCHES = 2 + len(AIMED_AT)  # the domain search, the combined one, the aimed ones
_STATEMENT_ANY = re.compile(r"(?<![^\W_])(?:" + "|".join(
    re.escape(p) for phrases in (*STATEMENT_PHRASES.values(), INVESTOR_PHRASES) for p in phrases)
    + r")(?![^\W_])", re.IGNORECASE)


def _env_float(name: str, default: float) -> float:
    try:
        return float(os.environ.get(name, default))
    except ValueError:
        return default


@dataclass(frozen=True)
class Settings:
    """Strategy knobs, read from the environment; the defaults are the measured best."""
    name_searches: bool = True       # step 4: searches by the company's name
    read_unpromising: bool = True    # last step: also read pages whose snippet shows no
                                     # field evidence and that are not on the company's
                                     # own host (B-07; R2-1, which turned it off, is
                                     # withdrawn: such pages can hold candidates)
    max_blind_reads: int = 3         # pages read per build that do not name the company
    call_timeout: float = 40.0       # per provider request (A-09: at least 30 s)
    build_seconds: float = 270.0     # the engine's own end (A-09: < 300 s; at least 150 s,
                                     # so calls may start for the first 120 s)
    tavily_fallback: bool = True     # domain search via Tavily if Nimble cannot answer

    @classmethod
    def from_env(cls) -> Settings:
        return cls(
            name_searches=os.environ.get("DOSSIER_NAME_SEARCHES", "1") != "0",
            read_unpromising=os.environ.get("DOSSIER_READ_UNPROMISING", "1") != "0",
            max_blind_reads=int(_env_float("DOSSIER_MAX_BLIND_READS", 3)),
            call_timeout=max(30.0, _env_float("DOSSIER_CALL_TIMEOUT", 40.0)),
            build_seconds=min(280.0, max(150.0, _env_float("DOSSIER_BUILD_SECONDS", 270.0))),
            tavily_fallback=os.environ.get("DOSSIER_TAVILY_FALLBACK", "1") != "0",
        )


class _Build:
    """The state of one build's research."""

    def __init__(self, gateway: Gateway, job: BuildJob, settings: Settings) -> None:
        self.gw = gateway
        self.job = job
        self.settings = settings
        self.company = Company(job.domain)
        self.evidence = Evidence(self.company)
        self.hits: dict[str, Hit] = {}           # every URL a search returned, first hit kept
        self.ranking: dict[str, list[str]] = {}  # query -> result URLs, best first
        self.cited: list[str] = []               # URLs the research claims cite, in order
        self.read: set[str] = set()              # URLs whose browser text was asked for
        self.originals: dict[str, asyncio.Future[Lineage | None]] = {}  # header-only fetches
        self.parsed: dict[str, asyncio.Future[None]] = {}  # browser reads: done once parsed
        self.booked: set[str] = set()  # copies with a unit booked for their original
        self.held_unit = False  # a binding round holds 1 unit back for an original (C-08)
        self.waiting: set[str] = set()  # the round's reads waiting for that unit
        # each browser read's outcome: PAGE (text read), NO_PAGE (a provider answered that
        # there is no page) or FAILED (no answer, refused, or empty text)
        self.read_outcome: dict[str, str] = {}
        self.reads: list[asyncio.Future[None]] = []         # every browser read started
        self.resolving: list[asyncio.Future[None]] = []     # origins being resolved
        self.queries: set[str] = set()
        # query -> its last failure was the provider's (refused or lost), not the build's
        self.unanswered: dict[str, bool] = {}
        self.blind_reads = 0
        self.researched = False                  # the research has answered or failed
        # Pages the last ready build drew candidates from (B-06), and every page an earlier
        # ready build read (G-10): due when this build finds them, never blind reads. Pages
        # that never gave a candidate come after new pages that look promising (H1).
        self.with_candidates = {c.url for found in job.previous.values() for c in found}
        self.previous = self.with_candidates | set(job.known_pages)
        words = [re.escape(w) for w in self.company.name.split()]
        self._url_name = re.compile(r"(?<![a-z0-9])" + r"(?:-|_|\+|%20)".join(words)
                                    + r"(?![a-z0-9])", re.IGNORECASE)

    def _publish(self) -> None:
        self.job.fields = self.evidence.candidates()
        self.job.pages = dict(self.evidence.pages)

    # Steps

    async def run(self) -> None:
        # The research's units are held from the start, through every retry, until it is
        # accepted or finally fails (rulings B-08, B-09). It is bought only when the build's
        # first searches and then six reads of the pages it cites, at the real price, still
        # fit (ruling H-09), which a batch's share may not allow.
        budget = self.gw.budget
        reads = CITED_READS * self.gw.expected_read_cost()  # priced as reads would go now
        affordable = budget.can_afford(RESEARCH_COST + FIRST_SEARCHES * LITE + reads)
        research = (self._reserved_task(self._research(reserved=True), RESEARCH_COST)
                    if affordable and budget.reserve(RESEARCH_COST)
                    else asyncio.ensure_future(self._skip_research()))
        try:
            await asyncio.gather(self._domain_search(),
                                 self._search(self._combined_query()))
            # Reserved before the reads start, while six reads' worth stays free (H-10)
            aimed = self._searches([self._aimed_query(self.company.domain, f)
                                    for f in AIMED_AT], keep=reads)
            await asyncio.gather(aimed, self._read_queue())
            await research
            await self._read_queue()
            if self.settings.name_searches and self._room() >= len(AIMED_AT) + self.gw.read_cost():
                name = self.company.name.title()
                await self._searches([self._aimed_query(name, f) for f in AIMED_AT],
                                     keep=self.gw.read_cost())
            await self._read_queue(blind=True)
            # Every origin is resolved before the build ends, including those of pages that
            # began resolving while others did (R2); each fetch is still bound by R-04.
            while pending := [t for t in self.resolving if not t.done()]:
                await asyncio.gather(*pending)
        finally:
            pending = [f for f in (research, *self.originals.values(), *self.reads,
                                   *self.resolving) if not f.done()]
            for future in pending:
                future.cancel()
            await asyncio.gather(*pending, return_exceptions=True)
            for url in list(self.booked):  # bookings no fetch used (a cancelled build)
                self._unbook(url)
            self._release_held_unit()

    async def _domain_search(self) -> None:
        """The build's one successful search whose query is exactly the domain; through
        Tavily (8 units) when Nimble refused it or never answered, never for want of budget
        or time."""
        if await self._search(self.company.domain, retry_lost=True):
            return
        if (self.gw.tavily and self.settings.tavily_fallback
                and self.unanswered.get(self.company.domain)):
            await self._search(self.company.domain, provider="tavily", retry_lost=True)

    async def _search(self, query: str, provider: str = "nimble",
                      retry_lost: bool = False, reserved: bool = False) -> bool:
        """Run one search; with ``reserved`` its units are reserved already."""
        if query in self.queries:
            if reserved:
                self.gw.budget.settle(LITE, charged=False)
            return True
        for _ in range(3 if retry_lost else 1):
            try:
                attempt_reserved, reserved = reserved, False  # a reservation serves one try
                hits = await self.gw.search(query, provider=provider, reserved=attempt_reserved)
            except CallFailed as exc:
                log.info("%s: %s", self.company.domain, exc)
                self.unanswered[query] = exc.refused or exc.lost
                if not exc.lost:
                    return False
                continue  # no answer arrived (ruling A-07): it may be tried again
            self.queries.add(query)
            self.ranking[query] = [h.url for h in hits]
            for hit in hits:
                self.hits.setdefault(hit.url, hit)
            return True
        return False

    def _searches(self, queries: list[str], keep: int = 0) -> Awaitable[list[bool]]:
        """Reserve the units of the queries not run yet, as many as the budget allows while
        ``keep`` units stay free, at once (before any read that starts later), and run them."""
        chosen: list[str] = []
        for query in queries:
            if query not in self.queries and query not in chosen and self.gw.budget.can_afford(
                    LITE + keep) and self.gw.budget.reserve(LITE):
                chosen.append(query)
        return asyncio.gather(*(self._reserved_task(self._search(q, reserved=True), LITE)
                                for q in chosen))

    def _reserved_task(self, call: Awaitable[T], cost: int) -> asyncio.Future[T]:
        """Run ``call``, whose ``cost`` is reserved already and is settled once inside it
        (Gateway._attempt). Should the task be cancelled before it ever starts, nothing
        inside can settle it, so the reservation goes back here: once, never twice."""
        started = False

        async def run() -> T:
            nonlocal started
            started = True
            return await call

        def unstarted(task: asyncio.Future[T]) -> None:
            if task.cancelled() and not started:
                close = getattr(call, "close", None)
                if close is not None:
                    close()  # the coroutine never ran
                self.gw.budget.settle(cost, charged=False)
        task = asyncio.ensure_future(run())
        task.add_done_callback(unstarted)
        return task

    def _combined_query(self) -> str:
        return " ".join([self.company.domain, *COMBINED_KEYWORDS])

    @staticmethod
    def _aimed_query(subject: str, field: str) -> str:
        return f"{subject} {FIELD_QUERY_TERMS[field]}"

    async def _skip_research(self) -> None:
        log.info("%s: research skipped: its cited pages could not be read too", self.company.domain)
        self.researched = True

    async def _research(self, reserved: bool) -> None:
        query = (f"Company profile of {self.company.domain}: registered legal name, "
                 "headquarters city, chief executive officer, founding year, employee "
                 "headcount and total equity funding raised in US dollars.")
        try:
            # A claim counts only through the page it cites (rulings B-04, B-05).
            self.cited.extend(u for u in await self.gw.research(query, FIELD_NAMES,
                                                                 reserved=reserved)
                              if u not in self.cited)
        except CallFailed as exc:
            log.info("%s: %s", self.company.domain, exc)
        finally:
            self.researched = True

    # Reading

    def _to_read(self, blind: bool) -> list[str]:
        """Evidence URLs not read yet, in reading order (see the module docstring). Before
        the last step only promising pages are due (cited, from the last build, or with a
        snippet that shows field evidence), so the budget goes to them first."""
        rank: dict[str, tuple[int, int]] = {}
        for order, urls in enumerate(self.ranking.values()):
            for position, url in enumerate(urls):
                key = (position, order)
                if url not in rank or key < rank[url]:
                    rank[url] = key
        candidates = [u for u in dict.fromkeys([*self.cited, *rank]) if u not in self.read]
        signalled = [u for u in candidates
                     if u in self.cited or u in self.previous or self._signalled(u)]
        signalled.sort(key=lambda u: (u not in self.cited, self._empty_before(u),
                                      u not in self.with_candidates,
                                      -self._promise(u), not self._own_host(u),
                                      rank.get(u, (0, 0))))
        due = self._is_due
        if not blind:
            return [u for u in signalled if due(u)]
        if not self.settings.read_unpromising:  # own-host pages stay
            signalled = [u for u in signalled if due(u) or self._own_host(u)]
        others = [u for u in candidates if u not in self.cited and u not in self.previous
                  and not self._signalled(u)]
        others.sort(key=lambda u: (u not in self.previous, rank.get(u, (0, 0))))  # B-06
        if self.settings.max_blind_reads >= 0:
            others = others[:max(0, self.settings.max_blind_reads - self.blind_reads)]
        return signalled + others

    async def _read_queue(self, blind: bool = False) -> None:
        """Read the URLs due now, as many as the budget allows, in order (earlier ones
        reserve their units first). An original's fetch takes units back from reads of this
        build not yet sent (C-07). When the round binds (it would leave less than 1 unit, at
        the route's price), 1 unit is held back for an original (ruling C-08) and the
        lowest-ranked read that needs it waits: once the round's texts are in and no copy
        took the unit, the unit goes back and that read starts if it still fits."""
        cost = self.gw.read_cost()
        room = self._room() - (0 if self.researched else CITED_READS * cost)
        urls = self._to_read(blind)[:max(0, room) // cost]
        held = EXTRACT_COST["nimble"]  # an original's header fetch
        waiting: list[str] = []
        if urls and room - len(urls) * cost < held and self.gw.budget.reserve(held):
            self.held_unit = True
            keep = max(0, room - held) // cost
            urls, waiting = urls[:keep], urls[keep:]
        self.waiting = set(waiting)
        reads = [self._start_read(url) for url in urls]
        try:
            if waiting:
                await asyncio.gather(*(self.parsed[url] for url in urls))
                self._release_held_unit()
                room = self._room()
                for url in waiting:
                    if url not in self.waiting:  # a copy's origin lookup read it already
                        continue
                    if room < cost or self.gw.out_of_time():
                        break
                    reads.append(self._start_read(url))
                    room -= cost
        finally:
            self.waiting = set()
            self._release_held_unit()
        started = urls + [u for u in waiting if u in self.read]
        self.blind_reads += sum(1 for u in started
                                if u not in self.cited and not self._signalled(u))
        await asyncio.gather(*reads)

    def _release_held_unit(self) -> None:
        """The round's texts are in and no copy took the held unit: it goes back, once."""
        if self.held_unit:
            self.held_unit = False
            self.gw.budget.settle(EXTRACT_COST["nimble"], charged=False)

    def _start_read(self, url: str) -> asyncio.Future[None]:
        """Read a page's browser text; at once, the read is known to be under way (``reading``),
        so a page that needs it as an original waits for it instead of fetching it again."""
        self.read.add(url)
        self.parsed[url] = asyncio.get_running_loop().create_future()
        task = asyncio.ensure_future(self._read_one(url))
        self.reads.append(task)
        return task

    async def _read_one(self, url: str) -> None:
        parsed = self.parsed[url]
        try:
            try:
                text, provider = await self.gw.read_page(
                    url, on_text=lambda served: self._book_original(url, served))
            except CallFailed as exc:
                log.info("%s: %s", self.company.domain, exc)
                self.read_outcome[url] = FAILED
                self.read.discard(url)  # not read: a later step may try again
                return
            if text is None:  # a provider answered that there is no page (H-03: unserved)
                self.read_outcome[url] = NO_PAGE
                return
            if not text.strip():  # served, but nothing in it: not an answered "no page"
                self.read_outcome[url] = FAILED
                return
            self.read_outcome[url] = PAGE
            # Reading a page is CPU work on untrusted text: off the event loop, so /health,
            # other builds and their deadlines never wait on it.
            supported, meta = await asyncio.get_running_loop().run_in_executor(
                _PAGE_READERS, _read_page, text, self.company)
            self.evidence.add_supported(url, provider, supported, meta)
            self._publish()
        finally:
            if not parsed.done():
                parsed.set_result(None)  # its header is known (or it has none) from here on
        if not supported:
            self._unbook(url)  # no candidate: its origin does not matter
        if supported and needs_original(url, meta.lineage):
            # Resolved beside the build's later steps, which do not wait for it; the build
            # waits for every origin before it ends.
            self.resolving.append(asyncio.ensure_future(self._resolve_origin(url, meta.lineage)))

    def _book_original(self, url: str, served: str) -> None:
        """As a page's text arrives (nothing else has run since): if its header shows it is
        a copy, book the unit its original's fetch will need at once, ahead of the reads of
        this build not yet sent, the lowest-ranked giving theirs up (H-03, C-07)."""
        lineage = header_meta(served).lineage
        ticket = self.gw.ticket_of(url)
        if not needs_original(url, lineage) or ticket is None or url in self.booked:
            return
        if self.held_unit:  # the unit the round held for an original (C-08)
            self.held_unit = False
            self.booked.add(url)
        elif self.gw.budget.reserve_ahead(EXTRACT_COST["nimble"], ticket):
            self.booked.add(url)

    def _unbook(self, url: str) -> None:
        """A booked unit that no fetch used goes back."""
        if url in self.booked:
            self.booked.discard(url)
            self.gw.budget.settle(EXTRACT_COST["nimble"], charged=False)

    async def _resolve_origin(self, url: str, lineage: Lineage) -> None:
        """A candidate page that is a copy: its origin is its original's (rule 2), obtained
        right after the page's header is read (ruling H-03), its fetches ranked with the
        page's own read. Pages resolve theirs at the same time; the links of one chain
        follow each other."""
        ticket = self.gw.ticket_of(url)

        def fetch(original: str) -> Awaitable[Lineage | None]:
            booked = url in self.booked  # the first fetch uses the unit booked for it
            self.booked.discard(url)
            return self._original(original, ticket, booked)
        try:
            origin = await origin_of(url, lineage, self.company.domain, fetch)
        finally:
            self._unbook(url)  # its original was had another way
        self.evidence.set_origin(url, origin)
        self._publish()

    async def _original(self, url: str, ticket: int | None, booked: bool = False
                        ) -> Lineage | None:
        """The lineage of the page at ``url``, obtained once per build: from this build's
        browser read of it when one has started (waited for until its header is known),
        else from one header-only fetch shared by every page that needs it. None when there
        is no page there, or no provider could serve it (its host then stands for its
        origin; logged). ``booked``: a unit is booked for this page's fetch; it is used by
        that fetch, or given back once it is known that no fetch of this page is needed."""
        if url in self.waiting and (  # held back in this round (C-08): read it now, as evidence
                self._room() + (EXTRACT_COST["nimble"] if booked else 0) >= self.gw.read_cost()):
            self.waiting.discard(url)
            booked = self._give_back(booked)
            self._start_read(url)
        # (Not fitting, it stays waiting: the header fetch below gives the origin, and the
        # round still reads it as evidence if room comes free, F3.)
        if url in self.parsed and url not in self.originals:
            try:
                await asyncio.shield(self.parsed[url])
            except asyncio.CancelledError:
                self._give_back(booked)  # cancelled while waiting: the unit goes back
                raise
            outcome = self.read_outcome.get(url)
            if outcome == PAGE:  # its header came with the read
                self._give_back(booked)
                meta = self.evidence.meta(url)
                return None if meta is None else meta.lineage
            if outcome == NO_PAGE:  # answered: no page there
                self._give_back(booked)
                return None
            # The read failed (or gave empty text): one header fetch, shared by every page
            # waiting on it (another waiter may have started it while this one waited).
        if url in self.originals:  # another page's fetch of it, shared
            self._give_back(booked)
            return await asyncio.shield(self.originals[url])
        # The header fetch is for the origin only and does not count as reading the page: a
        # page fetched only for its origin never enters the reading queue, which holds cited
        # pages and search results; one that is or later becomes either (research cites it,
        # a later search returns it) is still read as evidence in its turn (S4-018, H-04).
        # The fetch itself happens once (originals).
        fetch = self._fetch_original(url, ticket, booked)
        self.originals[url] = (self._reserved_task(fetch, EXTRACT_COST["nimble"]) if booked
                               else asyncio.ensure_future(fetch))
        return await asyncio.shield(self.originals[url])

    def _give_back(self, booked: bool) -> bool:
        """A unit booked for a fetch that will not happen goes back; False from here on."""
        if booked:
            self.gw.budget.settle(EXTRACT_COST["nimble"], charged=False)
        return False

    async def _fetch_original(self, url: str, ticket: int | None, booked: bool
                              ) -> Lineage | None:
        try:
            text = await self.gw.original_text(url, ticket, reserved=booked)
        except CallFailed as exc:
            log.warning("%s: original %s not obtained (%s); its host stands for its origin",
                        self.company.domain, url, exc)
            return None
        # An original fetched only for its origin is not evidence (ruling H-04).
        return None if text is None else header_meta(text).lineage

    def _is_due(self, url: str) -> bool:
        """A page read before the last step: cited, from an earlier build, or with a
        snippet that shows field evidence."""
        return url in self.cited or url in self.previous or self._promise(url) > 0

    def _empty_before(self, url: str) -> bool:
        """An earlier build read this page and it gave no candidate (nor does its snippet
        show any now): read after the pages likely to hold candidates."""
        return url in self.previous and url not in self.with_candidates and self._promise(url) == 0

    def _promise(self, url: str) -> int:
        """How likely a page is to hold candidates, judged from its search snippet (which
        is not page text, so it orders reads but makes no candidate): 2 when the snippet
        already supports a value, 1 when it uses a field's statement phrase, else 0."""
        hit = self.hits.get(url)
        if hit is None:
            return 0
        sentences = snippet_sentences(hit.snippet)
        if any(supported_values(s, self.company, SUPPORT_FIELDS)
               or investor_names(s, self.company) for s in sentences):
            return 2
        return 1 if _STATEMENT_ANY.search(hit.snippet) else 0

    def _room(self) -> int:
        return self.gw.budget.room()

    def _own_host(self, url: str) -> bool:
        return self.evidence.default_kind(url) == "own"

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


# Page reading has its own threads, so it never queues behind (or in front of) the work
# WebRouter hands to the loop's default executor before each request.
_PAGE_READERS = ThreadPoolExecutor(max_workers=4, thread_name_prefix="page-reader")


def _read_page(text: str, company: Company) -> tuple[list, tuple[str | None, str | None]]:
    sentences, meta = page_sentences(text)
    return supported_sentences(sentences, company), meta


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
        self._kernel: KernelPool | None = None  # created on the serving event loop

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
            if os.environ.get("KERNEL_BASE_URL"):
                config["kernel"] = {"base_url": os.environ["KERNEL_BASE_URL"]}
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
        if self._kernel is None and kernel_configured():
            self._kernel = KernelPool(router)
        gateway = Gateway(router, job, deadline, self._settings.call_timeout, self._tavily,
                          live=_live_endpoint(), slots=self._slots, kernel=self._kernel)
        build = _Build(gateway, job, self._settings)
        try:
            await asyncio.wait_for(build.run(), max(1.0, gateway.remaining()))
        except asyncio.TimeoutError:
            log.warning("%s: research stopped at the build deadline", job.domain)
        return job.result()
