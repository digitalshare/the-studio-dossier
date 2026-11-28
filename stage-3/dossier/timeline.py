"""Change over time (stage 3): every build a dossier made, each field's history, the change
feed, and the dossier as it stood at an earlier time.

All of it is derived from the builds, which are kept: a ready build keeps the candidates it
gathered and every page it read (a page version, with that page's ``true_from``). The
rules here are pure functions of that record, so the answers are the same after an
export/import or a restart.
"""
from __future__ import annotations

from dataclasses import dataclass, field
from datetime import date, datetime
from fractions import Fraction
from typing import Any

from dossier.clock import parse_date, rfc3339_instant, format_rfc3339
from dossier.research import ALL_FIELDS, EXEC_TITLES, EXECUTIVES, Candidate, Candidates, Pages
from dossier.research.selection import FieldView, field_view, same_value, value_key


@dataclass
class BuildRecord:
    """One completed build of one dossier."""
    seq: int            # build order across the service
    time: datetime      # the build's time (§8): the clock when its request was received
    outcome: str        # "ready" or "failed"
    spent: int
    fields: Candidates = field(default_factory=dict)  # a ready build: what it gathered
    pages: Pages = field(default_factory=dict)        # a ready build: every page it read


Citation = tuple[str, str, str]  # url, excerpt, provider


@dataclass(frozen=True)
class HistoryEntry:
    type: str                      # initial, change or correction
    value: Any
    true_from: str | None
    learned_at: datetime           # the time of the build that added it
    citations: tuple[Citation, ...]
    build_seq: int                 # the build that added it


def citations_of(found: tuple[Candidate, ...]) -> tuple[Citation, ...]:
    return tuple((c.url, c.excerpt, c.provider) for c in found)


@dataclass(frozen=True)
class FeedEntry:
    seq: int
    domain: str
    field: str
    type: str                      # change or correction
    before: Any
    after: Any
    true_from: str | None
    learned_at: datetime


def identity(name: str, candidate: Candidate) -> tuple[str, Any, str, str]:
    """What makes two gathered candidates the same for ``learned_at``: field (title for
    executives), value (stage-2 equality), URL and provider."""
    return (candidate.title or name, same_value(candidate.value), candidate.url,
            candidate.provider)


def entry_type(name: str, before: FieldView, after: FieldView) -> str | None:
    """The history type of a field going from ``before`` to ``after`` (the selected values
    just before and after a ready build); None when the selected value did not change."""
    if value_key(before.value) == value_key(after.value):
        return None
    if name == EXECUTIVES:
        return _executives_type(before, after)
    if (before.value is not None and after.value is not None and before.true_from
            and after.true_from and after.true_from <= before.true_from):
        return "correction"
    return "change"


def _executives_type(before: FieldView, after: FieldView) -> str:
    """A correction only when every title that differs is a correction: both values have a
    member with that title, both members are dated, and the new date is on or before the
    old one."""
    old = {c.title: c for c in before.selected}
    new = {c.title: c for c in after.selected}
    for title in EXEC_TITLES:
        o, n = old.get(title), new.get(title)
        if o is None and n is None:
            continue
        if o is not None and n is not None and same_value(o.value) == same_value(n.value):
            continue  # this title does not differ
        if (o is None or n is None or o.true_from is None or n.true_from is None
                or n.true_from > o.true_from):
            return "change"
    return "correction"


# The dossier as it stood at an earlier time

def instant(moment: datetime) -> Fraction:
    text = format_rfc3339(moment)
    assert text is not None
    value = rfc3339_instant(text)
    assert value is not None
    return value


def snapshot_build(builds: list[BuildRecord], as_of: Fraction) -> BuildRecord | None:
    """The latest ready build whose time is at or before ``as_of`` (an instant); among
    builds of the same instant, the last in build order (ruling G-05)."""
    best: BuildRecord | None = None
    for build in builds:  # build order
        if build.outcome == "ready" and instant(build.time) <= as_of:
            if best is None or instant(build.time) >= instant(best.time):
                best = build
    return best


def spent_until(builds: list[BuildRecord], as_of: Fraction) -> int:
    """Units of the builds whose time is at or before ``as_of``, failed ones included."""
    return sum(b.spent for b in builds if instant(b.time) <= as_of)


# Values that held on a date (page versions)

@dataclass
class _Version:
    true_from: date | None
    candidates: list[tuple[str, Candidate]]
    until: date | None = None  # exclusive end, when a later version ended it


def holding(builds: list[BuildRecord], true_at: date, as_of: Fraction) -> Candidates:
    """The candidates of every page version that holds on ``true_at``, from the ready
    builds known at ``as_of``, taken in build order. A later version of a URL replaces each
    earlier one dated on or after its own date (all of them when it is undated), and ends
    the latest earlier one it does not replace on its own date. An undated version holds on
    no date; a version with no candidates still replaces and ends."""
    versions: dict[str, list[_Version]] = {}
    for build in builds:
        if build.outcome != "ready" or instant(build.time) > as_of:
            continue
        by_url: dict[str, list[tuple[str, Candidate]]] = {}
        for name, found in build.fields.items():
            for candidate in found:
                by_url.setdefault(candidate.url, []).append((name, candidate))
        for url, (true_from, _provider) in build.pages.items():
            new = _Version(parse_date(true_from) if true_from else None, by_url.get(url, []))
            earlier = versions.setdefault(url, [])
            if new.true_from is None:
                earlier.clear()
            else:
                earlier[:] = [v for v in earlier
                              if v.true_from is None or v.true_from < new.true_from]
                if earlier:
                    earlier[-1].until = new.true_from
            earlier.append(new)
    found: dict[str, list[Candidate]] = {}
    for url_versions in versions.values():
        for v in url_versions:
            if v.true_from is not None and v.true_from <= true_at and (
                    v.until is None or true_at < v.until):
                for name, candidate in v.candidates:
                    found.setdefault(name, []).append(candidate)
    return {name: tuple(cs) for name, cs in found.items()}


def all_fields(candidates: Candidates) -> dict[str, FieldView]:
    return {name: field_view(name, candidates.get(name, ())) for name in ALL_FIELDS}
