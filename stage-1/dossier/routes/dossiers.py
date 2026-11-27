"""Dossier endpoints (spec §8).

WI-1 skeleton: authentication and header ordering are in place; dossier creation, reads,
refresh and idempotent replay arrive with the dossier work item.
"""
from __future__ import annotations

from starlette.requests import Request
from starlette.responses import Response

from dossier.errors import not_found
from dossier.inputs import authenticate, idempotency_key, query_int
from dossier.responses import JsonResponse
from dossier.store import Store


async def list_dossiers(request: Request) -> Response:
    store: Store = request.app.state.store
    authenticate(request, store.state)
    query_int(request, "limit", 50, 1, 200)
    query_int(request, "offset", 0, 0, None)
    return JsonResponse({"dossiers": [], "has_more": False})


async def get_dossier(request: Request) -> Response:
    store: Store = request.app.state.store
    authenticate(request, store.state)
    raise not_found("no dossier for this domain")


async def create_dossier(request: Request) -> Response:
    store: Store = request.app.state.store
    authenticate(request, store.state)
    idempotency_key(request)
    raise not_found("dossier research is not available yet")


async def refresh_dossier(request: Request) -> Response:
    store: Store = request.app.state.store
    authenticate(request, store.state)
    idempotency_key(request)
    raise not_found("no dossier for this domain")
