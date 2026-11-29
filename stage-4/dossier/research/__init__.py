"""The research engine: everything that talks to providers and decides field values.

This package never imports the HTTP layer, so it can be driven and measured on its own.
The HTTP layer sees only the ``ResearchEngine`` interface and the result types below.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import TYPE_CHECKING, Protocol, Union

if TYPE_CHECKING:
    from dossier.research.pool import BudgetPool

# The six dossier fields (spec §4), in response order.
FIELD_NAMES: tuple[str, ...] = (
    "legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total",
)
INTEGER_FIELDS = frozenset({"founded_year", "funding_total"})
# The seventh field (stage 3): one person per title, each title a field for Appendix A.
EXECUTIVES = "executives"
EXEC_TITLES: tuple[str, ...] = ("cfo", "coo", "cto")
# The eighth field (stage 4): the company's investors, each name a candidate of its own.
INVESTORS = "investors"
ALL_FIELDS: tuple[str, ...] = (*FIELD_NAMES, EXECUTIVES, INVESTORS)   # response order
SUPPORT_FIELDS: tuple[str, ...] = (*FIELD_NAMES, *EXEC_TITLES)  # what Appendix A judges
PROVIDERS = ("nimble", "tavily", "kernel", "browserbase")  # also the selection rule's order
KINDS = ("own", "filing", "news", "aggregator")

FieldValue = Union[str, int]


@dataclass(frozen=True)
class Candidate:
    """One value for one field, supported by one excerpt of one page (stage 2,
    Candidates). ``kind`` is None only for a candidate imported from a stage-1 export;
    ``published_at`` is the page's RFC 3339 publication time as served, or None. Its
    retrieval time is the time of the build that gathered it.

    Stage 3: ``true_from`` is the date (YYYY-MM-DD) from which the page says the value
    holds, or None; ``title`` is the executive title (cfo, coo, cto) of an ``executives``
    candidate, whose ``value`` is the person's name, and None for every other field.

    Stage 4: ``origin`` is the domain of the independent source behind the page (see
    ``lineage.py``). An ``investors`` candidate's ``value`` is one investor name."""
    value: FieldValue
    url: str
    excerpt: str
    provider: str
    kind: str | None
    published_at: str | None
    true_from: str | None = None
    title: str | None = None
    origin: str | None = None


Candidates = dict[str, tuple[Candidate, ...]]  # field -> candidates (any order)
# The pages a build read in browser text (stage 3, page versions): URL -> (true_from, the
# provider that served the text). A page read with no candidate is still a version.
Pages = dict[str, tuple[str | None, str]]


@dataclass
class ResearchResult:
    """What a build learned. ``succeeded`` is False when no provider call succeeded;
    ``fields`` holds the candidates of the fields that have any."""
    succeeded: bool
    fields: Candidates = field(default_factory=dict)
    pages: Pages = field(default_factory=dict)


@dataclass
class BuildJob:
    """One build's view for the engine: what to research, what the last ready build found,
    and where the engine reports progress. The engine records each provider call's cost
    once it is known (never a refund) and keeps ``succeeded`` and ``fields`` current, so a
    build cut off by its deadline still ends with what it gathered."""
    domain: str
    previous: Candidates  # the last ready build's candidates (refresh), else empty
    record_spend: Callable[[int], None]
    # Pages earlier ready builds read (URL -> provider of the latest read): discovery that
    # returns one reads it again whatever its snippet (ruling G-10), by the same reader
    # when it can (candidate identity includes the provider).
    known_pages: dict[str, str] = field(default_factory=dict)
    # Stage 4: the budget of the batch the build belongs to (None for a build of its own)
    pool: "BudgetPool | None" = None
    # Stage 4 (ruling H-13): units of calls sent and not yet answered change by ``delta``;
    # with ``save`` they must be on disk before the call goes (False: a charge follows at
    # once and saves both)
    record_outstanding: Callable[[int, bool], None] = lambda delta, save: None
    succeeded: bool = False
    fields: Candidates = field(default_factory=dict)
    pages: Pages = field(default_factory=dict)

    def result(self) -> ResearchResult:
        return ResearchResult(succeeded=self.succeeded, fields=dict(self.fields),
                              pages=dict(self.pages))


class ResearchEngine(Protocol):
    async def research(self, job: BuildJob) -> ResearchResult:
        """Research the company at the normalised ``job.domain``."""
        ...


def default_engine() -> ResearchEngine:
    """The engine the shipped service uses: providers through WebRouter."""
    from dossier.research.engine import WebEngine

    return WebEngine()
