"""The evidence a build has gathered, and the field values it supports.

Every candidate excerpt goes through Appendix A (``support.supported_value``); only
excerpts that support a value are kept, each with the URL and provider that served it.
A research claim counts only when its own excerpt supports the claimed value (ruling A-04).
"""
from __future__ import annotations

from dataclasses import dataclass
from typing import Any
from urllib.parse import urlsplit

from dossier.research import FIELD_NAMES, Citation, FieldValue, Finding
from dossier.research.pages import MAX_EXCERPT, looks_like_header
from dossier.research.support import (HEADCOUNT_RANGES, Company, amounts, collapse,
                                      headcount_range, numbers, supported_value,
                                      supported_values)

MAX_CITATIONS = 1
_RANGE_LABELS = {label for _, _, label in HEADCOUNT_RANGES} | {"10001+"}


class Evidence:
    def __init__(self, company: Company, max_citations: int = MAX_CITATIONS) -> None:
        self.company = company
        self.max_citations = max(1, max_citations)
        # field -> value -> {(url, excerpt): provider}
        self._support: dict[str, dict[FieldValue, dict[tuple[str, str], str]]] = {
            name: {} for name in FIELD_NAMES}
        self._from_snippet: set[tuple[str, str]] = set()
        self._page_urls: set[str] = set()  # URLs with page text (not only research claims)
        self._judged: set[tuple[str, str, str]] = set()  # (url, sentence, provider) seen

    def replace_page(self, url: str, provider: str, sentences: list[str]) -> None:
        """The page's full text is held: excerpts of this URL from a snippet that its
        sentences do not confirm are dropped, and its sentences are added."""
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
        self._page_urls.add(url)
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

    def findings(self) -> dict[str, Finding]:
        """One value per supported field, chosen deterministically (ruling A-26): the value
        supported by the most distinct pages, then one the company's own site supports,
        then the lexically first. Each is cited by up to ``max_citations`` of its excerpts,
        preferring pages that also support other fields' values (so that a refresh has
        fewer pages to re-read, ruling R-02b), then pages a search returned over pages only
        research cited."""
        chosen = {}
        for name, values in self._support.items():
            if values:
                chosen[name] = min(values, key=lambda v, vs=values: (
                    -len({u for u, _ in vs[v]}), not any(self._own(u) for u, _ in vs[v]),
                    str(v)))
        shared: dict[str, int] = {}
        for name, value in chosen.items():
            for url in {u for u, _ in self._support[name][value]}:
                shared[url] = shared.get(url, 0) + 1
        result = {}
        for name, value in chosen.items():
            excerpts = sorted(self._support[name][value].items(),
                              key=lambda item: (-shared[item[0][0]],
                                                item[0][0] not in self._page_urls,
                                                not self._own(item[0][0]), item[0]))
            citations, seen_urls = [], set()
            for (url, text), provider in excerpts:
                if url in seen_urls:
                    continue
                seen_urls.add(url)
                citations.append(Citation(url=url, excerpt=text, provider=provider))
                if len(citations) == self.max_citations:
                    break
            result[name] = Finding(value=value, citations=tuple(citations))
        return result

    def _own(self, url: str) -> bool:
        try:
            host = (urlsplit(url).hostname or "").lower()
        except ValueError:  # a malformed URL is not the company's own page
            return False
        return host == self.company.domain or host.endswith("." + self.company.domain)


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
