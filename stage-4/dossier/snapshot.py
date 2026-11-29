"""Export and import of the whole service state (spec §10; stage 3, Upgrades).

The exported ``state`` is plain JSON. A dossier is exported as of its last completed build:
a build still running is left out, so after import the dossier is in the state of its last
completed build, or ``failed`` with every field unknown when none had completed.

A stage-3 export is complete: every completed build (time, outcome, spend, the candidates
and pages of a ready one), each field's history, the change feed, and when each candidate
identity was first gathered, so ``as_of``, ``/values`` and ``/history`` answer after an
import as they did before. It also carries the clock, which import never applies (spec
§10: export and import leave the clock alone).

Import also takes our earlier exports, which hold no builds (ruling C-01, gap S3-UPG): each
dossier becomes one ready build at its ``researched_at`` holding the exported candidates
(one page version per candidate URL), with one ``initial`` history entry per field that
has a value. A stage-2 field is its candidates (``true_from`` from ``published_at``); a
stage-1 field is a value with citations, each becoming one candidate of unknown kind and
time (ruling B-01).
"""
from __future__ import annotations

import logging
from datetime import datetime
from typing import Any

from dossier.clock import format_rfc3339, parse_date, parse_rfc3339, utc_date
from dossier.domains import is_valid_host
from dossier.errors import invalid
from dossier.research import (ALL_FIELDS, EXEC_TITLES, EXECUTIVES, FIELD_NAMES, INTEGER_FIELDS,
                              INVESTORS, KINDS, PROVIDERS, Candidate, Candidates, Pages)
from dossier.research.lineage import is_origin, url_host, usable_url
from dossier.research.selection import field_view, rank
from dossier.research.support import HEADCOUNT_RANGES
from dossier.store import Batch, Dossier, State, StoredResponse, User
from dossier.timeline import (BuildRecord, FeedEntry, HistoryEntry, citations_of, identity)

log = logging.getLogger("dossier.snapshot")

TRACK = "dossier"
FORMAT_VERSION = 1
HISTORY_TYPES = ("initial", "change", "correction")


# Export

def _time(moment: datetime | None) -> str | None:
    return format_rfc3339(moment)


def _candidate_json(candidate: Candidate) -> dict[str, Any]:
    return {**({"title": candidate.title} if candidate.title else {}),
            "value": candidate.value, "url": candidate.url, "excerpt": candidate.excerpt,
            "provider": candidate.provider, "kind": candidate.kind,
            "published_at": candidate.published_at, "true_from": candidate.true_from,
            "origin": candidate.origin}


def _fields_json(fields: Candidates) -> dict[str, Any]:
    return {name: {"candidates": [_candidate_json(c) for c in rank(found)]}
            for name, found in fields.items()}


def _build_json(build: BuildRecord) -> dict[str, Any]:
    return {"seq": build.seq, "time": _time(build.time), "outcome": build.outcome,
            "spent": build.spent, "fields": _fields_json(build.fields),
            "pages": [{"url": url, "true_from": true_from, "provider": provider}
                      for url, (true_from, provider) in build.pages.items()]}


def _history_json(entry: HistoryEntry) -> dict[str, Any]:
    return {"type": entry.type, "value": entry.value, "true_from": entry.true_from,
            "learned_at": _time(entry.learned_at), "build_seq": entry.build_seq,
            "citations": [{"url": u, "excerpt": x, "provider": p} for u, x, p in entry.citations]}


def dossier_doc(dossier: Dossier) -> dict[str, Any]:
    """A dossier as exported (and as the journal keeps it): as of its last completed build."""
    return _dossier_json(dossier)


def build_doc(build: BuildRecord) -> dict[str, Any]:
    return _build_json(build)


def batch_doc(batch: Batch) -> dict[str, Any]:
    return {"id": batch.id, "owner": batch.owner, "budget_units": batch.budget_units,
            "domains": list(batch.domains), "started": list(batch.started),
            "spent_units": batch.spent_completed}


def feed_doc(entry: FeedEntry) -> dict[str, Any]:
    return {"seq": entry.seq, "domain": entry.domain, "field": entry.field, "type": entry.type,
            "from": entry.before, "to": entry.after, "true_from": entry.true_from,
            "learned_at": _time(entry.learned_at)}


def _dossier_json(dossier: Dossier) -> dict[str, Any]:
    return {"id": dossier.id, "domain": dossier.domain, "outcome": dossier.outcome,
            "fields": _fields_json(dossier.fields),
            "researched_at": _time(dossier.researched_at),
            "spent_units": dossier.spent_completed,
            # stage 3
            "imported_spent": dossier.imported_spent,
            "builds": [_build_json(b) for b in dossier.builds],
            "history": {name: [_history_json(e) for e in dossier.history[name]]
                        for name in ALL_FIELDS},
            "first_seen": [{"field": key[0], "value": key[1], "url": key[2], "provider": key[3],
                            "at": _time(at)} for key, at in dossier.first_seen.items()]}


def export_state(state: State, clock_now: datetime | None = None) -> dict[str, Any]:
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
            # stage 3
            "feed": [feed_doc(e) for e in state.feed],
            "next_seq": state.next_seq,
            "next_build_seq": state.next_build_seq,
            "clock": _time(clock_now),  # carried for completeness; import never applies it
            # stage 4: the explicit mark of this shape (ruling H-15), and the batches (a
            # running build is left out, so every exported batch is done)
            "stage": 4,
            "batches": [batch_doc(b) for b in state.batches.values()],
            "next_batch_seq": state.next_batch_seq,
        },
    }


# Import

def _check(condition: bool, message: str) -> None:
    if not condition:
        raise invalid(f"invalid import: {message}")


def _is_str(value: Any) -> bool:
    return isinstance(value, str)


def _is_key(value: Any) -> bool:
    """A string the journal stores as a key column (user id, token, batch id): it must be
    encodable as UTF-8, so no lone surrogate (ruling C-14). Strings kept inside JSON
    documents (an email, a display name) may hold one; they are stored escaped."""
    if not isinstance(value, str):
        return False
    try:
        value.encode("utf-8")
    except UnicodeEncodeError:
        return False
    return True


def _is_int(value: Any) -> bool:
    return isinstance(value, int) and not isinstance(value, bool)


def _list_of_objects(state: dict[str, Any], name: str) -> list[dict[str, Any]]:
    items = state.get(name)
    _check(isinstance(items, list) and all(isinstance(i, dict) for i in items),
           f"`{name}` must be a list of objects")
    return items


def _moment(raw: Any, what: str) -> datetime:
    moment = parse_rfc3339(raw) if _is_str(raw) else None
    _check(moment is not None, what)
    assert moment is not None
    return moment


def _date_or_none(raw: Any, what: str) -> str | None:
    _check(raw is None or (_is_str(raw) and parse_date(raw) is not None), what)
    return raw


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


def _selected(name: str, value: Any) -> Any:
    """A selected value as history and the feed hold it: null, a value of the field, or
    for executives a list of {title, name} in title order, each title once."""
    if value is None:
        return None
    if name == INVESTORS:
        _check(isinstance(value, list) and value and all(_is_str(n) for n in value)
               and value == sorted(set(value)), "investors value must be sorted names")
        for investor in value:
            _value(INVESTORS, investor)
        return value
    if name != EXECUTIVES:
        return _value(name, value)
    _check(isinstance(value, list) and value, "executives value must be a non-empty list")
    titles = []
    for member in value:
        _check(isinstance(member, dict) and set(member) == {"title", "name"}
               and member["title"] in EXEC_TITLES, "executives member")
        _value("ceo", member["name"])
        titles.append(member["title"])
    _check(titles == [t for t in EXEC_TITLES if t in titles], "executives members in title order")
    return value


def _source(raw: Any) -> tuple[str, str, str]:
    _check(isinstance(raw, dict) and _is_str(raw.get("url")) and _is_str(raw.get("excerpt"))
           and _is_str(raw.get("provider")) and raw["provider"] in PROVIDERS,
           "malformed citation or candidate")
    _check(usable_url(raw["url"]), "a citation or candidate URL with no host")  # C-10
    return raw["url"], raw["excerpt"], raw["provider"]


def _candidate(name: str, c: Any, shape: int) -> Candidate:
    url, excerpt, provider = _source(c)
    kind, published = c.get("kind"), c.get("published_at")
    _check(kind is None or (_is_str(kind) and kind in KINDS), "candidate kind")
    _check(published is None or (_is_str(published) and parse_rfc3339(published) is not None),
           "candidate published_at")
    title = c.get("title")
    if name == EXECUTIVES:
        _check(shape >= 3 and title in EXEC_TITLES, "an executives candidate needs its title")
    else:
        _check(title is None, "only executives candidates have a title")
    # A stage-2 candidate's true_from follows from its page's Published time (C-01).
    true_from = (_date_or_none(c.get("true_from"), "candidate true_from") if shape >= 3
                 else utc_date(published))
    # A stage-4 export records each candidate's origin; where an export records none (an
    # earlier one never does), its URL's host stands in (ruling H-14).
    origin = c.get("origin") if shape >= 4 else None
    _check(origin is None or is_origin(origin), "candidate origin")
    origin = origin or url_host(url)
    return Candidate(value=_value("ceo" if title else name, c.get("value")), url=url,
                     excerpt=excerpt, provider=provider, kind=kind, published_at=published,
                     true_from=true_from, title=title, origin=origin)


def _fields_of(shape: int) -> tuple[str, ...]:
    """The fields an export of each shape holds."""
    if shape >= 4:
        return ALL_FIELDS
    return (*FIELD_NAMES, EXECUTIVES) if shape == 3 else FIELD_NAMES


def _candidates(name: str, raw: Any, shape: int) -> tuple[Candidate, ...]:
    """A field's candidates: a stage-2 or stage-3 field's own, or a stage-1 field's value
    and citations (one candidate per cited URL, of unknown kind and time)."""
    _check(name in _fields_of(shape), f"unknown field {name!r}")
    _check(isinstance(raw, dict), "a field must be an object")
    if "candidates" in raw:
        items = raw["candidates"]
        _check(isinstance(items, list), "`candidates` must be a list")
        return tuple(_candidate(name, c, shape) for c in items)
    _check(shape < 3, "a field must hold its candidates")
    value = _value(name, raw.get("value"))
    citations = raw.get("citations")
    _check(isinstance(citations, list) and len(citations) > 0, "a known field needs citations")
    found, urls = [], set()
    for c in citations:
        url, excerpt, provider = _source(c)
        if url not in urls:
            urls.add(url)
            found.append(Candidate(value=value, url=url, excerpt=excerpt, provider=provider,
                                   kind=None, published_at=None, origin=url_host(url)))
    return tuple(found)


def _fields(raw: Any, shape: int) -> Candidates:
    _check(isinstance(raw, dict), "fields must be an object")
    return {name: found for name, f in raw.items() if (found := _candidates(name, f, shape))}


def _dossier_base(raw: dict[str, Any]) -> Dossier:
    _check(_is_str(raw.get("id")) and 0 < len(raw["id"]) <= 64, "dossier id")
    domain = raw.get("domain")
    _check(_is_str(domain) and is_valid_host(domain), "dossier domain")
    outcome = raw.get("outcome")
    _check(outcome is None or outcome in ("ready", "failed"), "dossier outcome")
    researched_at = raw.get("researched_at")
    when = None if researched_at is None else _moment(researched_at, "researched_at")
    spent = raw.get("spent_units")
    _check(_is_int(spent) and spent >= 0, "spent_units")
    return Dossier(id=raw["id"], domain=domain, outcome=outcome, researched_at=when,
                   spent_completed=spent)


def _earlier_dossier(raw: dict[str, Any], state: State) -> Dossier:
    """A dossier from a stage-1 or stage-2 export: one ready build at researched_at (C-01)."""
    dossier = _dossier_base(raw)
    fields = _fields(raw.get("fields"), shape=2)
    _check(dossier.researched_at is not None or not fields,
           "a dossier with candidates needs researched_at (their retrieved_at)")
    dossier.imported_spent = dossier.spent_completed
    if dossier.researched_at is None:
        return dossier
    at = dossier.researched_at
    pages: Pages = {}
    for found in fields.values():
        for c in found:
            pages.setdefault(c.url, (c.true_from, c.provider))
    build = BuildRecord(seq=state.next_build_seq, time=at, outcome="ready", spent=0,
                        fields=fields, pages=pages)
    state.next_build_seq += 1
    dossier.builds.append(build)
    dossier.fields = fields
    for name, found in fields.items():
        for c in found:
            dossier.first_seen.setdefault(identity(name, c), at)  # learned_at = retrieved_at
    for name in ALL_FIELDS:
        shown = field_view(name, fields.get(name, ()))
        if shown.value is not None:
            dossier.history[name].append(HistoryEntry("initial", shown.value, shown.true_from,
                                                      at, citations_of(shown.citations),
                                                      build.seq))
    return dossier


def _stage3_dossier(raw: dict[str, Any], shape: int) -> Dossier:
    """A dossier of a stage-3 or stage-4 export (``shape``), builds and history included."""
    dossier = _dossier_base(raw)
    imported = raw.get("imported_spent")
    _check(_is_int(imported) and 0 <= imported <= dossier.spent_completed, "imported_spent")
    dossier.imported_spent = imported
    builds = raw.get("builds")
    _check(isinstance(builds, list) and all(isinstance(b, dict) for b in builds), "builds")
    last_seq = 0
    for b in builds:
        _check(_is_int(b.get("seq")) and b["seq"] > last_seq, "build seq")
        last_seq = b["seq"]
        _check(b.get("outcome") in ("ready", "failed"), "build outcome")
        _check(_is_int(b.get("spent")) and b["spent"] >= 0, "build spent")
        pages_raw = b.get("pages")
        _check(isinstance(pages_raw, list) and all(isinstance(p, dict) for p in pages_raw),
               "build pages")
        pages: Pages = {}
        for p in pages_raw:
            _check(_is_str(p.get("url")) and p["url"] not in pages
                   and p.get("provider") in PROVIDERS, "build page")
            pages[p["url"]] = (_date_or_none(p.get("true_from"), "page true_from"),
                               p["provider"])
        fields = _fields(b.get("fields"), shape)
        _check(b["outcome"] == "ready" or (not fields and not pages),
               "a failed build gathered nothing")
        dossier.builds.append(BuildRecord(seq=b["seq"], time=_moment(b.get("time"), "build time"),
                                          outcome=b["outcome"], spent=b["spent"],
                                          fields=fields, pages=pages))
    _check(sum(b.spent for b in dossier.builds) + imported == dossier.spent_completed,
           "spent_units must be the builds' total")
    ready = [b for b in dossier.builds if b.outcome == "ready"]
    _check((dossier.researched_at is None) == (not ready)
           and (not ready or ready[-1].time == dossier.researched_at),
           "researched_at must be the last ready build's time")
    dossier.fields = ready[-1].fields if ready else {}
    history = raw.get("history")
    # A stage-3 export has no investors (stage 4, Upgrades): no history entry for them.
    _check(isinstance(history, dict) and set(history) == set(_fields_of(shape)), "history")
    history = {INVESTORS: [], **history}
    seqs = {b.seq for b in dossier.builds}
    for name in ALL_FIELDS:
        entries = history[name]
        _check(isinstance(entries, list), "history entries")
        for e in entries:
            _check(isinstance(e, dict) and e.get("type") in HISTORY_TYPES
                   and _is_int(e.get("build_seq")) and e["build_seq"] in seqs, "history entry")
            citations = e.get("citations")
            _check(isinstance(citations, list), "history citations")
            dossier.history[name].append(HistoryEntry(
                e["type"], _selected(name, e.get("value")),
                _date_or_none(e.get("true_from"), "history true_from"),
                _moment(e.get("learned_at"), "history learned_at"),
                tuple(_source(c) for c in citations), e["build_seq"]))
    first_seen = raw.get("first_seen")
    _check(isinstance(first_seen, list), "first_seen")
    for f in first_seen:
        _check(isinstance(f, dict) and f.get("field") in (*FIELD_NAMES, *EXEC_TITLES, INVESTORS)
               and _is_str(f.get("url")) and f.get("provider") in PROVIDERS
               and (_is_str(f.get("value")) or _is_int(f.get("value"))), "first_seen entry")
        dossier.first_seen[(f["field"], f["value"], f["url"], f["provider"])] = _moment(
            f.get("at"), "first_seen time")
    return dossier


def dossier_from_doc(doc: dict[str, Any]) -> Dossier:
    """A dossier as the journal keeps it (the stage-4 export shape)."""
    return _stage3_dossier(doc, shape=4)


def _issued_later(batch_id: str, next_seq: int) -> bool:
    number = batch_id[2:] if batch_id.startswith("b_") else ""
    return (number.isascii() and number.isdigit() and batch_id == f"b_{int(number)}"
            and int(number) >= next_seq)


def batch_from_doc(b: Any, state: State | None = None, journal: bool = False) -> Batch:
    """A batch of a stage-4 export (or the journal); checked against ``state`` when given.
    The journal is this service's own record: a batch counted past its budget there (every
    billed unit is counted, spec Restarts) loads, logged; an import refuses it."""
    _check(isinstance(b, dict) and _is_key(b.get("id")) and 0 < len(b["id"]) <= 64, "batch id")
    budget, spent = b.get("budget_units"), b.get("spent_units")
    _check(_is_int(budget) and 1 <= budget <= 100_000, "batch budget_units")
    _check(_is_int(spent) and spent >= 0 and (journal or spent <= budget), "batch spent_units")
    if spent > budget:
        log.error("batch %s counts %d units against a budget of %d", b["id"], spent, budget)
    domains, started = b.get("domains"), b.get("started")
    _check(isinstance(domains, list) and 0 < len(domains) <= 50
           and all(_is_str(d) and is_valid_host(d) for d in domains)
           and len(set(domains)) == len(domains), "batch domains")
    _check(isinstance(started, list) and all(d in domains for d in started)
           and len(set(started)) == len(started), "batch started")
    _check(_is_str(b.get("owner")), "batch owner")
    if state is not None:
        _check(b["owner"] in state.users, "batch owner")
        _check(all(d in state.dossiers for d in domains), "batch domains")
    return Batch(id=b["id"], owner=b["owner"], budget_units=budget, domains=list(domains),
                 started=list(started), spent_completed=spent)


def feed_from_doc(e: dict[str, Any]) -> FeedEntry:
    return FeedEntry(e["seq"], e["domain"], e["field"], e["type"],
                     _selected(e["field"], e.get("from")), _selected(e["field"], e.get("to")),
                     _date_or_none(e.get("true_from"), "feed true_from"),
                     _moment(e.get("learned_at"), "feed learned_at"))


def import_state(envelope: dict[str, Any]) -> State:
    """A fresh ``State`` from an export; 422 ``validation_failed`` if it is not a valid one.
    The clock is never read from it."""
    _check(envelope.get("track") == TRACK, "track must be \"dossier\"")
    version = envelope.get("format_version")
    _check(_is_int(version) and version == FORMAT_VERSION, "format_version must be 1")
    raw = envelope.get("state")
    _check(isinstance(raw, dict), "`state` must be an object")

    state = State()
    for u in _list_of_objects(raw, "users"):
        _check(_is_key(u.get("id")) and all(_is_str(u.get(k)) for k in
                                            ("email", "display_name", "password_hash")),
               "malformed user")
        _check(u["id"] not in state.users and state.find_by_email(u["email"]) is None,
               "duplicate user")
        state.add_user(User(id=u["id"], email=u["email"], display_name=u["display_name"],
                            password_hash=u["password_hash"]))
    for t in _list_of_objects(raw, "tokens"):
        _check(_is_key(t.get("token")) and t["token"] != "" and _is_key(t.get("user_id"))
               and t["user_id"] in state.users,
               "malformed token")
        state.tokens[t["token"]] = t["user_id"]
    _check(raw.get("stage", 4) == 4, "`stage` must be 4")
    shape = 4 if "stage" in raw else 3 if "feed" in raw else 2  # H-15
    _check(shape == 4 or ("batches" not in raw and "next_batch_seq" not in raw),
           "only a stage-4 export holds batches")
    stage3 = shape >= 3
    if stage3:
        _check(_is_int(raw.get("next_seq")) and raw["next_seq"] >= 1
               and _is_int(raw.get("next_build_seq")) and raw["next_build_seq"] >= 1,
               "next_seq and next_build_seq")
        state.next_seq, state.next_build_seq = raw["next_seq"], raw["next_build_seq"]
    ids: set[str] = set()
    for d in _list_of_objects(raw, "dossiers"):
        _check(("builds" in d) == stage3, "every dossier of one export has the same shape")
        dossier = _stage3_dossier(d, shape) if stage3 else _earlier_dossier(d, state)
        _check(dossier.id not in ids and dossier.domain not in state.dossiers,
               "duplicate dossier")
        _check(all(b.seq < state.next_build_seq for b in dossier.builds), "build seq")
        ids.add(dossier.id)
        state.dossiers[dossier.domain] = dossier
    if stage3:
        last = 0
        for e in _list_of_objects(raw, "feed"):
            _check(_is_int(e.get("seq")) and last < e["seq"] < state.next_seq
                   and _is_str(e.get("domain")) and e["domain"] in state.dossiers
                   and _is_str(e.get("field")) and e["field"] in ALL_FIELDS
                   and e.get("type") in ("change", "correction"), "feed entry")
            last = e["seq"]
            state.feed.append(feed_from_doc(e))
    if shape == 4:
        seq = raw.get("next_batch_seq")
        _check(_is_int(seq) and seq >= 1, "next_batch_seq")
        state.next_batch_seq = seq
        for b in _list_of_objects(raw, "batches"):
            batch = batch_from_doc(b, state)
            _check(batch.id not in state.batches, "duplicate batch")
            # the service numbers batches b_1, b_2, ...: none may be one it would issue later,
            # or a new batch would take its id and replace it (S4-096)
            _check(not _issued_later(batch.id, seq), "batch id at or after next_batch_seq")
            state.batches[batch.id] = batch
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
