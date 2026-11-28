"""Dossier endpoints (spec §8).

Write paths follow one order of checks: token (401), ``Idempotency-Key`` (400/422), body is
a JSON object (400), replay or key reuse (200/409), field types (400), field values and
path domain (422), resource (404). Between the replay check and the stored response there
is no ``await``, so each write takes effect once however many arrive together.
"""
from __future__ import annotations

import re
from datetime import datetime
from fractions import Fraction
from typing import Any
from urllib.parse import unquote

from starlette.requests import Request
from starlette.responses import Response

from dossier import idempotency
from dossier.builds import start_build
from dossier.clock import format_rfc3339, parse_date, parse_rfc3339, rfc3339_instant
from dossier.domains import normalise_domain
from dossier.errors import invalid, not_found
from dossier.inputs import authenticate, check_types, idempotency_key, json_object, query_int
from dossier.inputs import required_str
from dossier import timeline
from dossier.research import ALL_FIELDS, Candidate, Candidates, ResearchEngine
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


def _citations(found: tuple[Candidate, ...]) -> list[dict[str, Any]]:
    return [{"url": c.url, "excerpt": c.excerpt, "provider": c.provider} for c in found]


def _fields(dossier: Dossier, candidates: Candidates, built_at: datetime | None,
            until_seq: int | None) -> dict[str, Any]:
    """Every field as the API shows it: the selected value with its status, ``true_from``
    and ``learned_at``, the citations of every candidate with that value, and every
    candidate in rank order (stage 2), each with its ``true_from`` and ``learned_at``.
    ``candidates`` are one build's (the current or an ``as_of`` one), gathered at
    ``built_at``; ``until_seq`` limits the history used to that build (None: all)."""
    retrieved_at = format_rfc3339(built_at)
    fields = {}
    for name in ALL_FIELDS:
        shown = timeline.field_view(name, candidates.get(name, ()))
        selected = {id(c) for c in shown.selected}
        fields[name] = {
            "value": shown.value,
            "status": shown.status,
            "true_from": shown.true_from,
            "learned_at": _selected_learned_at(dossier, name, shown.value, until_seq),
            "citations": _citations(shown.citations),
            "candidates": [
                {**({"title": c.title} if c.title else {}),
                 "value": c.value, "url": c.url, "excerpt": c.excerpt, "provider": c.provider,
                 "kind": c.kind, "published_at": c.published_at, "retrieved_at": retrieved_at,
                 "true_from": c.true_from,
                 "learned_at": format_rfc3339(dossier.first_seen.get(
                     timeline.identity(name, c), built_at)),
                 "selected": id(c) in selected}
                for c in shown.candidates],
        }
    return fields


def _selected_learned_at(dossier: Dossier, name: str, value: Any,
                         until_seq: int | None) -> str | None:
    """The time of the build that made ``value`` the selected value: the latest history
    entry up to that build. Null while the field is unknown."""
    if value is None:
        return None
    for entry in reversed(dossier.history[name]):
        if until_seq is None or entry.build_seq <= until_seq:
            return format_rfc3339(entry.learned_at)
    return None


def _legal_name(dossier: Dossier) -> str | None:
    """The selected legal name, or None."""
    value = dossier.field_view("legal_name").value
    return None if value is None else str(value)


def _detail(dossier: Dossier) -> dict[str, Any]:
    return {
        **_summary(dossier),
        "researched_at": format_rfc3339(dossier.researched_at),
        "spent_units": dossier.spent_units,
        "fields": _fields(dossier, dossier.fields, dossier.researched_at, None),
    }


# Query parameters of the stage-3 reads

_SPACED_OFFSET = re.compile(r"(.*[0-9]{2}:[0-9]{2}:[0-9]{2}(?:\.[0-9]+)?) ([0-9]{2}:[0-9]{2})")


def _as_of(request: Request) -> tuple[str, Fraction] | None:
    """``as_of`` as written (repaired) and as an instant, or None when absent. A form-decoded
    query turns the offset's ``+`` into a space; one space where the offset sign belongs is
    read as ``+`` (ruling G-02)."""
    values = request.query_params.getlist("as_of")
    if not values:
        return None
    text = values[0]
    spaced = _SPACED_OFFSET.fullmatch(text)
    if spaced:
        text = f"{spaced.group(1)}+{spaced.group(2)}"
    moment = rfc3339_instant(text) if parse_rfc3339(text) is not None else None
    if moment is None:
        raise invalid("`as_of` must be an RFC 3339 timestamp with an explicit offset")
    return text, moment


def _keep_served_spend(state: State, dossiers: list[Dossier]) -> None:
    """Before a read shows a running build's spend, put it on disk: after a restart
    spent_units never falls below a figure already served (ruling G-09)."""
    unsaved = [d for d in dossiers if d.build is not None and d.build.spent > d.build.persisted_spent]
    if unsaved:
        state.persist(dossiers=unsaved)


def _dossier_or_404(state: State, raw_domain: str) -> Dossier:
    dossier = state.dossiers.get(_domain_or_422(raw_domain))
    if dossier is None:
        raise not_found("no dossier for this domain")
    return dossier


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
        response = idempotency.remember(state, scope, identity, 200, _summary(dossier))
        state.persist(responses=[scope])
        return response
    dossier = state.add_dossier(domain)
    start_build(state, dossier, received, engine)
    response = idempotency.remember(state, scope, identity, 202, _summary(dossier))
    state.persist(dossiers=[dossier], responses=[scope])  # created, building and answered
    return response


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
    response = idempotency.remember(state, scope, None, 202, _summary(dossier))
    state.persist(dossiers=[dossier], responses=[scope])
    return response


async def get_dossier(request: Request, raw_domain: str) -> Response:
    _, state, _ = _context(request)
    authenticate(request, state)
    as_of = _as_of(request)
    domain = _domain_or_422(raw_domain)
    dossier = state.dossiers.get(domain)
    if dossier is None:
        raise not_found("no dossier for this domain")
    if as_of is None:
        _keep_served_spend(state, [dossier])
        return JsonResponse(_detail(dossier))
    build = timeline.snapshot_build(dossier.builds, as_of[1])
    if build is None:
        raise not_found("no build of this dossier completed ready by as_of")
    return JsonResponse({
        "dossier_id": dossier.id, "domain": dossier.domain, "state": "ready",
        "researched_at": format_rfc3339(build.time),
        "spent_units": dossier.imported_spent + timeline.spent_until(dossier.builds, as_of[1]),
        "fields": _fields(dossier, build.fields, build.time, build.seq),
    })


async def get_values(request: Request, raw_domain: str) -> Response:
    """``GET /dossiers/{domain}/values``: each field's value on the date ``true_at``, by the
    evidence this service had at ``as_of`` (default now)."""
    store, state, _ = _context(request)
    authenticate(request, state)
    raw_true_at = request.query_params.getlist("true_at")
    true_at = parse_date(raw_true_at[0]) if raw_true_at else None
    if true_at is None:
        raise invalid("`true_at` must be a date written YYYY-MM-DD")
    as_of = _as_of(request)
    if as_of is None:
        now = format_rfc3339(store.clock.now())
        assert now is not None
        as_of = (now, timeline.instant(store.clock.now()))
    dossier = _dossier_or_404(state, raw_domain)
    if timeline.snapshot_build(dossier.builds, as_of[1]) is None:
        raise not_found("no build of this dossier completed ready by as_of")
    holding = timeline.holding(dossier.builds, true_at, as_of[1])
    fields = {}
    for name, shown in timeline.all_fields(holding).items():
        fields[name] = {"value": shown.value, "true_from": shown.true_from,
                        "citations": _citations(shown.citations)}
    return JsonResponse({"domain": dossier.domain, "true_at": raw_true_at[0],
                         "as_of": as_of[0], "fields": fields})


async def get_history(request: Request, raw_domain: str) -> Response:
    _, state, _ = _context(request)
    authenticate(request, state)
    dossier = _dossier_or_404(state, raw_domain)
    return JsonResponse({"domain": dossier.domain, "fields": {
        name: [{"type": e.type, "value": e.value, "true_from": e.true_from,
                "learned_at": format_rfc3339(e.learned_at),
                "citations": [{"url": u, "excerpt": x, "provider": p} for u, x, p in e.citations]}
               for e in dossier.history[name]]
        for name in ALL_FIELDS}})


async def list_changes(request: Request) -> Response:
    """``GET /changes``: the change feed, by ``seq`` ascending, after ``since``."""
    _, state, _ = _context(request)
    authenticate(request, state)
    since = query_int(request, "since", 0, 0, None)
    limit = query_int(request, "limit", 50, 1, 200)
    later = [e for e in state.feed if e.seq > since]  # the feed is in seq order
    page = later[:limit]
    return JsonResponse({"changes": [
        {"seq": e.seq, "domain": e.domain, "field": e.field, "type": e.type,
         "from": e.before, "to": e.after, "true_from": e.true_from,
         "learned_at": format_rfc3339(e.learned_at)} for e in page],
        "has_more": len(later) > limit})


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
    _keep_served_spend(state, page)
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
    if len(segments) == 4 and segments[3] == "values" and request.method == "GET":
        return await get_values(request, domain)
    if len(segments) == 4 and segments[3] == "history" and request.method == "GET":
        return await get_history(request, domain)
    raise not_found("no such endpoint")
