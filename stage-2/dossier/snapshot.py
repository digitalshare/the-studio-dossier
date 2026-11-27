"""Export and import of the whole service state (spec §10).

The exported ``state`` is plain JSON. A dossier is exported as of its last completed build:
a build still running is left out (its spend, outcome and fields are not yet the
dossier's), so after import the dossier is in the state of its last completed build, or
``failed`` with every field unknown when none had completed.

A field is exported as its candidates. Import also takes the stage-1 shape, where a field
is a value with citations: each citation becomes one candidate (one per URL), of unknown
kind and without a publication time (stage 2, upgrade; ruling B-01). That export holds no
other served text, so values the stage-1 build saw but did not cite are not recovered.
"""
from __future__ import annotations

from typing import Any

from dossier.clock import format_rfc3339, parse_rfc3339
from dossier.domains import is_valid_host
from dossier.errors import invalid
from dossier.research import FIELD_NAMES, INTEGER_FIELDS, KINDS, PROVIDERS, Candidate
from dossier.research.selection import rank
from dossier.research.support import HEADCOUNT_RANGES
from dossier.store import Dossier, State, StoredResponse, User

TRACK = "dossier"
FORMAT_VERSION = 1


# Export

def _candidate_json(candidate: Candidate) -> dict[str, Any]:
    return {"value": candidate.value, "url": candidate.url, "excerpt": candidate.excerpt,
            "provider": candidate.provider, "kind": candidate.kind,
            "published_at": candidate.published_at}


def _dossier_json(dossier: Dossier) -> dict[str, Any]:
    return {"id": dossier.id, "domain": dossier.domain, "outcome": dossier.outcome,
            "fields": {name: {"candidates": [_candidate_json(c) for c in rank(found)]}
                       for name, found in dossier.fields.items()},
            "researched_at": format_rfc3339(dossier.researched_at),
            "spent_units": dossier.spent_completed}


def export_state(state: State) -> dict[str, Any]:
    """A snapshot of ``state``, built synchronously, so no write can interleave."""
    return {
        "track": TRACK,
        "format_version": FORMAT_VERSION,
        "state": {
            "users": [{"id": u.id, "email": u.email, "display_name": u.display_name,
                       "password_hash": u.password_hash} for u in state.users.values()],
            "tokens": [{"token": t, "user_id": uid} for t, uid in state.tokens.items()],
            "dossiers": [_dossier_json(d) for d in state.dossiers.values()],
            "responses": [{"user_id": scope[0], "key": scope[1], "method": scope[2],
                           "path": scope[3], "request": r.request, "status": r.status,
                           "body": r.body} for scope, r in state.responses.items()],
        },
    }


# Import

def _check(condition: bool, message: str) -> None:
    if not condition:
        raise invalid(f"invalid import: {message}")


def _is_str(value: Any) -> bool:
    return isinstance(value, str)


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _list_of_objects(state: dict[str, Any], name: str) -> list[dict[str, Any]]:
    items = state.get(name)
    _check(isinstance(items, list) and all(isinstance(i, dict) for i in items),
           f"`{name}` must be a list of objects")
    return items


HEADCOUNT_LABELS = frozenset(label for _, _, label in HEADCOUNT_RANGES)


def _value(name: str, value: Any) -> Any:
    if name in INTEGER_FIELDS:
        _check(_is_int(value), f"`{name}` must be an integer")
    else:
        _check(_is_str(value) and value != "" and value == value.strip(),
               f"`{name}` must be a non-empty string without surrounding whitespace")
        if name == "headcount_range":
            _check(value in HEADCOUNT_LABELS, "`headcount_range` must be one of the ranges")
    return value


def _source(raw: Any) -> tuple[str, str, str]:
    _check(isinstance(raw, dict) and _is_str(raw.get("url")) and _is_str(raw.get("excerpt"))
           and _is_str(raw.get("provider")) and raw["provider"] in PROVIDERS,
           "malformed citation or candidate")
    return raw["url"], raw["excerpt"], raw["provider"]


def _candidates(name: str, raw: Any) -> tuple[Candidate, ...]:
    """A field's candidates from a stage-2 export, or from a stage-1 export's value and
    citations (one candidate per cited URL, of unknown kind and time)."""
    _check(name in FIELD_NAMES, f"unknown field {name!r}")
    _check(isinstance(raw, dict), "a field must be an object")
    if "candidates" in raw:
        items = raw["candidates"]
        _check(isinstance(items, list), "`candidates` must be a list")
        found = []
        for c in items:
            url, excerpt, provider = _source(c)
            kind, published = c.get("kind"), c.get("published_at")
            _check(kind is None or (_is_str(kind) and kind in KINDS), "candidate kind")
            _check(published is None or (_is_str(published)
                                         and parse_rfc3339(published) is not None),
                   "candidate published_at")
            found.append(Candidate(value=_value(name, c.get("value")), url=url,
                                   excerpt=excerpt, provider=provider, kind=kind,
                                   published_at=published))
        return tuple(found)
    value = _value(name, raw.get("value"))
    citations = raw.get("citations")
    _check(isinstance(citations, list) and len(citations) > 0, "a known field needs citations")
    found, urls = [], set()
    for c in citations:
        url, excerpt, provider = _source(c)
        if url not in urls:
            urls.add(url)
            found.append(Candidate(value=value, url=url, excerpt=excerpt, provider=provider,
                                   kind=None, published_at=None))
    return tuple(found)


def _dossier(raw: dict[str, Any]) -> Dossier:
    _check(_is_str(raw.get("id")) and 0 < len(raw["id"]) <= 64, "dossier id")
    domain = raw.get("domain")
    _check(_is_str(domain) and is_valid_host(domain), "dossier domain")
    outcome = raw.get("outcome")
    _check(outcome is None or outcome in ("ready", "failed"), "dossier outcome")
    fields = raw.get("fields")
    _check(isinstance(fields, dict), "dossier fields")
    researched_at = raw.get("researched_at")
    when = None
    if researched_at is not None:
        when = parse_rfc3339(researched_at) if _is_str(researched_at) else None
        _check(when is not None, "researched_at")
    spent = raw.get("spent_units")
    _check(_is_int(spent) and spent >= 0, "spent_units")
    parsed = {name: found for name, f in fields.items() if (found := _candidates(name, f))}
    _check(when is not None or not parsed,
           "a dossier with candidates needs researched_at (their retrieved_at)")
    return Dossier(id=raw["id"], domain=domain, outcome=outcome,
                   fields=parsed,
                   researched_at=when, spent_completed=spent)


def import_state(envelope: dict[str, Any]) -> State:
    """A fresh ``State`` from an export; 422 ``validation_failed`` if it is not a valid one."""
    _check(envelope.get("track") == TRACK, "track must be \"dossier\"")
    version = envelope.get("format_version")
    _check(_is_int(version) and version == FORMAT_VERSION, "format_version must be 1")
    raw = envelope.get("state")
    _check(isinstance(raw, dict), "`state` must be an object")

    state = State()
    for u in _list_of_objects(raw, "users"):
        _check(all(_is_str(u.get(k)) for k in ("id", "email", "display_name", "password_hash")),
               "malformed user")
        _check(u["id"] not in state.users and state.find_by_email(u["email"]) is None,
               "duplicate user")
        state.add_user(User(id=u["id"], email=u["email"], display_name=u["display_name"],
                            password_hash=u["password_hash"]))
    for t in _list_of_objects(raw, "tokens"):
        _check(_is_str(t.get("token")) and t["token"] != "" and _is_str(t.get("user_id"))
               and t["user_id"] in state.users,
               "malformed token")
        state.tokens[t["token"]] = t["user_id"]
    ids: set[str] = set()
    for d in _list_of_objects(raw, "dossiers"):
        dossier = _dossier(d)
        _check(dossier.id not in ids and dossier.domain not in state.dossiers,
               "duplicate dossier")
        ids.add(dossier.id)
        state.dossiers[dossier.domain] = dossier
    for r in _list_of_objects(raw, "responses"):
        scope = (r.get("user_id"), r.get("key"), r.get("method"), r.get("path"))
        _check(all(_is_str(p) for p in scope) and scope[0] in state.users
               and 0 < len(scope[1]) <= 255, "malformed idempotent response")
        _check(_is_int(r.get("status")) and 200 <= r["status"] < 300
               and isinstance(r.get("body"), dict) and "request" in r,
               "malformed idempotent response")
        state.responses[scope] = StoredResponse(request=r["request"], status=r["status"],
                                                body=r["body"])
    return state
