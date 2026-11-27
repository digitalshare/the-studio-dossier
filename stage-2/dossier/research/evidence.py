"""The evidence a build has gathered, and the candidates it supports.

Every excerpt goes through Appendix A (``support.supported_values``); only excerpts that
support a value are kept, each with the URL and provider that served it, and each page's
kind and publication time. A page gives one candidate per value it supports (ruling B-02):
the first supporting sentence in page order. A research claim counts only when its own
excerpt supports the claimed value (ruling A-04).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from dossier.research import FIELD_NAMES, Candidate, Candidates, FieldValue
from dossier.research.pages import MAX_EXCERPT, looks_like_header
from dossier.research.support import (HEADCOUNT_RANGES, Company, amounts, collapse,
                                      headcount_range, numbers, supported_value,
                                      supported_values)

_RANGE_LABELS = {label for _, _, label in HEADCOUNT_RANGES} | {"10001+"}


class Evidence:
    def __init__(self, company: Company) -> None:
        self.company = company
        self._meta: dict[str, tuple[str | None, str | None]] = {}  # url -> (kind, published)
        # field -> value -> {(url, excerpt): provider}
        self._support: dict[str, dict[FieldValue, dict[tuple[str, str], str]]] = {
            name: {} for name in FIELD_NAMES}
        self._from_snippet: set[tuple[str, str]] = set()
        self._judged: set[tuple[str, str, str]] = set()  # (url, sentence, provider) seen

    def replace_page(self, url: str, provider: str, sentences: list[str],
                     meta: tuple[str | None, str | None] = (None, None)) -> None:
        """The page's full text is held: excerpts of this URL from a snippet that its
        sentences do not confirm are dropped, its sentences are added, and its header's
        kind and publication time are kept."""
        self._meta[url] = meta
        whole = set(sentences)
        for values in self._support.values():
            for value in list(values):
                excerpts = values[value]
                for key in [k for k in excerpts if k[0] == url and k in self._from_snippet
                            and k[1] not in whole]:
                    del excerpts[key]
                if not excerpts:
                    del values[value]
        self.add_sentences(url, provider, sentences)

    def drop(self, name: str, url: str, excerpt: str) -> None:
        """Withdraw one excerpt shown not to be evidence."""
        values = self._support[name]
        for value in list(values):
            values[value].pop((url, excerpt), None)
            if not values[value]:
                del values[value]

    def add_snippet(self, url: str, provider: str, sentences: list[str]) -> None:
        self._from_snippet.update((url, s) for s in sentences)
        self.add_sentences(url, provider, sentences)

    def add_sentences(self, url: str, provider: str, sentences: list[str]) -> None:
        for sentence in sentences:
            if (url, sentence, provider) in self._judged:
                continue  # the same snippet comes back from several searches
            self._judged.add((url, sentence, provider))
            for name, value in supported_values(sentence, self.company, FIELD_NAMES).items():
                self._support[name].setdefault(value, {})[(url, sentence)] = provider

    def add_claim(self, name: str, claimed: Any, url: str, excerpt: str) -> bool:
        """Record a research claim if its excerpt supports the claimed value."""
        text = collapse(excerpt)
        if not 0 < len(text) <= MAX_EXCERPT or looks_like_header(text):
            return False
        value = supported_value(text, name, self.company)
        if value is None or value != normalise_claim(name, claimed):
            return False
        self._support[name].setdefault(value, {})[(url, text)] = "nimble"
        return True

    def known(self) -> set[str]:
        return {name for name, values in self._support.items() if values}

    def missing(self) -> list[str]:
        return [name for name in FIELD_NAMES if not self._support[name]]

    def candidates(self) -> Candidates:
        """Every field's candidates: one per page and value, with the first supporting
        sentence in page order and the provider that served it."""
        result: Candidates = {}
        for name, values in self._support.items():
            found = []
            for value, excerpts in values.items():
                seen: set[str] = set()
                for (url, text), provider in excerpts.items():
                    if url in seen:
                        continue
                    seen.add(url)
                    kind, published = self._meta.get(url, (None, None))
                    found.append(Candidate(value=value, url=url, excerpt=text, provider=provider,
                                           kind=kind or self.default_kind(url),
                                           published_at=published))
            if found:
                result[name] = tuple(found)
        return result

    def default_kind(self, url: str) -> str:
        """Ruling B-12: ``own`` when the URL's host, normalised as a domain, is the
        company's domain; ``aggregator`` otherwise."""
        try:
            host = (urlsplit(url).hostname or "").lower()
        except ValueError:
            return "aggregator"
        host = host[:-1] if host.endswith(".") else host
        host = host[4:] if host.startswith("www.") else host
        return "own" if host == self.company.domain else "aggregator"


def normalise_claim(name: str, claimed: Any) -> FieldValue | None:
    """A research claim's value in the API's form, or None when it has none."""
    if isinstance(claimed, bool):
        return None
    if isinstance(claimed, float) and claimed.is_integer():
        claimed = int(claimed)
    if name in ("legal_name", "hq_city", "ceo"):
        return collapse(claimed) if isinstance(claimed, str) else None
    if isinstance(claimed, int):
        if name == "headcount_range":
            return headcount_range(claimed) if claimed >= 1 else None
        return claimed
    if not isinstance(claimed, str):
        return None
    text = collapse(claimed)
    if name == "headcount_range" and text in _RANGE_LABELS:
        return text
    if name == "headcount_range":  # a number, or a range lying within one bucket
        buckets = {headcount_range(int(n.value)) for n in numbers(text)
                   if n.is_integer and n.value >= 1}
        return buckets.pop() if len(buckets) == 1 else None
    if name == "funding_total":
        found = {a.whole_dollars for a in amounts(text) if a.whole_dollars is not None}
        if len(found) == 1:
            return found.pop()
    integers = {int(n.value) for n in numbers(text) if n.is_integer}
    if len(integers) != 1:
        return None
    number = integers.pop()
    if name == "headcount_range":
        return headcount_range(number) if number >= 1 else None
    return number
