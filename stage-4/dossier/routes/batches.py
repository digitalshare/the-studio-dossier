"""Batches (stage 4): several companies researched under one shared budget.

``POST /batches`` is the third idempotent write path (spec §7). It follows the order of
checks of the other write paths: token (401), ``Idempotency-Key`` (400/422), body is a JSON
object (400), replay or key reuse (200/409), field types (400: ``domains`` not an array of
strings), field values (422; ``budget_units`` that is not a JSON integer is 422 whatever
its type, ruling H-07). Between the replay check and the stored response there is no
``await``, so a batch, and each dossier it creates, is created once however many identical
requests arrive together.
"""
from __future__ import annotations

from typing import Any

from starlette.requests import Request
from starlette.responses import Response

from dossier import idempotency
from dossier.builds import start_build
from dossier.domains import normalise_domain
from dossier.errors import invalid, malformed, not_found
from dossier.inputs import authenticate, idempotency_key, json_object
from dossier.research.pool import BudgetPool
from dossier.responses import JsonResponse
from dossier.store import Batch, State

MAX_DOMAINS = 50
MAX_BUDGET = 100_000
_MISSING = object()


def _domains(body: dict[str, Any]) -> list[str]:
    raw = body.get("domains", _MISSING)
    if raw is _MISSING:
        raise invalid("`domains` is required")
    if not 1 <= len(raw) <= MAX_DOMAINS:
        raise invalid(f"`domains` must hold 1 to {MAX_DOMAINS} entries")
    domains = []
    for entry in raw:
        domain = normalise_domain(entry)
        if domain is None:
            raise invalid(f"{entry!r} is not a valid domain")
        if domain in domains:
            raise invalid(f"{domain} is listed twice")
        domains.append(domain)
    return domains


def _budget(body: dict[str, Any]) -> int:
    value = body.get("budget_units", _MISSING)
    # A JSON integer literal only: true, 1.5, 1.0, 1e2, "1" and null are all 422 (H-07).
    if value is _MISSING or isinstance(value, bool) or not isinstance(value, int):
        raise invalid("`budget_units` must be an integer")
    if not 1 <= value <= MAX_BUDGET:
        raise invalid(f"`budget_units` must be from 1 to {MAX_BUDGET}")
    return value


def batch_body(state: State, batch: Batch) -> dict[str, Any]:
    return {"batch_id": batch.id, "state": state.batch_state(batch),
            "budget_units": batch.budget_units, "spent_units": state.batch_spent(batch),
            "dossiers": [{"domain": d, "state": state.dossiers[d].state} for d in batch.domains]}


async def create_batch(request: Request) -> Response:
    store = request.app.state.store
    authenticate(request, store.state)
    key = idempotency_key(request)
    body = await json_object(request)
    # Reading the body awaited: the request takes effect, and is timed, from here.
    store, engine = request.app.state.store, request.app.state.engine
    state = store.state
    received = store.clock.now()
    user_id = authenticate(request, state)

    identity = {name: body[name] for name in ("domains", "budget_units") if name in body}
    scope = idempotency.scope_of(request, user_id, key)
    original = idempotency.replay(state, scope, identity)
    if original is not None:
        return original

    raw = body.get("domains", _MISSING)
    if raw is not _MISSING and not (isinstance(raw, list) and all(isinstance(d, str) for d in raw)):
        raise malformed("`domains` must be an array of strings")
    domains = _domains(body)
    budget = _budget(body)

    new = [d for d in domains if d not in state.dossiers]  # existing ones cost it nothing
    batch = Batch(id=f"b_{state.next_batch_seq}", owner=user_id, budget_units=budget,
                  domains=domains, started=new, pool=BudgetPool(budget, len(new)))
    state.next_batch_seq += 1
    state.batches[batch.id] = batch
    created = []
    for domain in new:
        dossier = state.add_dossier(domain)
        batch.pool.join(domain)
        start_build(state, dossier, received, engine, batch)
        created.append(dossier)
    response = idempotency.remember(state, scope, identity, 202, batch_body(state, batch))
    state.persist(dossiers=created, responses=[scope], batches=[batch])
    return response


async def get_batch(request: Request) -> Response:
    state = request.app.state.store.state
    user_id = authenticate(request, state)
    batch = state.batches.get(request.path_params["batch_id"])
    if batch is None or batch.owner != user_id:
        raise not_found("no such batch")
    return JsonResponse(batch_body(state, batch))
