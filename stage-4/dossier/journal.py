"""Durable state (stage 3, Restarts): every acknowledged write survives an abrupt stop.

The in-memory ``State`` serves every read; this journal is its copy on disk, a SQLite
database on the container's filesystem in WAL mode with ``synchronous=NORMAL``: a committed
transaction survives the process being killed (only a power loss could drop the last
ones, which a container stop is not). Each write handler commits what it changed in one
transaction before it answers, and between the change and the commit there is no
``await``, so the disk never holds a state the service did not have. If a commit fails the
process stops, so a restart serves what the disk holds rather than memory it lacks.

What is kept: users, tokens, stored idempotent responses, each dossier (its export without
the builds, plus the running build's start, batch, spend and outstanding units), each
completed build as its own row (written once), the change feed and its counters, batches
(stage 4), and the clock once reset or ``POST /_test/clock`` has set it. A call's units are
saved as outstanding before it is sent and settled with its answer in one write (ruling
H-13). Reset and import rewrite everything in one transaction. On start the service loads
it all; a build that was running at the stop ends ``failed`` at once (ruling H-12): logged
at its own time with what it had spent plus its outstanding units, counted in its dossier
and its batch, its dossier's fields as they were; and the clock reads what it read before
(restart only: import never sets it).
"""
from __future__ import annotations

import json
import logging
import os
import sqlite3
from datetime import datetime
from typing import Any, Iterable

from dossier.clock import format_rfc3339, parse_rfc3339
from dossier.store import Batch, Dossier, IdempotencyScope, State, StoredResponse, User
from dossier.timeline import BuildRecord, FeedEntry

log = logging.getLogger("dossier.journal")

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tokens (token TEXT PRIMARY KEY, user_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS responses (scope TEXT PRIMARY KEY, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dossiers (domain TEXT PRIMARY KEY, doc TEXT NOT NULL,
                                     running TEXT);
CREATE TABLE IF NOT EXISTS builds (domain TEXT NOT NULL, seq INTEGER NOT NULL,
                                   doc TEXT NOT NULL, PRIMARY KEY (domain, seq));
CREATE TABLE IF NOT EXISTS feed (seq INTEGER PRIMARY KEY, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS batches (id TEXT PRIMARY KEY, doc TEXT NOT NULL);
"""


def data_dir() -> str | None:
    """Where the journal lives (``DOSSIER_DATA_DIR``); None keeps state in memory only."""
    return os.environ.get("DOSSIER_DATA_DIR") or None


class Journal:
    def __init__(self, directory: str) -> None:
        os.makedirs(directory, exist_ok=True)
        self._db = sqlite3.connect(os.path.join(directory, "dossier.db"), isolation_level=None,
                                   check_same_thread=False)
        self._db.execute("PRAGMA journal_mode=WAL")
        self._db.execute("PRAGMA synchronous=NORMAL")
        self._db.executescript(_SCHEMA)

    # Writes: each one transaction

    def commit(self, state: State, *, users: Iterable[User] = (),
               tokens: Iterable[str] = (), responses: Iterable[IdempotencyScope] = (),
               dossiers: Iterable[Dossier] = (), feed: Iterable[FeedEntry] = (),
               batches: Iterable[Batch] = (), clock: datetime | None = None) -> None:
        """Write what a request changed, with the counters, in one transaction."""
        with _transaction(self._db) as db:
            self._write(db, state, users, tokens, responses, dossiers, feed, batches, clock)

    def save_spend(self, dossier: Dossier) -> None:
        """A running build's spend and outstanding units (one small update)."""
        if dossier.build is None:
            return
        with _transaction(self._db) as db:
            db.execute("UPDATE dossiers SET running = ? WHERE domain = ?",
                       (_running_doc(dossier), dossier.domain))

    def replace(self, state: State, clock: datetime | None) -> None:
        """Reset or import: the whole state at once (and the clock for a reset)."""
        with _transaction(self._db) as db:
            for table in ("users", "tokens", "responses", "dossiers", "builds", "feed", "batches"):
                db.execute(f"DELETE FROM {table}")
            db.execute("DELETE FROM meta WHERE key != 'clock'")
            self._write(db, state, state.users.values(), state.tokens, state.responses,
                        state.dossiers.values(), state.feed, state.batches.values(), clock)

    def _write(self, db: sqlite3.Connection, state: State, users: Iterable[User],
               tokens: Iterable[str], responses: Iterable[IdempotencyScope],
               dossiers: Iterable[Dossier], feed: Iterable[FeedEntry], batches: Iterable[Batch],
               clock: datetime | None) -> None:
        from dossier.snapshot import batch_doc, build_doc, dossier_doc, feed_doc  # = export

        for user in users:
            db.execute("INSERT OR REPLACE INTO users VALUES (?, ?)", (user.id, json.dumps(
                {"id": user.id, "email": user.email, "display_name": user.display_name,
                 "password_hash": user.password_hash})))
        for token in tokens:
            db.execute("INSERT OR REPLACE INTO tokens VALUES (?, ?)",
                       (token, state.tokens[token]))
        for scope in responses:
            stored = state.responses[scope]
            db.execute("INSERT OR REPLACE INTO responses VALUES (?, ?)", (json.dumps(scope),
                       json.dumps({"request": stored.request, "status": stored.status,
                                   "body": stored.body})))
        for dossier in dossiers:
            running = None if dossier.build is None else _running_doc(dossier)
            doc = dossier_doc(dossier)
            del doc["builds"]  # each build is its own row, written once
            db.execute("INSERT OR REPLACE INTO dossiers VALUES (?, ?, ?)",
                       (dossier.domain, json.dumps(doc), running))
            for build in dossier.builds[dossier.stored_builds:]:
                db.execute("INSERT OR REPLACE INTO builds VALUES (?, ?, ?)",
                           (dossier.domain, build.seq, json.dumps(build_doc(build))))
            dossier.stored_builds = len(dossier.builds)
        for entry in feed:
            db.execute("INSERT OR REPLACE INTO feed VALUES (?, ?)",
                       (entry.seq, json.dumps(feed_doc(entry))))
        for batch in batches:
            db.execute("INSERT OR REPLACE INTO batches VALUES (?, ?)",
                       (batch.id, json.dumps(batch_doc(batch))))
        db.execute("INSERT OR REPLACE INTO meta VALUES ('counters', ?)", (json.dumps(
            {"next_seq": state.next_seq, "next_build_seq": state.next_build_seq,
             "next_batch_seq": state.next_batch_seq}),))
        if clock is not None:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('clock', ?)",
                       (format_rfc3339(clock),))

    # Start

    def load(self) -> tuple[State, datetime | None]:
        """The state as last committed, and the clock if it was ever set. A build that was
        running at the stop is closed as failed (and that is committed at once)."""
        from dossier.snapshot import batch_from_doc, dossier_from_doc, feed_from_doc

        db = self._db
        state = State()
        meta = dict(db.execute("SELECT key, value FROM meta"))
        counters = json.loads(meta.get("counters", "{}"))
        state.next_seq = counters.get("next_seq", 1)
        state.next_build_seq = counters.get("next_build_seq", 1)
        state.next_batch_seq = counters.get("next_batch_seq", 1)
        for (doc,) in db.execute("SELECT doc FROM users"):
            state.add_user(User(**json.loads(doc)))
        for token, user_id in db.execute("SELECT token, user_id FROM tokens"):
            state.tokens[token] = user_id
        for scope, doc in db.execute("SELECT scope, doc FROM responses"):
            stored = json.loads(doc)
            state.responses[tuple(json.loads(scope))] = StoredResponse(
                request=stored["request"], status=stored["status"], body=stored["body"])
        builds: dict[str, list[Any]] = {}
        for domain, doc in db.execute("SELECT domain, doc FROM builds ORDER BY domain, seq"):
            builds.setdefault(domain, []).append(json.loads(doc))
        interrupted = []
        for domain, doc, running in db.execute("SELECT domain, doc, running FROM dossiers"):
            dossier = dossier_from_doc({**json.loads(doc), "builds": builds.get(domain, [])})
            dossier.stored_builds = len(dossier.builds)
            state.dossiers[dossier.domain] = dossier
            if running is not None:
                interrupted.append((dossier, json.loads(running)))
        for (doc,) in db.execute("SELECT doc FROM feed ORDER BY seq"):
            state.feed.append(feed_from_doc(json.loads(doc)))
        for (doc,) in db.execute("SELECT doc FROM batches"):
            batch = batch_from_doc(json.loads(doc), journal=True)
            state.batches[batch.id] = batch
        for dossier, running in interrupted:
            _close_interrupted(state, dossier, running)
        if interrupted:
            self.commit(state, dossiers=[d for d, _ in interrupted],
                        batches=list(state.batches.values()))
        clock = parse_rfc3339(meta["clock"]) if "clock" in meta else None
        return state, clock

    def close(self) -> None:
        self._db.close()


def _running_doc(dossier: Dossier) -> str:
    run = dossier.build
    assert run is not None
    return json.dumps({"started_at": format_rfc3339(run.started_at), "spent": run.spent,
                       "outstanding": run.outstanding, "batch_id": run.batch_id})


def _close_interrupted(state: State, dossier: Dossier, running: dict[str, Any]) -> None:
    """A build cut off by a stop ends ``failed`` (ruling H-12): logged at its own time with
    what it spent plus the units of calls in flight at the stop (H-13: billed or not, they
    are counted, in its dossier and its batch); the dossier's fields stay as they were."""
    started = parse_rfc3339(running["started_at"])
    assert started is not None
    spent = running["spent"] + running.get("outstanding", 0)
    dossier.builds.append(BuildRecord(seq=state.next_build_seq, time=started,
                                      outcome="failed", spent=spent))
    state.next_build_seq += 1
    dossier.spent_completed += spent
    dossier.outcome = "failed"
    dossier.build = None
    batch = state.batches.get(running.get("batch_id") or "")
    if batch is not None:
        # Every unit is reserved against the batch before it is sent, so this stays within
        # its budget. Should a journal hold more, every billed unit is still counted (spec
        # Restarts), loudly, and the journal loads it again (batch_from_doc, journal=True).
        batch.spent_completed += spent
        if batch.spent_completed > batch.budget_units:
            log.error("batch %s counts %d units against a budget of %d after the restart",
                      batch.id, batch.spent_completed, batch.budget_units)


class _transaction:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def __enter__(self) -> sqlite3.Connection:
        try:
            self._db.execute("BEGIN IMMEDIATE")
        except sqlite3.Error:
            log.critical("journal transaction could not start; stopping", exc_info=True)
            os._exit(70)
        return self._db

    def __exit__(self, kind: Any, *_: Any) -> None:
        try:
            self._db.execute("COMMIT" if kind is None else "ROLLBACK")
        except sqlite3.Error:
            # Memory already holds a change the disk does not: stop, and let the restart
            # serve what the disk holds.
            log.critical("journal commit failed; stopping", exc_info=True)
            os._exit(70)
        if kind is not None and issubclass(kind, sqlite3.Error):
            log.critical("journal write failed; stopping")
            os._exit(70)

