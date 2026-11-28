"""Unauthenticated control endpoints: health (§3.2), reset (§3.3), clock (§3.4) and
export/import (§10)."""
from __future__ import annotations

import asyncio

from starlette.requests import Request
from starlette.responses import Response

from dossier.clock import parse_rfc3339
from dossier.errors import invalid, malformed
from dossier.inputs import check_types, json_object, required_str
from dossier.passwords import hash_password
from dossier.responses import JsonResponse, no_content
from dossier.snapshot import export_state, import_state
from dossier.store import State, Store, User


async def health(request: Request) -> Response:
    return JsonResponse({"status": "ok"})


_USER_FIELDS = ("id", "email", "password", "display_name")


async def reset(request: Request) -> Response:
    store: Store = request.app.state.store
    body = await json_object(request)
    # Every type check (400) comes before any value check (422).
    check_types(body, {"now": str, "users": list})
    users = body.get("users", [])
    for entry in users:
        if not isinstance(entry, dict):
            raise malformed("each user must be an object")
        check_types(entry, {name: str for name in _USER_FIELDS})

    now = parse_rfc3339(required_str(body, "now"))
    if now is None:
        raise invalid("`now` must be an RFC 3339 timestamp with an explicit offset")
    seen_emails: set[str] = set()
    seen_ids: set[str] = set()
    for entry in users:
        for name in _USER_FIELDS:
            required_str(entry, name)
        if entry["email"] in seen_emails:
            raise invalid("two users share an email")
        if entry["id"] in seen_ids:
            raise invalid("two users share an id")
        seen_emails.add(entry["email"])
        seen_ids.add(entry["id"])

    hashes = await asyncio.gather(*(hash_password(u["password"]) for u in users))
    state = State()
    for entry, password_hash in zip(users, hashes):
        state.add_user(User(id=entry["id"], email=entry["email"],
                            display_name=entry["display_name"], password_hash=password_hash))
    store.replace(state, now)
    return no_content()


async def set_clock(request: Request) -> Response:
    store: Store = request.app.state.store
    body = await json_object(request)
    when = parse_rfc3339(required_str(body, "now"))
    if when is None:
        raise invalid("`now` must be an RFC 3339 timestamp with an explicit offset")
    if not store.clock.advance_to(when):
        raise invalid("`now` is earlier than the clock's current time")
    store.state.persist(clock=when)
    return no_content()


async def export(request: Request) -> Response:
    store: Store = request.app.state.store
    return JsonResponse(export_state(store.state, store.clock.now()))


async def import_(request: Request) -> Response:
    store: Store = request.app.state.store
    state = import_state(await json_object(request))
    store.replace(state)
    return no_content()
