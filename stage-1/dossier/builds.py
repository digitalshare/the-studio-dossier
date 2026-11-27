"""Running builds (spec §8): one background task per build, at most one per dossier.

A build asks the research engine for a result, charging each provider call to the dossier
as it is made, and on completion replaces the dossier's fields (``ready``) or leaves them
as they were (``failed``).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from dossier.research import ResearchEngine, ResearchResult
from dossier.store import Dossier, RunningBuild, State

log = logging.getLogger("dossier.builds")


def start_build(state: State, dossier: Dossier, at: datetime, engine: ResearchEngine) -> None:
    """Start a build of ``dossier`` whose time is ``at``. The caller has checked that no
    build of it is running."""
    run = RunningBuild(started_at=at)
    dossier.build = run
    task = asyncio.get_running_loop().create_task(_run(dossier, run, engine))
    state.tasks.add(task)
    task.add_done_callback(state.tasks.discard)


async def _run(dossier: Dossier, run: RunningBuild, engine: ResearchEngine) -> None:
    def record_spend(units: int) -> None:
        run.spent += units

    try:
        result = await engine.research(dossier.domain, record_spend)
    except asyncio.CancelledError:
        raise  # replaced by reset or import: its state is gone, change nothing
    except Exception:  # noqa: BLE001 - a build must always end ready or failed
        log.exception("build of %s raised", dossier.domain)
        result = ResearchResult(succeeded=False)
    _finish(dossier, run, result)


def _finish(dossier: Dossier, run: RunningBuild, result: ResearchResult) -> None:
    dossier.spent_completed += run.spent
    if result.succeeded:
        dossier.outcome = "ready"
        dossier.fields = dict(result.fields)
        dossier.researched_at = run.started_at
    else:
        dossier.outcome = "failed"
    dossier.build = None
