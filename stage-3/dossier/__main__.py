"""Entry point: ``python -m dossier`` listens on 0.0.0.0:$PORT (default 8080)."""
from __future__ import annotations

import os

import uvicorn

from dossier.app import create_app


def main() -> None:
    port = int(os.environ.get("PORT") or "8080")
    # One process, one event loop: all state is in memory (see dossier/store.py).
    uvicorn.run(create_app(), host="0.0.0.0", port=port, workers=1,
                log_level="warning", access_log=False, backlog=512)


if __name__ == "__main__":
    main()
