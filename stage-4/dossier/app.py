"""The HTTP application: route table and error handling.

Every error leaves through ``error_response`` so all 4xx/5xx bodies share the §5 envelope.
"""
from __future__ import annotations

import logging

from starlette.applications import Starlette
from starlette.convertors import Convertor, register_url_convertor
from starlette.exceptions import HTTPException
from starlette.middleware import Middleware
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Mount, Route
from starlette.staticfiles import StaticFiles
from starlette.types import ASGIApp, Message, Receive, Scope, Send

from dossier.errors import ApiError, error_response
from dossier.journal import Journal, data_dir
from dossier.research import ResearchEngine, default_engine
from dossier.routes import auth, batches, control, dossiers, screens
from dossier.store import Store

log = logging.getLogger("dossier")


async def _api_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, ApiError)
    return error_response(exc.status, exc.code, exc.message)


async def _http_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, HTTPException)
    if exc.status_code in (404, 405):  # unknown route or method: not an endpoint
        return error_response(404, "not_found", "no such endpoint")
    return error_response(400, "malformed_request", str(exc.detail))


class _Guard:
    """Last line of defence for spec §5 ("requests must not produce 5xx"): an exception no
    handler expected still gets an envelope response instead of a 500 or a dropped
    connection. Whatever reaches here was triggered by an unusual request, so it is
    answered as one that could not be processed."""

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] != "http":
            await self.app(scope, receive, send)
            return
        started = False

        async def tracking_send(message: Message) -> None:
            nonlocal started
            if message["type"] == "http.response.start":
                started = True
            await send(message)

        try:
            await self.app(scope, receive, tracking_send)
        except Exception:  # noqa: BLE001
            log.exception("unhandled error on %s %s", scope.get("method"), scope.get("path"))
            if not started:
                response = error_response(400, "malformed_request",
                                          "the request could not be processed")
                await response(scope, receive, send)


class _AnythingConvertor(Convertor[str]):
    """Like ``path`` but also across line breaks, so that a decoded ``%0A`` in a dossier
    path reaches the handler (which validates the domain) instead of missing the route."""
    regex = "(?s:.*)"

    def convert(self, value: str) -> str:
        return value

    def to_string(self, value: str) -> str:
        return value


register_url_convertor("anything", _AnythingConvertor())


def create_app(engine: ResearchEngine | None = None) -> Starlette:
    """The application; ``engine`` replaces the provider-backed research engine (tests)."""
    routes = [
        Route("/health", control.health, methods=["GET"]),
        Route("/", screens.shell, methods=["GET"]),
        Route("/login", screens.shell, methods=["GET"]),
        Route("/signup", screens.shell, methods=["GET"]),
        Route("/contested", screens.shell, methods=["GET"]),
        Mount("/static", StaticFiles(directory=screens.WEB / "static"), name="static"),
        Route("/_test/reset", control.reset, methods=["POST"]),
        Route("/_test/clock", control.set_clock, methods=["POST"]),
        Route("/_test/export", control.export, methods=["GET"]),
        Route("/_test/import", control.import_, methods=["POST"]),
        Route("/auth/signup", auth.signup, methods=["POST"]),
        Route("/auth/login", auth.login, methods=["POST"]),
        Route("/dossiers", dossiers.list_dossiers, methods=["GET"]),
        Route("/dossiers", dossiers.create_dossier, methods=["POST"]),
        Route("/changes", dossiers.list_changes, methods=["GET"]),
        Route("/batches", batches.create_batch, methods=["POST"]),
        Route("/batches/{batch_id}", batches.get_batch, methods=["GET"]),
        Route("/dossiers/{rest:anything}", dossiers.dossier_path, methods=["GET", "POST"]),
    ]
    app = Starlette(
        routes=routes,
        exception_handlers={ApiError: _api_error, HTTPException: _http_error},
        middleware=[Middleware(_Guard)],
    )
    app.router.redirect_slashes = False  # "/health/" is an unknown route, not a redirect
    directory = data_dir()
    app.state.store = Store(Journal(directory) if directory else None)
    app.state.engine = engine if engine is not None else default_engine()
    return app
