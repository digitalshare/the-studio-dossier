"""The browser screens (stage 2): one HTML shell, rendered in the browser from the JSON API.

The shell holds no data and needs no sign-in; the scripts read the API with the user's
bearer token. ``/dossiers/{domain}`` is shared with the API: a request whose ``Accept``
lists ``text/html`` (with a q above 0) gets the shell, any other the JSON (ruling B-13).
"""
from __future__ import annotations

from pathlib import Path

from starlette.requests import Request
from starlette.responses import HTMLResponse, Response

WEB = Path(__file__).resolve().parent.parent / "web"
_SHELL = (WEB / "shell.html").read_text(encoding="utf-8")


def wants_html(request: Request) -> bool:
    """Whether the request's Accept header lists text/html with a quality above 0."""
    for part in request.headers.get("accept", "").split(","):
        media, *params = (p.strip() for p in part.split(";"))
        if media.lower() != "text/html":
            continue
        quality = 1.0
        for param in params:
            name, _, value = param.partition("=")
            if name.strip().lower() == "q":
                try:
                    quality = float(value)
                except ValueError:
                    quality = 0.0
        if quality > 0:
            return True
    return False


async def shell(request: Request) -> Response:
    return HTMLResponse(_SHELL, headers={"Cache-Control": "no-store"})
