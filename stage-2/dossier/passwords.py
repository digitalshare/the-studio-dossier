"""Password hashing with scrypt (spec §6: no plaintext storage).

Parameters are sized for the resource limits: n=2**14, r=8 is 16 MiB and a few tens of
milliseconds per hash, so 50 concurrent logins stay well inside 3 GiB and the 5 s request
timeout, and a reset seeding 100 users well inside 10 s, on 2 vCPU. Each hash records its
parameters, so they can change without breaking stored hashes. Hashing runs in a worker thread so the event loop keeps serving.
"""
from __future__ import annotations

import base64
import hashlib
import hmac
import os

from starlette.concurrency import run_in_threadpool

_N, _R, _P, _LEN = 2**14, 8, 1, 32
_MAXMEM = 64 * 1024 * 1024


def _derive(password: str, salt: bytes, n: int, r: int, p: int) -> bytes:
    return hashlib.scrypt(password.encode("utf-8", "surrogatepass"), salt=salt, n=n, r=r, p=p,
                          maxmem=_MAXMEM, dklen=_LEN)


def hash_password_sync(password: str) -> str:
    salt = os.urandom(16)
    digest = _derive(password, salt, _N, _R, _P)
    b64 = base64.b64encode
    return f"scrypt${_N}${_R}${_P}${b64(salt).decode()}${b64(digest).decode()}"


def verify_password_sync(password: str, stored: str) -> bool:
    try:
        scheme, n, r, p, salt, digest = stored.split("$")
        if scheme != "scrypt":
            return False
        expected = base64.b64decode(digest)
        actual = _derive(password, base64.b64decode(salt), int(n), int(r), int(p))
    except (ValueError, TypeError):
        return False
    return hmac.compare_digest(actual, expected)


async def hash_password(password: str) -> str:
    return await run_in_threadpool(hash_password_sync, password)


async def verify_password(password: str, stored: str) -> bool:
    return await run_in_threadpool(verify_password_sync, password, stored)
