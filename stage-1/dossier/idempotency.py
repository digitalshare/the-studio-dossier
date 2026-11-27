"""Idempotent writes (spec §7).

A completed request is remembered under (user, key, method, path as sent). A later request
in the same scope is a replay when its identity (the known body fields, as a JSON value) is
equal, and a key reuse otherwise. Only 2xx responses are remembered, so a key whose request
failed with a 4xx stays a first use.

Handlers run their check-and-act steps without an ``await`` in between, so concurrent
identical requests resolve one at a time: the first acts, the others replay.
"""
from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import Response

from dossier.errors import ApiError
from dossier.responses import JsonResponse
from dossier.store import IdempotencyScope, State, StoredResponse


def scope_of(request: Request, user_id: str, key: str) -> IdempotencyScope:
    raw = request.scope.get("raw_path")
    path = raw.decode("latin-1") if raw else request.url.path
    return (user_id, key, request.method, path)


def replay(state: State, scope: IdempotencyScope, identity: Any) -> Response | None:
    """The original response for a replay, None for a first use; 409 for a key reuse."""
    stored = state.responses.get(scope)
    if stored is None:
        return None
    if stored.request != identity:
        raise ApiError(409, "idempotency_key_reuse",
                       "Idempotency-Key already used with a different request body")
    return JsonResponse(stored.body, status_code=200)


def remember(state: State, scope: IdempotencyScope, identity: Any, status: int,
             body: dict[str, Any]) -> Response:
    """Store a successful response under its scope and return it."""
    state.responses[scope] = StoredResponse(request=identity, status=status, body=body)
    return JsonResponse(body, status_code=status)
