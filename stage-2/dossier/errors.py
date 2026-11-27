"""The API's error envelope (spec §5).

Every 4xx/5xx response is built here, so the body shape lives in one place:
``{"error": {"code": ..., "message": ...}}``.
"""
from __future__ import annotations

from dossier.responses import JsonResponse


class ApiError(Exception):
    """A request that ends in a specified error response."""

    def __init__(self, status: int, code: str, message: str) -> None:
        super().__init__(message)
        self.status = status
        self.code = code
        self.message = message


def error_response(status: int, code: str, message: str) -> JsonResponse:
    return JsonResponse({"error": {"code": code, "message": message}}, status_code=status)


def malformed(message: str = "request body is not valid JSON of the expected shape") -> ApiError:
    return ApiError(400, "malformed_request", message)


def invalid(message: str) -> ApiError:
    return ApiError(422, "validation_failed", message)


def unauthenticated(message: str = "missing or invalid bearer token") -> ApiError:
    return ApiError(401, "unauthenticated", message)


def not_found(message: str = "no such resource") -> ApiError:
    return ApiError(404, "not_found", message)
