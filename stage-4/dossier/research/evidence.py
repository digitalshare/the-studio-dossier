"""The evidence a build has gathered, and the candidates it supports.

Only a page's browser text is evidence (ruling B-03). Every sentence goes through Appendix A
(``support.supported_values``, and ``support.investor_names`` for investors); only sentences
that support a value are kept, each with the URL and provider that served it, and each
page's header (kind, publication time, lineage). A page gives one candidate per value it
supports (ruling B-02; per name for investors): the first supporting sentence in page
order. Its kind follows the stage-4 rule (``lineage.kind_of``), and its origin is the one
the build resolved for the page (``set_origin``), else the one its own header gives.
"""
from __future__ import annotations

from typing import Any

from dossier.research import (EXEC_TITLES, EXECUTIVES, INVESTORS, SUPPORT_FIELDS, Candidate,
                              Candidates, FieldValue, Pages)
from dossier.research.lineage import kind_of, origin_unresolved, usable_url
from dossier.research.pages import PageMeta
from dossier.research.support import Company, investor_names, supported_values

# sentence -> the values it supports (investors: a tuple of names)
Supported = list[tuple[str, dict[str, Any]]]


def supported_sentences(sentences: list[str], company: Company) -> Supported:
    """Each sentence with the values it supports (Appendix A; executive titles and investor
    names too); pure, so it can run off the event loop."""
    found = []
    for sentence in sentences:
        values: dict[str, Any] = dict(supported_values(sentence, company, SUPPORT_FIELDS))
        names = investor_names(sentence, company)
        if names:
            values[INVESTORS] = names
        if values:
            found.append((sentence, values))
    return found


class Evidence:
    def __init__(self, company: Company) -> None:
        self.company = company
        self._meta: dict[str, PageMeta] = {}  # url -> the page's header values
        self.pages: Pages = {}                # every page read: url -> (true_from, provider)
        self._origins: dict[str, str | None] = {}  # url -> origin, once the build resolved it
        # field or title -> value -> {(url, excerpt): provider}, in the order pages were read
        self._support: dict[str, dict[FieldValue, dict[tuple[str, str], str]]] = {
            name: {} for name in (*SUPPORT_FIELDS, INVESTORS)}

    def add_page(self, url: str, provider: str, sentences: list[str],
                 meta: PageMeta = PageMeta()) -> None:
        """A page's browser text, as citable sentences, and its header's kind, publication
        time and true_from."""
        self.add_supported(url, provider, supported_sentences(sentences, self.company), meta)

    def add_supported(self, url: str, provider: str, supported: Supported,
                      meta: PageMeta) -> None:
        """A page whose sentences have been checked already (see supported_sentences). The
        page is recorded as read even when it supports nothing (stage 3, page versions). A
        URL with no host is not a usable page (ruling C-10): it records nothing."""
        if not usable_url(url):
            return
        self._meta[url] = meta
        self.pages[url] = (meta.true_from, provider)
        for sentence, values in supported:
            for name, value in values.items():
                for one in (value if name == INVESTORS else (value,)):
                    self._support[name].setdefault(one, {}).setdefault((url, sentence), provider)

    def meta(self, url: str) -> PageMeta | None:
        """The header of a page this build read, or None."""
        return self._meta.get(url)

    def has_candidates(self, url: str) -> bool:
        return any(page == url for values in self._support.values()
                   for excerpts in values.values() for page, _ in excerpts)

    def set_origin(self, url: str, origin: str | None) -> None:
        self._origins[url] = origin

    def origin(self, url: str) -> str | None:
        if url in self._origins:
            return self._origins[url]
        return origin_unresolved(url, self._meta.get(url, PageMeta()).lineage,
                                 self.company.domain)

    def candidates(self) -> Candidates:
        """Every field's candidates: one per page and value (per title and name for
        executives), with the first supporting sentence in page order and the provider
        that served it."""
        result: Candidates = {}
        executives: list[Candidate] = []
        for name, values in self._support.items():
            found = []
            for value, excerpts in values.items():
                seen: set[str] = set()
                for (url, text), provider in excerpts.items():
                    if url in seen:
                        continue
                    seen.add(url)
                    meta = self._meta.get(url, PageMeta())
                    found.append(Candidate(
                        value=value, url=url, excerpt=text, provider=provider,
                        kind=kind_of(url, meta.lineage, self.company.domain),
                        published_at=meta.published, true_from=meta.true_from,
                        title=name if name in EXEC_TITLES else None, origin=self.origin(url)))
            if name in EXEC_TITLES:
                executives.extend(found)
            elif found:
                result[name] = tuple(found)
        if executives:
            result[EXECUTIVES] = tuple(executives)
        return result

    def default_kind(self, url: str) -> str:
        """The kind of a page on ``url`` with no header lines: ``own`` on the company's host,
        else ``aggregator`` (rulings B-12, H-02)."""
        return kind_of(url, PageMeta().lineage, self.company.domain)
