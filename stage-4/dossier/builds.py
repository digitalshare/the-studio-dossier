"""Running builds (spec §8): one background task per build, at most one per dossier.

A build asks the research engine for a result, charging each provider call to the dossier
once its cost is known, and on completion replaces the dossier's fields (``ready``) or
leaves them as they were (``failed``).
"""
from __future__ import annotations

import asyncio
import logging
from datetime import datetime

from dossier.research import ALL_FIELDS, BuildJob, ResearchEngine, ResearchResult
from dossier.store import Batch, Dossier, RunningBuild, State
from dossier.timeline import (BuildRecord, FeedEntry, HistoryEntry, citations_of, entry_type,
                              identity)

log = logging.getLogger("dossier.builds")


# A build always ends, ready or failed, within this many seconds of starting (spec §8:
# 300 s). The engine manages its own, earlier, deadline; this is the backstop.
BUILD_DEADLINE_SECONDS = 290.0


def start_build(state: State, dossier: Dossier, at: datetime, engine: ResearchEngine,
                batch: Batch | None = None) -> None:
    """Start a build of ``dossier`` whose time is ``at`` (for ``batch``, under its shared
    budget). The caller has checked that no build of it is running."""
    run = RunningBuild(started_at=at, batch_id=batch.id if batch else None)
    dossier.build = run
    task = asyncio.get_running_loop().create_task(_run(state, dossier, run, engine, batch))
    state.tasks.add(task)
    task.add_done_callback(state.tasks.discard)


async def _run(state: State, dossier: Dossier, run: RunningBuild, engine: ResearchEngine,
               batch: Batch | None) -> None:
    def save() -> None:
        if state.journal is not None and dossier.build is run:
            state.journal.save_spend(dossier)  # a replaced state has no journal

    def record_spend(units: int) -> None:
        if units < 0:  # a cost once recorded is never refunded (spent_units never falls)
            raise ValueError("spend must not be negative")
        run.spent += units
        save()  # with the outstanding units it settles (H-13)

    def record_outstanding(delta: int, now: bool) -> None:
        run.outstanding += delta
        if now:
            save()  # before the call goes (H-13)

    job = BuildJob(domain=dossier.domain, previous=dict(dossier.fields), record_spend=record_spend,
                   known_pages=_known_pages(dossier), pool=batch.pool if batch else None,
                   record_outstanding=record_outstanding)
    try:
        result = await asyncio.wait_for(engine.research(job), BUILD_DEADLINE_SECONDS)
    except asyncio.TimeoutError:
        log.error("build of %s overran its deadline", dossier.domain)
        result = job.result()
    except asyncio.CancelledError:
        raise  # replaced by reset or import: its state is gone, change nothing
    except Exception:  # noqa: BLE001 - a build must always end ready or failed
        log.exception("build of %s raised", dossier.domain)
        result = job.result()
    finally:
        if job.pool is not None:
            job.pool.finish(dossier.domain)  # what it was granted and did not use goes back
    finish(state, dossier, run, result)


def _known_pages(dossier: Dossier) -> dict[str, str]:
    """Every page an earlier ready build read, with the provider of its latest read."""
    known: dict[str, str] = {}
    for build in dossier.builds:
        for url, (_true_from, provider) in build.pages.items():
            known[url] = provider
    return known


def finish(state: State, dossier: Dossier, run: RunningBuild, result: ResearchResult) -> None:
    """Complete a build: record it and, when ready, make its candidates current and add
    the history and feed entries of every field whose selected value changed. Synchronous,
    so concurrent requests see the build either not at all or whole (stage 3, Concurrency)."""
    dossier.spent_completed += run.spent
    record = BuildRecord(seq=state.next_build_seq, time=run.started_at,
                         outcome="ready" if result.succeeded else "failed", spent=run.spent)
    state.next_build_seq += 1
    dossier.build = None
    batch = state.batches.get(run.batch_id) if run.batch_id else None
    if batch is not None:
        batch.spent_completed += run.spent
    batches = [batch] if batch is not None else []
    if not result.succeeded:
        dossier.outcome = "failed"
        dossier.builds.append(record)
        state.persist(dossiers=[dossier], batches=batches)
        return
    record.fields, record.pages = dict(result.fields), dict(result.pages)
    first = not dossier.has_ready_build()
    before = {name: dossier.field_view(name) for name in ALL_FIELDS}
    dossier.builds.append(record)
    dossier.outcome = "ready"
    dossier.fields = record.fields
    dossier.researched_at = run.started_at
    for name, found in record.fields.items():
        for candidate in found:
            dossier.first_seen.setdefault(identity(name, candidate), run.started_at)
    added = []
    for name in ALL_FIELDS:  # §4 order, then executives: the feed's order within a build
        after = dossier.field_view(name)
        kind = ("initial" if after.value is not None else None) if first \
            else entry_type(name, before[name], after)
        if kind is None:
            continue
        dossier.history[name].append(HistoryEntry(kind, after.value, after.true_from,
                                                  run.started_at, citations_of(after.citations),
                                                  record.seq))
        if kind != "initial":
            added.append(FeedEntry(state.next_seq, dossier.domain, name, kind,
                                   before[name].value, after.value, after.true_from,
                                   run.started_at))
            state.next_seq += 1
    state.feed.extend(added)
    state.persist(dossiers=[dossier], feed=added, batches=batches)
