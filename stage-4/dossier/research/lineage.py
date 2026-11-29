"""Lineage (stage 4): who publishes a page, whether it is the company's own, and its origin.

Three header lines carry it: ``Registrant`` (the domain whose owner publishes the page),
``Canonical`` (the page is a copy of that URL) and ``First-Published-By`` (the page
republishes material first published by that domain). A value counts only when valid
(ruling H-01): a domain that normalises (spec §4) to a valid host name; a Canonical that is
an absolute http or https URL with a valid host. An invalid value counts as absent.

Pages with one origin are one source, however many URLs, providers or kinds they have.
"""
from __future__ import annotations

from collections.abc import Awaitable, Callable
from typing import NamedTuple
from urllib.parse import urlsplit

from dossier.domains import normalise_domain

MAX_CANONICAL_HOPS = 3  # Canonical URLs followed in a row from the page whose origin is sought


class Lineage(NamedTuple):
    """A page's stated kind and lineage header values (each None when absent or invalid)."""
    kind: str | None                # the Kind line, when one of the four kinds
    registrant: str | None
    canonical: str | None
    first_published_by: str | None


def is_origin(value: object) -> bool:
    """Whether ``value`` is an origin this service can produce: a non-empty, lower-case
    host name (normalised as a domain where it is one). The one check both for what the
    engine records and for what an import or the journal accepts (R1)."""
    return isinstance(value, str) and 0 < len(value) <= 2048 and value == value.lower()


def url_host(url: str) -> str | None:
    """The host of ``url``, normalised as a domain (port and userinfo are not part of it);
    a host that is not a valid domain (an underscore, say) stays as written, lower-cased,
    so a page always has a registrant and an origin."""
    try:
        host = urlsplit(url).hostname
    except ValueError:
        return None
    return (normalise_domain(host) or host.lower()) if host else None


def valid_domain(value: str) -> str | None:
    return normalise_domain(value)


def valid_canonical(value: str) -> str | None:
    """The URL as written when it is an absolute http(s) URL with a valid host (H-01)."""
    try:
        parts = urlsplit(value)
        host = parts.hostname
    except ValueError:
        return None
    valid = parts.scheme.lower() in ("http", "https") and host and normalise_domain(host)
    return value if valid else None


def registrant_of(url: str, lineage: Lineage) -> str | None:
    """The page's registrant: its valid Registrant line, else its own URL's host."""
    return lineage.registrant or url_host(url)


def kind_of(url: str, lineage: Lineage, domain: str) -> str:
    """The page's kind for the company at ``domain`` (stage 4; ruling H-02): ``own`` only
    when its registrant is the company's domain (and, with no Kind line, its host is too);
    any other page that is, or by default would be, ``own`` is an ``aggregator``."""
    stated = lineage.kind
    if stated == "own":
        return "own" if registrant_of(url, lineage) == domain else "aggregator"
    if stated is None:
        own = url_host(url) == domain and registrant_of(url, lineage) == domain
        return "own" if own else "aggregator"
    return stated


def is_lookalike(url: str, lineage: Lineage) -> bool:
    """A page that states ``Kind: own`` with a valid Registrant line other than its own
    URL's host: a site presenting itself as a company it is not registered to."""
    return (lineage.kind == "own" and lineage.registrant is not None
            and lineage.registrant != url_host(url))


def needs_original(url: str, lineage: Lineage) -> bool:
    """Whether the page's origin depends on the page at its Canonical URL (rule 2)."""
    return (lineage.first_published_by is None and lineage.canonical is not None
            and lineage.canonical != url)


Fetch = Callable[[str], Awaitable[Lineage | None]]  # an original's lineage; None: no page


async def origin_of(url: str, lineage: Lineage, domain: str, fetch: Fetch,
                    followed: int = 0) -> str | None:
    """The page's origin, from the first rule that applies: (1) its First-Published-By
    domain; (2) when its Canonical URL is not its own URL, the origin of the page there,
    by these same rules, following at most ``MAX_CANONICAL_HOPS`` Canonical URLs in a row
    (where a further one would be followed, or no provider serves a page at the URL, that
    URL's host takes the place of the original's origin); (3) the company's domain for a
    lookalike; (4) its registrant."""
    if lineage.first_published_by is not None:
        return lineage.first_published_by
    canonical = lineage.canonical
    if canonical is not None and canonical != url:
        if followed == MAX_CANONICAL_HOPS:
            return url_host(canonical)
        original = await fetch(canonical)
        if original is None:
            return url_host(canonical)
        return await origin_of(canonical, original, domain, fetch, followed + 1)
    if is_lookalike(url, lineage):
        return domain
    return registrant_of(url, lineage)


def origin_unresolved(url: str, lineage: Lineage, domain: str) -> str | None:
    """The origin when an original could not be obtained (ruling H-03: its URL's host)."""
    if lineage.first_published_by is not None:
        return lineage.first_published_by
    if lineage.canonical is not None and lineage.canonical != url:
        return url_host(lineage.canonical)
    if is_lookalike(url, lineage):
        return domain
    return registrant_of(url, lineage)
