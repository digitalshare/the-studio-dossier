"""JSON responses as spec §3.5 writes them: ``application/json; charset=utf-8``."""
from __future__ import annotations

import json
from typing import Any

from starlette.responses import Response


class JsonResponse(Response):
    media_type = "application/json; charset=utf-8"

    def render(self, content: Any) -> bytes:
        # ASCII output escapes every non-ASCII character, lone surrogates from hostile
        # input included, so rendering can never fail.
        return json.dumps(content, ensure_ascii=True, separators=(",", ":")).encode("ascii")


def no_content() -> Response:
    return Response(status_code=204)
