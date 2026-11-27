"""In-memory service state.

All mutable data lives in one ``State`` object. Reset (and, later, import) builds a fresh
``State`` and swaps it in with a single assignment. A request handler or background build
takes ``store.state`` once when it starts and works on that object; if a reset swaps the
state meanwhile, its late writes land in the discarded object and can never leak into the
state that follows the reset (spec §3.3).

The service runs one asyncio event loop in one process, so code between two ``await``
points runs atomically; each mutation below is plain synchronous code.
"""
from __future__ import annotations

import secrets
from dataclasses import dataclass, field

from dossier.clock import Clock


@dataclass
class User:
    id: str
    email: str
    display_name: str
    password_hash: str


def email_key(email: str) -> str:
    """Emails are matched case-insensitively."""
    return email.lower()


def new_id(prefix: str) -> str:
    return f"{prefix}_{secrets.token_hex(8)}"


@dataclass
class State:
    users: dict[str, User] = field(default_factory=dict)        # user id -> user
    user_by_email: dict[str, str] = field(default_factory=dict)  # email_key -> user id
    tokens: dict[str, str] = field(default_factory=dict)         # bearer token -> user id

    def add_user(self, user: User) -> None:
        self.users[user.id] = user
        self.user_by_email[email_key(user.email)] = user.id

    def find_by_email(self, email: str) -> User | None:
        user_id = self.user_by_email.get(email_key(email))
        return self.users.get(user_id) if user_id else None

    def issue_token(self, user_id: str) -> str:
        token = secrets.token_urlsafe(32)
        self.tokens[token] = user_id
        return token

    def new_user_id(self) -> str:
        while True:
            candidate = new_id("u")
            if candidate not in self.users:
                return candidate


class Store:
    """The process-wide holder of the current state and the clock."""

    def __init__(self) -> None:
        self.state = State()
        self.clock = Clock()

    def replace(self, state: State) -> None:
        self.state = state
