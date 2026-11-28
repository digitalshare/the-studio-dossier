"""Signup and login (spec §6)."""
from __future__ import annotations

import re

from starlette.requests import Request
from starlette.responses import Response

from dossier.errors import ApiError, invalid, unauthenticated
from dossier.inputs import check_types, json_object, required_str
from dossier.passwords import hash_password, verify_password
from dossier.responses import JsonResponse
from dossier.store import Store, User

# `local@domain`: one `@`, both sides non-empty, no whitespace.
_EMAIL = re.compile(r"[^@\s]+@[^@\s]+")
_FIELDS = {"email": str, "password": str, "display_name": str}


def _session(user: User, token: str) -> dict[str, str]:
    return {"user_id": user.id, "display_name": user.display_name, "token": token}


async def signup(request: Request) -> Response:
    store: Store = request.app.state.store
    body = await json_object(request)
    check_types(body, _FIELDS)
    email = required_str(body, "email")
    password = required_str(body, "password")
    display_name = required_str(body, "display_name")
    if not _EMAIL.fullmatch(email):
        raise invalid("`email` must be of the form local@domain")
    if len(password) < 8:
        raise invalid("`password` must be at least 8 characters")
    if display_name == "" or len(display_name) > 100:
        raise invalid("`display_name` must be 1 to 100 characters")

    state = store.state
    if state.find_by_email(email) is not None:
        raise ApiError(409, "email_taken", "email already registered")
    password_hash = await hash_password(password)
    # Re-check after the await: a concurrent signup may have taken the email meanwhile.
    if state.find_by_email(email) is not None:
        raise ApiError(409, "email_taken", "email already registered")
    user = User(id=state.new_user_id(), email=email, display_name=display_name,
                password_hash=password_hash)
    state.add_user(user)
    token = state.issue_token(user.id)
    state.persist(users=[user], tokens=[token])
    return JsonResponse(_session(user, token), status_code=201)


async def login(request: Request) -> Response:
    store: Store = request.app.state.store
    body = await json_object(request)
    check_types(body, {"email": str, "password": str})
    email = required_str(body, "email")
    password = required_str(body, "password")

    state = store.state
    user = state.find_by_email(email)
    if user is None or not await verify_password(password, user.password_hash):
        raise unauthenticated("wrong email or password")
    token = state.issue_token(user.id)
    state.persist(tokens=[token])
    return JsonResponse(_session(user, token))
