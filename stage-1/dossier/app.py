"""The HTTP application: route table and error handling.

Every error leaves through ``error_response`` so all 4xx/5xx bodies share the §5 envelope.
"""
from __future__ import annotations

import logging

from starlette.applications import Starlette
from starlette.exceptions import HTTPException
from starlette.requests import Request
from starlette.responses import Response
from starlette.routing import Route

from dossier.errors import ApiError, error_response
from dossier.routes import auth, control, dossiers
from dossier.store import Store

log = logging.getLogger("dossier")

_HTTP_CODES = {404: "not_found", 405: "method_not_allowed"}


async def _api_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, ApiError)
    return error_response(exc.status, exc.code, exc.message)


async def _http_error(request: Request, exc: Exception) -> Response:
    assert isinstance(exc, HTTPException)
    code = _HTTP_CODES.get(exc.status_code, "malformed_request")
    return error_response(exc.status_code, code, str(exc.detail))


async def _unexpected(request: Request, exc: Exception) -> Response:
    log.exception("unhandled error on %s %s", request.method, request.url.path)
    return error_response(500, "internal_error", "internal error")


def create_app() -> Starlette:
    routes = [
        Route("/health", control.health, methods=["GET"]),
        Route("/_test/reset", control.reset, methods=["POST"]),
        Route("/_test/clock", control.set_clock, methods=["POST"]),
        Route("/auth/signup", auth.signup, methods=["POST"]),
        Route("/auth/login", auth.login, methods=["POST"]),
        Route("/dossiers", dossiers.list_dossiers, methods=["GET"]),
        Route("/dossiers", dossiers.create_dossier, methods=["POST"]),
        Route("/dossiers/{domain}", dossiers.get_dossier, methods=["GET"]),
        Route("/dossiers/{domain}/refresh", dossiers.refresh_dossier, methods=["POST"]),
    ]
    app = Starlette(
        routes=routes,
        exception_handlers={ApiError: _api_error, HTTPException: _http_error,
                            Exception: _unexpected},
    )
    app.state.store = Store()
    return app
