"""In-memory service state.

All mutable data lives in one ``State`` object. Reset and import build a fresh ``State`` and
swap it in with a single assignment, cancelling the builds of the state they replace. A
request handler or background build takes ``store.state`` once when it starts and works on
that object; if the state is swapped meanwhile, its late writes land in the discarded object
and can never leak into the state that follows (spec §3.3, §10).

The service runs one asyncio event loop in one process, so code between two ``await``
points runs atomically; each mutation below is plain synchronous code.
"""
from __future__ import annotations

import asyncio
import secrets
from dataclasses import dataclass, field
from datetime import datetime
from typing import Any

from dossier.clock import Clock
from dossier.research import ALL_FIELDS, Candidates
from dossier.research.pool import BudgetPool
from dossier.research.selection import FieldView, field_view
from dossier.timeline import BuildRecord, FeedEntry, HistoryEntry


@dataclass
class User:
    id: str
    email: str
    display_name: str
    password_hash: str


@dataclass
class RunningBuild:
    started_at: datetime  # the build's time: the clock when its request was received
    spent: int = 0        # units of the provider calls this build has made so far
    batch_id: str | None = None  # the batch that started it (stage 4), if any
    outstanding: int = 0  # units of its calls sent and not yet answered (ruling H-13)


@dataclass
class Dossier:
    id: str
    domain: str
    # The outcome of the latest completed build, or None before the first one completes.
    outcome: str | None = None
    # The candidates of the last build that completed ready (or were imported);
    # a missing field has none and is unknown.
    fields: Candidates = field(default_factory=dict)
    researched_at: datetime | None = None
    spent_completed: int = 0  # units spent by builds that have completed
    build: RunningBuild | None = None
    # Stage 3: every completed build, in build order; each field's history; when each
    # candidate identity (timeline.identity) was first gathered.
    builds: list[BuildRecord] = field(default_factory=list)
    history: dict[str, list[HistoryEntry]] = field(
        default_factory=lambda: {name: [] for name in ALL_FIELDS})
    first_seen: dict[tuple, datetime] = field(default_factory=dict)
    # Units spent before the kept builds (state imported without its builds); counted in
    # every as_of total.
    imported_spent: int = 0
    stored_builds: int = 0  # how many of ``builds`` the journal already holds

    @property
    def state(self) -> str:
        if self.build is not None:
            return "building"
        return self.outcome or "failed"

    @property
    def spent_units(self) -> int:
        return self.spent_completed + (self.build.spent if self.build else 0)

    def field_view(self, name: str) -> FieldView:
        """The field as the selection rule shows it."""
        return field_view(name, self.fields.get(name, ()))

    def has_ready_build(self) -> bool:
        return any(b.outcome == "ready" for b in self.builds)


@dataclass
class Batch:
    """Stage 4: companies researched under one shared budget. ``started`` are the domains
    whose first build the batch started; ``spent_completed`` is what those builds that have
    ended cost (a running one's spend is its dossier's, see ``State.batch_spent``)."""
    id: str
    owner: str
    budget_units: int
    domains: list[str]
    started: list[str]
    spent_completed: int = 0
    pool: BudgetPool | None = field(default=None, compare=False, repr=False)  # while running


@dataclass
class StoredResponse:
    """A completed idempotent request (spec §7): what was asked and what was answered."""
    request: Any  # the request's identity: the known body fields, as a JSON value
    status: int
    body: dict[str, Any]


# (user id, Idempotency-Key, method, path as sent)
IdempotencyScope = tuple[str, str, str, str]


def _new_id(prefix: str, taken: dict[str, Any]) -> str:
    while True:
        candidate = f"{prefix}_{secrets.token_hex(8)}"
        if candidate not in taken:
            return candidate


@dataclass
class State:
    users: dict[str, User] = field(default_factory=dict)        # user id -> user
    user_by_email: dict[str, str] = field(default_factory=dict)  # email, exactly -> user id
    tokens: dict[str, str] = field(default_factory=dict)         # bearer token -> user id
    dossiers: dict[str, Dossier] = field(default_factory=dict)   # normalised domain -> dossier
    responses: dict[IdempotencyScope, StoredResponse] = field(default_factory=dict)
    tasks: set[asyncio.Task[None]] = field(default_factory=set)  # running builds
    feed: list[FeedEntry] = field(default_factory=list)  # in seq order
    next_seq: int = 1         # the change feed's next seq
    next_build_seq: int = 1   # the next completed build's place in build order
    batches: dict[str, Batch] = field(default_factory=dict)  # batch id -> batch (stage 4)
    next_batch_seq: int = 1
    # The journal (dossier.journal.Journal) while this state is the service's; None for a
    # state that was replaced, so its late writes never reach the disk.
    journal: Any = None

    def persist(self, **changed: Any) -> None:
        """Commit what a request changed to the journal, if there is one (see journal.py)."""
        if self.journal is not None:
            self.journal.commit(self, **changed)

    # Users and tokens

    def add_user(self, user: User) -> None:
        self.users[user.id] = user
        self.user_by_email[user.email] = user.id

    def find_by_email(self, email: str) -> User | None:
        user_id = self.user_by_email.get(email)
        return self.users.get(user_id) if user_id else None

    def issue_token(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        self.tokens[token] = user_id
        return token

    def new_user_id(self) -> str:
        return _new_id("u", self.users)

    # Dossiers

    def add_dossier(self, domain: str) -> Dossier:
        taken = {d.id: d for d in self.dossiers.values()}
        dossier = Dossier(id=_new_id("d", taken), domain=domain)
        self.dossiers[domain] = dossier
        return dossier

    def _batch_runs(self, batch: Batch) -> list[RunningBuild]:
        return [d.build for domain in batch.started if (d := self.dossiers.get(domain))
                and d.build is not None and d.build.batch_id == batch.id]

    def batch_state(self, batch: Batch) -> str:
        """``running`` while any build the batch started runs, then ``done`` (H-11)."""
        return "running" if self._batch_runs(batch) else "done"

    def batch_spent(self, batch: Batch) -> int:
        """What the batch's builds' calls cost: those that ended, and those still running
        (settled units only, so it never falls)."""
        return batch.spent_completed + sum(run.spent for run in self._batch_runs(batch))

    def cancel_builds(self) -> None:
        for task in list(self.tasks):
            task.cancel()


class Store:
    """The process-wide holder of the current state and the clock (and the journal that
    keeps both on disk, when there is one)."""

    def __init__(self, journal: Any = None) -> None:
        self.state = State()
        self.clock = Clock()
        self.journal = journal
        if journal is not None:
            self.state, clock = journal.load()
            if clock is not None:
                self.clock.set(clock)  # a restart restores the clock (never an import)
            self.state.journal = journal

    def replace(self, state: State, clock: datetime | None = None) -> None:
        """Reset (which also sets the clock) or import (which never does): durable as a
        whole before it takes effect."""
        if self.journal is not None:
            self.journal.replace(state, clock)
        old, self.state = self.state, state
        state.journal, old.journal = self.journal, None
        if clock is not None:
            self.clock.set(clock)
        old.cancel_builds()

