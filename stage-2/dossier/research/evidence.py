"""The evidence a build has gathered, and the candidates it supports.

Only a page's browser text is evidence (ruling B-03). Every sentence goes through Appendix A
(``support.supported_values``); only sentences that support a value are kept, each with the
URL and provider that served it, and each page's kind and publication time. A page gives
one candidate per value it supports (ruling B-02): the first supporting sentence in page
order.
"""
from __future__ import annotations

from urllib.parse import urlsplit

from dossier.research import FIELD_NAMES, Candidate, Candidates, FieldValue
from dossier.research.support import Company, supported_values


class Evidence:
    def __init__(self, company: Company) -> None:
        self.company = company
        self._meta: dict[str, tuple[str | None, str | None]] = {}  # url -> (kind, published)
        # field -> value -> {(url, excerpt): provider}, in the order pages were read
        self._support: dict[str, dict[FieldValue, dict[tuple[str, str], str]]] = {
            name: {} for name in FIELD_NAMES}

    def add_page(self, url: str, provider: str, sentences: list[str],
                 meta: tuple[str | None, str | None] = (None, None)) -> None:
        """A page's browser text, as citable sentences, and its header's kind and
        publication time."""
        self._meta[url] = meta
        for sentence in sentences:
            for name, value in supported_values(sentence, self.company, FIELD_NAMES).items():
                self._support[name].setdefault(value, {}).setdefault((url, sentence), provider)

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
