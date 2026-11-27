"""The selection rule and status (stage 2): which candidate a field shows, and whether the
field is known, contested or unknown. The same candidates always give the same answer,
whatever order they arrive in."""
from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime

from dossier.clock import parse_rfc3339
from dossier.research import PROVIDERS, Candidate, FieldValue

_AUTHORITY = {"own": 0, "filing": 0, "news": 1, "aggregator": 2, None: 2}


def same_value(value: FieldValue) -> FieldValue:
    """A value as compared: strings without surrounding whitespace."""
    return value.strip() if isinstance(value, str) else value


def _rank_key(candidate: Candidate) -> tuple:
    published = parse_rfc3339(candidate.published_at) if candidate.published_at else None
    when: tuple = (1,) if published is None else (0, -_timestamp(published))
    value = same_value(candidate.value)
    value_key = (0, value, "") if isinstance(value, int) else (1, 0, value)
    provider = PROVIDERS.index(candidate.provider) if candidate.provider in PROVIDERS else 99
    return (_AUTHORITY.get(candidate.kind, 2), when, candidate.url, provider, value_key)


def _timestamp(moment: datetime) -> float:
    return moment.timestamp()


def rank(candidates: tuple[Candidate, ...] | list[Candidate]) -> tuple[Candidate, ...]:
    """Highest first: authority (own = filing > news > aggregator; an imported candidate of
    unknown kind ranks as aggregator), then the later publication time (undated last),
    then the smaller URL by code point, then provider order, then the smaller value."""
    return tuple(sorted(candidates, key=_rank_key))


@dataclass(frozen=True)
class FieldView:
    status: str                   # known, contested or unknown
    value: FieldValue | None
    citations: tuple[Candidate, ...]  # every candidate with the selected value, ranked
    candidates: tuple[Candidate, ...]  # ranked, the selected one first


def view(candidates: tuple[Candidate, ...] | list[Candidate]) -> FieldView:
    ranked = rank(candidates)
    if not ranked:
        return FieldView("unknown", None, (), ())
    selected = same_value(ranked[0].value)
    values = {same_value(c.value) for c in ranked}
    citations = tuple(c for c in ranked if same_value(c.value) == selected)
    return FieldView("known" if len(values) == 1 else "contested", ranked[0].value,
                     citations, ranked)
