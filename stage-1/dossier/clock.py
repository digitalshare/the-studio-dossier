"""The service clock (spec §3.4).

Only reset and ``POST /_test/clock`` move it. Before the first reset it follows the
system time. Every timestamp the service records or returns is read from here.
"""
from __future__ import annotations

from datetime import datetime, timezone


class Clock:
    def __init__(self) -> None:
        self._set: datetime | None = None  # None: follow system time

    def now(self) -> datetime:
        if self._set is None:
            return datetime.now(timezone.utc)
        return self._set

    def set(self, when: datetime) -> None:
        """Set the clock unconditionally (reset)."""
        self._set = when

    def advance_to(self, when: datetime) -> bool:
        """Move the clock forward to ``when``; False (and no change) if it is earlier."""
        if when < self.now():
            return False
        self._set = when
        return True


def parse_rfc3339(text: str) -> datetime | None:
    """An RFC 3339 timestamp with an explicit offset, or None when ``text`` is not one."""
    candidate = text.strip()
    if len(candidate) < 20 or candidate[10] not in "Tt ":
        return None
    if candidate[-1] in "zZ":
        candidate = candidate[:-1] + "+00:00"
    try:
        parsed = datetime.fromisoformat(candidate)
    except ValueError:
        return None
    if parsed.tzinfo is None or parsed.utcoffset() is None:
        return None
    return parsed


def format_rfc3339(when: datetime | None) -> str | None:
    """RFC 3339 with an explicit offset, e.g. ``2026-03-01T09:00:00+00:00``."""
    if when is None:
        return None
    return when.isoformat()
