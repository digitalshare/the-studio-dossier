"""Domain normalisation and validation (spec §4)."""
from __future__ import annotations

import re

_LABEL = re.compile(r"[a-z0-9](?:[a-z0-9-]{0,61}[a-z0-9])?")


def is_valid_host(domain: str) -> bool:
    """Whether ``domain`` is already a valid normalised host name: two or more labels of
    a-z, 0-9 and ``-`` (1 to 63 characters, no ``-`` at either end), 253 characters at most."""
    if len(domain) > 253:
        return False
    labels = domain.split(".")
    return len(labels) >= 2 and all(_LABEL.fullmatch(label) for label in labels)


def normalise_domain(raw: str) -> str | None:
    """The normalised domain, or None when it is not a valid host name.

    Normalisation applies once: one trailing ``.`` and one leading ``www.`` are removed."""
    domain = raw.strip()
    if not domain.isascii():  # before lowercasing: e.g. U+212A lowercases to "k"
        return None
    domain = domain.lower()
    if domain.endswith("."):
        domain = domain[:-1]
    if domain.startswith("www."):
        domain = domain[4:]
    return domain if is_valid_host(domain) else None
