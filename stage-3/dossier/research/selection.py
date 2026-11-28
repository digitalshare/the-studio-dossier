"""The selection rule and status (stage 2): which candidate a field shows, and whether the
field is known, contested or unknown. The same candidates always give the same answer,
whatever order they arrive in."""
from __future__ import annotations

from dataclasses import dataclass

from dossier.clock import rfc3339_instant
from typing import Any

from dossier.research import EXEC_TITLES, EXECUTIVES, PROVIDERS, Candidate, FieldValue

_AUTHORITY = {"own": 0, "filing": 0, "news": 1, "aggregator": 2, None: 2}


def same_value(value: FieldValue) -> FieldValue:
    """A value as compared: strings without surrounding whitespace."""
    return value.strip() if isinstance(value, str) else value


def _rank_key(candidate: Candidate) -> tuple:
    published = rfc3339_instant(candidate.published_at) if candidate.published_at else None
    when: tuple = (1,) if published is None else (0, -published)
    value = same_value(candidate.value)
    value_key = (0, value, "") if isinstance(value, int) else (1, 0, value)
    provider = PROVIDERS.index(candidate.provider) if candidate.provider in PROVIDERS else 99
    return (_AUTHORITY.get(candidate.kind, 2), when, candidate.url, provider, value_key)


def rank(candidates: tuple[Candidate, ...] | list[Candidate]) -> tuple[Candidate, ...]:
    """Highest first: authority (own = filing > news > aggregator; an imported candidate of
    unknown kind ranks as aggregator), then the later publication time (undated last),
    then the smaller URL by code point, then provider order, then the smaller value."""
    return tuple(sorted(candidates, key=_rank_key))


@dataclass(frozen=True)
class FieldView:
    status: str                   # known, contested or unknown
    value: Any                    # FieldValue; for executives a list of {"title", "name"}
    citations: tuple[Candidate, ...]  # every candidate with the selected value, ranked
    candidates: tuple[Candidate, ...]  # ranked, the selected one first (executives: by title)
    selected: tuple[Candidate, ...] = ()  # the selected candidate (one per title)
    true_from: str | None = None  # the selected value's (executives: the latest member's)


def view(candidates: tuple[Candidate, ...] | list[Candidate]) -> FieldView:
    ranked = rank(candidates)
    if not ranked:
        return FieldView("unknown", None, (), ())
    selected = same_value(ranked[0].value)
    values = {same_value(c.value) for c in ranked}
    citations = tuple(c for c in ranked if same_value(c.value) == selected)
    return FieldView("known" if len(values) == 1 else "contested", ranked[0].value,
                     citations, ranked, (ranked[0],), ranked[0].true_from)


def executives_view(candidates: tuple[Candidate, ...] | list[Candidate]) -> FieldView:
    """Stage 3, executives: the selection rule runs within each title; the value lists the
    selected person of each title that has one, in title order."""
    by_title = {t: rank([c for c in candidates if c.title == t]) for t in EXEC_TITLES}
    selected = tuple(ranked[0] for ranked in by_title.values() if ranked)
    if not selected:
        return FieldView("unknown", None, (), ())
    contested = any(len({same_value(c.value) for c in ranked}) > 1
                    for ranked in by_title.values())
    citations = tuple(c for top in selected for c in by_title[top.title]
                      if same_value(c.value) == same_value(top.value))
    dates = [top.true_from for top in selected]
    return FieldView("contested" if contested else "known",
                     [{"title": top.title, "name": top.value} for top in selected],
                     citations, tuple(c for t in EXEC_TITLES for c in by_title[t]), selected,
                     None if None in dates else max(d for d in dates if d is not None))


def field_view(name: str, candidates: tuple[Candidate, ...] | list[Candidate]) -> FieldView:
    """A field as the selection rule shows it."""
    return executives_view(candidates) if name == EXECUTIVES else view(candidates)


def value_key(value: Any) -> Any:
    """A selected value as compared for history (stage-2 equality: strings trimmed);
    executives as (title, name) pairs."""
    if isinstance(value, list):
        return tuple((m["title"], same_value(m["name"])) for m in value)
    return None if value is None else same_value(value)
