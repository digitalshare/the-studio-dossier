"""Dossier endpoints (spec §8).

Write paths follow one order of checks: token (401), ``Idempotency-Key`` (400/422), body is
a JSON object (400), replay or key reuse (200/409), field types (400), field values and
path domain (422), resource (404). Between the replay check and the stored response there
is no ``await``, so each write takes effect once however many arrive together.
"""
from __future__ import annotations

from typing import Any
from urllib.parse import unquote

from starlette.requests import Request
from starlette.responses import Response

from dossier import idempotency
from dossier.builds import start_build
from dossier.clock import format_rfc3339
from dossier.domains import normalise_domain
from dossier.errors import invalid, not_found
from dossier.inputs import authenticate, check_types, idempotency_key, json_object, query_int
from dossier.inputs import required_str
from dossier.research import FIELD_NAMES, ResearchEngine
from dossier.routes import screens
from dossier.responses import JsonResponse
from dossier.store import Dossier, State, Store


def _domain_or_422(raw: str) -> str:
    domain = normalise_domain(raw)
    if domain is None:
        raise invalid("domain is not a valid host name")
    return domain


def _summary(dossier: Dossier) -> dict[str, Any]:
    return {"dossier_id": dossier.id, "domain": dossier.domain, "state": dossier.state}


def _field(dossier: Dossier, name: str) -> dict[str, Any]:
    """A field as the API shows it (stage 2): the selected value, its status, the
    citations of every candidate with that value, and every candidate in rank order."""
    shown = dossier.field_view(name)
    retrieved_at = format_rfc3339(dossier.researched_at)
    selected = shown.candidates[0] if shown.candidates else None
    return {
        "value": shown.value,
        "status": shown.status,
        "citations": [{"url": c.url, "excerpt": c.excerpt, "provider": c.provider}
                      for c in shown.citations],
        "candidates": [{"value": c.value, "url": c.url, "excerpt": c.excerpt,
                        "provider": c.provider, "kind": c.kind,
                        "published_at": c.published_at, "retrieved_at": retrieved_at,
                        "selected": c is selected}
                       for c in shown.candidates],
    }


def _legal_name(dossier: Dossier) -> str | None:
    """The selected legal name, or None."""
    value = dossier.field_view("legal_name").value
    return None if value is None else str(value)


def _detail(dossier: Dossier) -> dict[str, Any]:
    return {
        **_summary(dossier),
        "researched_at": format_rfc3339(dossier.researched_at),
        "spent_units": dossier.spent_units,
        "fields": {name: _field(dossier, name) for name in FIELD_NAMES},
    }


def _context(request: Request) -> tuple[Store, State, ResearchEngine]:
    store: Store = request.app.state.store
    return store, store.state, request.app.state.engine


async def create_dossier(request: Request) -> Response:
    store, state, engine = _context(request)
    authenticate(request, state)
    key = idempotency_key(request)
    body = await json_object(request)
    # Reading the body awaited: a reset, import or clock call may have happened meanwhile,
    # so the request takes effect, and is timed, from here.
    store, state, engine = _context(request)
    received = store.clock.now()
    user_id = authenticate(request, state)

    identity = {"domain": body["domain"]} if "domain" in body else {}
    scope = idempotency.scope_of(request, user_id, key)
    original = idempotency.replay(state, scope, identity)
    if original is not None:
        return original

    check_types(body, {"domain": str})
    domain = _domain_or_422(required_str(body, "domain"))
    dossier = state.dossiers.get(domain)
    if dossier is not None:
        return idempotency.remember(state, scope, identity, 200, _summary(dossier))
    dossier = state.add_dossier(domain)
    start_build(state, dossier, received, engine)
    return idempotency.remember(state, scope, identity, 202, _summary(dossier))


async def refresh_dossier(request: Request, raw_domain: str) -> Response:
    store, state, engine = _context(request)
    received = store.clock.now()
    user_id = authenticate(request, state)
    key = idempotency_key(request)
    # Any body is ignored and plays no part in deciding a replay.
    scope = idempotency.scope_of(request, user_id, key)
    original = idempotency.replay(state, scope, None)
    if original is not None:
        return original

    dossier = state.dossiers.get(_domain_or_422(raw_domain))
    if dossier is None:
        raise not_found("no dossier for this domain")
    if dossier.build is None:
        start_build(state, dossier, received, engine)
    return idempotency.remember(state, scope, None, 202, _summary(dossier))


async def get_dossier(request: Request, raw_domain: str) -> Response:
    _, state, _ = _context(request)
    authenticate(request, state)
    dossier = state.dossiers.get(_domain_or_422(raw_domain))
    if dossier is None:
        raise not_found("no dossier for this domain")
    return JsonResponse(_detail(dossier))


async def list_dossiers(request: Request) -> Response:
    _, state, _ = _context(request)
    authenticate(request, state)
    limit = query_int(request, "limit", 50, 1, 200)
    offset = query_int(request, "offset", 0, 0, None)
    queries = request.query_params.getlist("q")
    needle = queries[0].casefold() if queries else ""

    def matches(dossier: Dossier) -> bool:
        if not needle:
            return True
        legal_name = _legal_name(dossier)
        return needle in dossier.domain.casefold() or (
            legal_name is not None and needle in legal_name.casefold())

    listed = sorted((d for d in state.dossiers.values() if matches(d)), key=lambda d: d.domain)
    page = listed[offset:offset + limit]
    items = [{**_summary(d), "legal_name": _legal_name(d),
              "researched_at": format_rfc3339(d.researched_at), "spent_units": d.spent_units}
             for d in page]
    return JsonResponse({"dossiers": items, "has_more": offset + limit < len(listed)})


async def dossier_path(request: Request) -> Response:
    """``GET /dossiers/{domain}`` (the API, or the screen for a browser),
    ``GET /dossiers/{domain}/evidence`` (a screen) and ``POST /dossiers/{domain}/refresh``,
    routed on the raw
    path so that an encoded ``/`` stays inside the domain segment (and makes it invalid)
    instead of adding a path segment."""
    raw = request.scope.get("raw_path") or request.url.path.encode()
    segments = raw.decode("latin-1").split("/")  # ["", "dossiers", domain, ...]
    if len(segments) < 3 or segments[2] == "":
        raise not_found("no such endpoint")
    domain = unquote(segments[2])
    if len(segments) == 3 and request.method == "GET":
        if screens.wants_html(request):
            return await screens.shell(request)
        return await get_dossier(request, domain)
    if len(segments) == 4 and segments[3] == "evidence" and request.method == "GET":
        return await screens.shell(request)
    if len(segments) == 4 and segments[3] == "refresh" and request.method == "POST":
        return await refresh_dossier(request, domain)
    raise not_found("no such endpoint")
