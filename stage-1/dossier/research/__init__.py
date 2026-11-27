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


# Called with the units of each provider call as the call is made (spec §9 costs).
SpendRecorder = Callable[[int], None]


class ResearchEngine(Protocol):
    async def research(self, domain: str, record_spend: SpendRecorder) -> ResearchResult:
        """Research the company at the normalised ``domain``."""
        ...


class UnavailableEngine:
    """Placeholder until the provider-backed engine lands: makes no provider call, so every
    build ends ``failed``."""

    async def research(self, domain: str, record_spend: SpendRecorder) -> ResearchResult:
        return ResearchResult(succeeded=False)


def default_engine() -> ResearchEngine:
    """The engine the shipped service uses."""
    return UnavailableEngine()
