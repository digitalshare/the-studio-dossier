"""The selection rule and status (stage 2): which candidate a field shows, and whether the
field is known, contested or unknown. The same candidates always give the same answer,
whatever order they arrive in."""
from __future__ import annotations

from dataclasses import dataclass

from dossier.clock import rfc3339_instant
from typing import Any

from dossier.research import EXEC_TITLES, EXECUTIVES, INVESTORS, PROVIDERS, Candidate, FieldValue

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
    selected: tuple[Candidate, ...] = ()  # the selected candidate (one per title; every
                                          # member's candidate for investors)
    true_from: str | None = None  # the selected value's (executives: the latest member's)
    # Stage 4: the candidates behind each part of the value, ranked: the selected value's
    # (one group), or each member's (executives by title, investors by name, in value order)
    members: tuple[tuple[Candidate, ...], ...] = ()

    @property
    def origins(self) -> list[str]:
        """The distinct origins of the candidates behind the value, ascending; none when
        the field is unknown."""
        return sorted({c.origin for group in self.members for c in group if c.origin})

    @property
    def corroborated(self) -> bool:
        """Every part of the value has two or more distinct origins (false when unknown)."""
        return bool(self.members) and all(
            len({c.origin for c in group if c.origin}) >= 2 for group in self.members)


def view(candidates: tuple[Candidate, ...] | list[Candidate]) -> FieldView:
    ranked = rank(candidates)
    if not ranked:
        return FieldView("unknown", None, (), ())
    selected = same_value(ranked[0].value)
    values = {same_value(c.value) for c in ranked}
    citations = tuple(c for c in ranked if same_value(c.value) == selected)
    return FieldView("known" if len(values) == 1 else "contested", ranked[0].value,
                     citations, ranked, (ranked[0],), ranked[0].true_from, (citations,))


def executives_view(candidates: tuple[Candidate, ...] | list[Candidate]) -> FieldView:
    """Stage 3, executives: the selection rule runs within each title; the value lists the
    selected person of each title that has one, in title order."""
    by_title = {t: rank([c for c in candidates if c.title == t]) for t in EXEC_TITLES}
    selected = tuple(ranked[0] for ranked in by_title.values() if ranked)
    if not selected:
        return FieldView("unknown", None, (), ())
    contested = any(len({same_value(c.value) for c in ranked}) > 1
                    for ranked in by_title.values())
    members = tuple(tuple(c for c in by_title[top.title]
                          if same_value(c.value) == same_value(top.value)) for top in selected)
    dates = [top.true_from for top in selected]
    return FieldView("contested" if contested else "known",
                     [{"title": top.title, "name": top.value} for top in selected],
                     tuple(c for group in members for c in group),
                     tuple(c for t in EXEC_TITLES for c in by_title[t]), selected,
                     None if None in dates else max(d for d in dates if d is not None), members)


def is_member(group: tuple[Candidate, ...] | list[Candidate]) -> bool:
    """Stage 4: an investor name is a member when one of its candidates is on an ``own`` or
    ``filing`` page, or its candidates have two or more distinct origins."""
    return (any(c.kind in ("own", "filing") for c in group)
            or len({c.origin for c in group if c.origin}) >= 2)


def member_true_from(group: tuple[Candidate, ...]) -> str | None:
    """An investor's true_from: the earliest of its candidates' that is not null."""
    dates = [c.true_from for c in group if c.true_from is not None]
    return min(dates) if dates else None


def investors_view(candidates: tuple[Candidate, ...] | list[Candidate]) -> FieldView:
    """Stage 4, investors, in place of the selection rule: the value is the members' names
    sorted by code point (null without one), ``known`` exactly when there is a member. The
    citations are every candidate of each member, in value order then rank order; the
    field's true_from is the latest member's, null when any member's is."""
    ranked = rank(candidates)
    by_name: dict[FieldValue, list[Candidate]] = {}
    for c in ranked:
        by_name.setdefault(same_value(c.value), []).append(c)
    names = sorted(str(name) for name, group in by_name.items() if is_member(group))
    if not names:
        return FieldView("unknown", None, (), ranked)
    members = tuple(tuple(by_name[name]) for name in names)
    dates = [member_true_from(group) for group in members]
    selected = tuple(c for c in ranked if same_value(c.value) in names)
    return FieldView("known", names, tuple(c for group in members for c in group), ranked,
                     selected, None if None in dates else max(d for d in dates if d is not None),
                     members)


def field_view(name: str, candidates: tuple[Candidate, ...] | list[Candidate]) -> FieldView:
    """A field as the selection rule (or its stage-3 and stage-4 replacements) shows it."""
    if name == EXECUTIVES:
        return executives_view(candidates)
    if name == INVESTORS:
        return investors_view(candidates)
    return view(candidates)


def value_key(value: Any) -> Any:
    """A selected value as compared for history (stage-2 equality: strings trimmed);
    executives as (title, name) pairs, investors as their names."""
    if isinstance(value, list):  # executives: members by title; investors: names
        return tuple((m["title"], same_value(m["name"])) if isinstance(m, dict)
                     else same_value(m) for m in value)
    return None if value is None else same_value(value)
