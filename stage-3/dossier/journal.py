"""Durable state (stage 3, Restarts): every acknowledged write survives an abrupt stop.

The in-memory ``State`` serves every read; this journal is its copy on disk, a SQLite
database on the container's filesystem in WAL mode with ``synchronous=FULL``, so a
transaction is on disk when ``commit`` returns. Each write handler commits what it changed
in one transaction before it answers, and between the change and the commit there is no
``await``, so the disk never holds a state the service did not have.

What is kept: users, tokens, stored idempotent responses, each dossier (as its stage-3
export, plus the running build's start and the spend already served), the change feed and
its counters, and the clock once reset or ``POST /_test/clock`` has set it. Reset and import
rewrite everything in one transaction. On start the service loads it all; a build that was
running at the stop is closed as a failed build at its own time with what it had spent
(ruling G-09), and the clock reads what it read before (restart only: import never sets it).
"""
from __future__ import annotations

import json
import os
import sqlite3
from datetime import datetime
from typing import Any, Iterable

from dossier.clock import format_rfc3339, parse_rfc3339
from dossier.store import Dossier, IdempotencyScope, State, StoredResponse, User
from dossier.timeline import BuildRecord, FeedEntry

_SCHEMA = """
CREATE TABLE IF NOT EXISTS meta (key TEXT PRIMARY KEY, value TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS users (id TEXT PRIMARY KEY, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS tokens (token TEXT PRIMARY KEY, user_id TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS responses (scope TEXT PRIMARY KEY, doc TEXT NOT NULL);
CREATE TABLE IF NOT EXISTS dossiers (domain TEXT PRIMARY KEY, doc TEXT NOT NULL,
                                     running TEXT);
CREATE TABLE IF NOT EXISTS feed (seq INTEGER PRIMARY KEY, doc TEXT NOT NULL);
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
        self._db.execute("PRAGMA synchronous=FULL")
        self._db.executescript(_SCHEMA)

    # Writes: each one transaction

    def commit(self, state: State, *, users: Iterable[User] = (),
               tokens: Iterable[str] = (), responses: Iterable[IdempotencyScope] = (),
               dossiers: Iterable[Dossier] = (), feed: Iterable[FeedEntry] = (),
               clock: datetime | None = None) -> None:
        """Write what a request changed, with the counters, in one transaction."""
        with _transaction(self._db) as db:
            self._write(db, state, users, tokens, responses, dossiers, feed, clock)

    def replace(self, state: State, clock: datetime | None) -> None:
        """Reset or import: the whole state at once (and the clock for a reset)."""
        with _transaction(self._db) as db:
            for table in ("users", "tokens", "responses", "dossiers", "feed"):
                db.execute(f"DELETE FROM {table}")
            db.execute("DELETE FROM meta WHERE key != 'clock'")
            self._write(db, state, state.users.values(), state.tokens, state.responses,
                        state.dossiers.values(), state.feed, clock)

    def _write(self, db: sqlite3.Connection, state: State, users: Iterable[User],
               tokens: Iterable[str], responses: Iterable[IdempotencyScope],
               dossiers: Iterable[Dossier], feed: Iterable[FeedEntry],
               clock: datetime | None) -> None:
        from dossier.snapshot import dossier_doc, feed_doc  # one shape for disk and export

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
            run = dossier.build
            running = None if run is None else json.dumps(
                {"started_at": format_rfc3339(run.started_at), "spent": run.spent})
            if run is not None:
                run.persisted_spent = run.spent
            db.execute("INSERT OR REPLACE INTO dossiers VALUES (?, ?, ?)",
                       (dossier.domain, json.dumps(dossier_doc(dossier)), running))
        for entry in feed:
            db.execute("INSERT OR REPLACE INTO feed VALUES (?, ?)",
                       (entry.seq, json.dumps(feed_doc(entry))))
        db.execute("INSERT OR REPLACE INTO meta VALUES ('counters', ?)", (json.dumps(
            {"next_seq": state.next_seq, "next_build_seq": state.next_build_seq}),))
        if clock is not None:
            db.execute("INSERT OR REPLACE INTO meta VALUES ('clock', ?)",
                       (format_rfc3339(clock),))

    # Start

    def load(self) -> tuple[State, datetime | None]:
        """The state as last committed, and the clock if it was ever set. A build that was
        running at the stop is closed as failed (and that is committed at once)."""
        from dossier.snapshot import dossier_from_doc, feed_from_doc

        db = self._db
        state = State()
        meta = dict(db.execute("SELECT key, value FROM meta"))
        counters = json.loads(meta.get("counters", "{}"))
        state.next_seq = counters.get("next_seq", 1)
        state.next_build_seq = counters.get("next_build_seq", 1)
        for (doc,) in db.execute("SELECT doc FROM users"):
            state.add_user(User(**json.loads(doc)))
        for token, user_id in db.execute("SELECT token, user_id FROM tokens"):
            state.tokens[token] = user_id
        for scope, doc in db.execute("SELECT scope, doc FROM responses"):
            stored = json.loads(doc)
            state.responses[tuple(json.loads(scope))] = StoredResponse(
                request=stored["request"], status=stored["status"], body=stored["body"])
        interrupted = []
        for doc, running in db.execute("SELECT doc, running FROM dossiers"):
            dossier = dossier_from_doc(json.loads(doc))
            state.dossiers[dossier.domain] = dossier
            if running is not None:
                interrupted.append((dossier, json.loads(running)))
        for (doc,) in db.execute("SELECT doc FROM feed ORDER BY seq"):
            state.feed.append(feed_from_doc(json.loads(doc)))
        for dossier, running in interrupted:
            _close_interrupted(state, dossier, running)
        if interrupted:
            self.commit(state, dossiers=[d for d, _ in interrupted])
        clock = parse_rfc3339(meta["clock"]) if "clock" in meta else None
        return state, clock

    def close(self) -> None:
        self._db.close()


def _close_interrupted(state: State, dossier: Dossier, running: dict[str, Any]) -> None:
    """A build cut off by a stop counts as a failed build at its own time, charged what it
    had spent (ruling G-09); the dossier keeps its last completed build's fields."""
    started = parse_rfc3339(running["started_at"])
    assert started is not None
    dossier.builds.append(BuildRecord(seq=state.next_build_seq, time=started,
                                      outcome="failed", spent=running["spent"]))
    state.next_build_seq += 1
    dossier.spent_completed += running["spent"]
    dossier.outcome = "failed"
    dossier.build = None


class _transaction:
    def __init__(self, db: sqlite3.Connection) -> None:
        self._db = db

    def __enter__(self) -> sqlite3.Connection:
        self._db.execute("BEGIN IMMEDIATE")
        return self._db

    def __exit__(self, kind: Any, *_: Any) -> None:
        self._db.execute("COMMIT" if kind is None else "ROLLBACK")

