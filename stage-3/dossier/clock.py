"""The service clock (spec §3.4).

Only reset and ``POST /_test/clock`` move it. Before the first reset it follows the
system time. Every timestamp the service records or returns is read from here.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone
from fractions import Fraction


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


# At most 32 fractional digits: more is not a time anyone writes, and unbounded digits
# would make every comparison of the instant arbitrarily slow.
_RFC3339 = re.compile(
    r"[0-9]{4}-[0-9]{2}-[0-9]{2}[Tt][0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]{1,32})?"
    r"(?:[Zz]|[+-][0-9]{2}:[0-9]{2})")


def parse_rfc3339(text: str) -> datetime | None:
    """An RFC 3339 date-time with an explicit offset
    (``YYYY-MM-DDTHH:MM:SS[.frac](Z|±HH:MM)``), or None when ``text`` is not one."""
    if not _RFC3339.fullmatch(text):
        return None
    normalised = text.upper()
    if normalised.endswith("Z"):
        normalised = normalised[:-1] + "+00:00"
    date, _, rest = normalised.partition("T")
    time, offset = rest[:-6], rest[-6:]
    if "." in time:  # fromisoformat takes at most 6 fractional digits
        whole, frac = time.split(".")
        time = f"{whole}.{(frac + '000000')[:6]}"
    try:
        return datetime.fromisoformat(f"{date}T{time}{offset}")
    except ValueError:  # e.g. month 13 or offset hour 24
        return None


_EPOCH = datetime(1970, 1, 1, tzinfo=timezone.utc)
_ONE_SECOND = timedelta(seconds=1)


def rfc3339_instant(text: str) -> Fraction | None:
    """The exact instant of an RFC 3339 date-time, in seconds since 1970 UTC, with every
    fractional digit kept (``parse_rfc3339`` keeps six); None when ``text`` is not one."""
    moment = parse_rfc3339(text)
    if moment is None:
        return None
    whole = (moment.replace(microsecond=0) - _EPOCH) // _ONE_SECOND
    fraction = re.search(r"\.([0-9]+)", text)
    digits = fraction.group(1) if fraction else "0"
    return Fraction(whole) + Fraction(int(digits), 10 ** len(digits))


_DATE = re.compile(r"[0-9]{4}-[0-9]{2}-[0-9]{2}")


def parse_date(text: str) -> date | None:
    """A calendar date written exactly YYYY-MM-DD, or None (2025-2-1 and 2025-13-01 are
    not dates)."""
    if not _DATE.fullmatch(text):
        return None
    try:
        return date.fromisoformat(text)
    except ValueError:
        return None


def utc_date(timestamp: str | None) -> str | None:
    """The UTC date (YYYY-MM-DD) of a valid RFC 3339 timestamp, else None."""
    moment = parse_rfc3339(timestamp) if timestamp else None
    return moment.astimezone(timezone.utc).date().isoformat() if moment else None


def format_rfc3339(when: datetime | None) -> str | None:
    """RFC 3339 with an explicit offset, e.g. ``2026-03-01T09:00:00+00:00``."""
    if when is None:
        return None
    return when.isoformat()
