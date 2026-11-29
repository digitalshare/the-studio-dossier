"""Reading request input: JSON bodies, typed fields, query integers and bearer tokens.

The 400-versus-422 rule of spec §5 is applied here once: a body that does not parse, or a
field of the wrong JSON type, is 400 ``malformed_request``; a missing field or a value of
the right type that breaks a rule is 422 ``validation_failed``. Unknown fields and query
parameters are ignored.
"""
from __future__ import annotations

import json
import re
from typing import Any

from starlette.requests import Request

from dossier.errors import ApiError, invalid, malformed, unauthenticated
from dossier.store import State

_MISSING = object()
_DIGITS = re.compile(r"[0-9]+")


def _reject_constant(name: str) -> Any:
    """NaN, Infinity and -Infinity are not JSON."""
    raise ValueError(f"{name} is not valid JSON")


def _integer(text: str) -> int:
    """A JSON integer literal. Past 18 digits its exact value matters to no rule here (every
    range is far smaller), and Python will not convert very long digit strings: it is
    clamped, keeping its sign, so it is still an integer, just out of range (422)."""
    digits = text.lstrip("-")
    if len(digits) <= 18:
        return int(text)
    return -10**18 if text.startswith("-") else 10**18


async def json_object(request: Request) -> dict[str, Any]:
    """The request body as a JSON object."""
    raw = await request.body()
    try:
        body = json.loads(raw.decode("utf-8"), parse_constant=_reject_constant,
                          parse_int=_integer)
    except (UnicodeDecodeError, ValueError, RecursionError):
        raise malformed() from None
    if not isinstance(body, dict):
        raise malformed("request body must be a JSON object")
    return body


def _typed(body: dict[str, Any], name: str, kind: type, label: str) -> Any:
    value = body.get(name, _MISSING)
    if value is _MISSING:
        raise invalid(f"`{name}` is required")
    # bool is a subclass of int in Python but never a JSON number.
    if not isinstance(value, kind) or (kind is not bool and isinstance(value, bool)):
        raise malformed(f"`{name}` must be {label}")
    return value


def required_str(body: dict[str, Any], name: str) -> str:
    return _typed(body, name, str, "a string")


def check_types(body: dict[str, Any], kinds: dict[str, type]) -> None:
    """400 for any present field of the wrong JSON type, before any 422 is decided."""
    for name, kind in kinds.items():
        value = body.get(name, _MISSING)
        if value is _MISSING:
            continue
        if not isinstance(value, kind) or (kind is not bool and isinstance(value, bool)):
            raise malformed(f"`{name}` has the wrong JSON type")


def query_int(request: Request, name: str, default: int, low: int, high: int | None) -> int:
    """An integer query parameter written as plain decimal digits, within [low, high]."""
    values = request.query_params.getlist(name)
    if not values:
        return default
    raw = values[0]  # a repeated parameter: the first one counts
    if not _DIGITS.fullmatch(raw):
        raise invalid(f"`{name}` must be written as decimal digits")
    # Past 18 significant digits the exact value cannot matter (every range here is far
    # smaller); clamping also avoids Python's limit on converting very long digit strings.
    significant = raw.lstrip("0") or "0"
    value = int(significant) if len(significant) <= 18 else 10**18
    if value < low or (high is not None and value > high):
        raise invalid(f"`{name}` is out of range")
    return value


def _header_text(value: str) -> str:
    """A header value as text: its bytes read as UTF-8 when they are, else as latin-1."""
    raw = value.encode("latin-1")
    try:
        return raw.decode("utf-8")
    except UnicodeDecodeError:
        return value


def idempotency_key(request: Request) -> str:
    """The ``Idempotency-Key`` header (spec §7): present, non-empty, at most 255 characters."""
    key = _header_text(request.headers.get("idempotency-key", ""))
    if key == "":
        raise ApiError(400, "missing_idempotency_key", "Idempotency-Key header is required")
    if len(key) > 255:  # code points
        raise invalid("Idempotency-Key must be 1 to 255 characters")
    return key


def authenticate(request: Request, state: State) -> str:
    """The id of the user whose bearer token authorises this request."""
    header = request.headers.get("authorization", "")
    scheme, _, token = header.strip().partition(" ")
    token = token.strip()
    if scheme.lower() != "bearer" or not token:
        raise unauthenticated()
    user_id = state.tokens.get(token)
    if user_id is None or user_id not in state.users:
        raise unauthenticated()
    return user_id
