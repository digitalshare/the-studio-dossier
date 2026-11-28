"""The research engine: everything that talks to providers and decides field values.

This package never imports the HTTP layer, so it can be driven and measured on its own.
The HTTP layer sees only the ``ResearchEngine`` interface and the result types below.
"""
from __future__ import annotations

from collections.abc import Callable
from dataclasses import dataclass, field
from typing import Protocol, Union

# The six dossier fields (spec §4), in response order.
FIELD_NAMES: tuple[str, ...] = (
    "legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total",
)
INTEGER_FIELDS = frozenset({"founded_year", "funding_total"})
PROVIDERS = ("nimble", "tavily", "kernel", "browserbase")  # also the selection rule's order
KINDS = ("own", "filing", "news", "aggregator")

FieldValue = Union[str, int]


@dataclass(frozen=True)
class Candidate:
    """One value for one field, supported by one excerpt of one page (stage 2,
    Candidates). ``kind`` is None only for a candidate imported from a stage-1 export;
    ``published_at`` is the page's RFC 3339 publication time as served, or None. Its
    retrieval time is the time of the build that gathered it (the dossier's)."""
    value: FieldValue
    url: str
    excerpt: str
    provider: str
    kind: str | None
    published_at: str | None


Candidates = dict[str, tuple[Candidate, ...]]  # field -> candidates (any order)


@dataclass
class ResearchResult:
    """What a build learned. ``succeeded`` is False when no provider call succeeded;
    ``fields`` holds the candidates of the fields that have any."""
    succeeded: bool
    fields: Candidates = field(default_factory=dict)


@dataclass
class BuildJob:
    """One build's view for the engine: what to research, what the last ready build found,
    and where the engine reports progress. The engine records each provider call's cost
    once it is known (never a refund) and keeps ``succeeded`` and ``fields`` current, so a
    build cut off by its deadline still ends with what it gathered."""
    domain: str
    previous: Candidates  # the last ready build's candidates (refresh), else empty
    record_spend: Callable[[int], None]
    succeeded: bool = False
    fields: Candidates = field(default_factory=dict)

    def result(self) -> ResearchResult:
        return ResearchResult(succeeded=self.succeeded, fields=dict(self.fields))


class ResearchEngine(Protocol):
    async def research(self, job: BuildJob) -> ResearchResult:
        """Research the company at the normalised ``job.domain``."""
        ...


def default_engine() -> ResearchEngine:
    """The engine the shipped service uses: providers through WebRouter."""
    from dossier.research.engine import WebEngine

    return WebEngine()
