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
PROVIDERS = frozenset({"nimble", "tavily"})

FieldValue = Union[str, int]


@dataclass(frozen=True)
class Citation:
    url: str
    excerpt: str
    provider: str


@dataclass(frozen=True)
class Finding:
    """A field's value and the excerpts that support it (at least one)."""
    value: FieldValue
    citations: tuple[Citation, ...]


@dataclass
class ResearchResult:
    """What a build learned. ``succeeded`` is False when no provider call succeeded;
    ``fields`` holds the known fields only."""
    succeeded: bool
    fields: dict[str, Finding] = field(default_factory=dict)


@dataclass
class BuildJob:
    """One build's view for the engine: what to research, what the last ready build found,
    and where the engine reports progress. The engine records each provider call's cost
    once it is known (never a refund) and keeps ``succeeded`` and ``fields`` current, so a
    build cut off by its deadline still ends with what it gathered."""
    domain: str
    previous: dict[str, Finding]  # the last ready build's fields (refresh), else empty
    record_spend: Callable[[int], None]
    succeeded: bool = False
    fields: dict[str, Finding] = field(default_factory=dict)

    def result(self) -> ResearchResult:
        return ResearchResult(succeeded=self.succeeded, fields=dict(self.fields))


class ResearchEngine(Protocol):
    async def research(self, job: BuildJob) -> ResearchResult:
        """Research the company at the normalised ``job.domain``."""
        ...


class UnavailableEngine:
    """Placeholder until the provider-backed engine lands: makes no provider call, so every
    build ends ``failed``."""

    async def research(self, job: BuildJob) -> ResearchResult:
        return job.result()


def default_engine() -> ResearchEngine:
    """The engine the shipped service uses."""
    return UnavailableEngine()
