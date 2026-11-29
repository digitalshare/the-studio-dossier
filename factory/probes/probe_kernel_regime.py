"""WI-4.0 rework, B1 / B2 / waiter wake: the gateway driven directly with a fake router (no
network). Run inside the service image:

    docker run --rm -v "$PWD/factory/probes:/probes:ro" -w /app -e PYTHONPATH=/app IMAGE \
        python /probes/probe_kernel_regime.py [--fuzz N]

B1  with a free session (4 idle, or none open yet) a page is read through kernel, whatever
    the build's age or answer times, in both regimes.
B2  pages in priority order sharing a small budget: no later page is read while an earlier
    one goes unread for lack of budget; spend stays within the budget; nothing stays
    reserved. Fixed cases (1.5 s loads against 0.7 s expected) plus a seeded fuzz over
    load times, kernel failures, hangs, units, build age and regime.
WAKE a read queued during the 1.1 s pause after a 429, with the last session ending in the
    pause, is served by kernel when the pause ends.
"""
import argparse
import asyncio
import random
import sys
import time
from types import SimpleNamespace as NS

from dossier.research.gateway import Budget, CallFailed, Gateway
from dossier.research.kernel import KernelPool

TEXT = "Example Company\n\nExample Company was founded in 2010.\nIt is based in Oslo.\n"
failed = []


def check(name, ok, detail=""):
    print(("PASS " if ok else "FAIL ") + name + (f": {detail}" if detail else ""), flush=True)
    if not ok:
        failed.append(name)


class Job:
    def __init__(self):
        self.spent, self.succeeded, self.pool, self.domain = 0, False, None, "probe.test"

    def record_outstanding(self, *args, **kw):
        pass

    def record_spend(self, units):
        self.spent += units


class Handle:
    def __init__(self, router):
        self.router, self.url = router, None

    async def goto(self, url, timeout):
        self.url = url
        self.router.sent.setdefault(url, time.monotonic())
        took, outcome = self.router.plan(url)
        await asyncio.sleep(took)
        if outcome == "timeout":
            raise asyncio.TimeoutError()
        if outcome == "dies":
            raise RuntimeError("session gone")
        return NS(status_code=503 if outcome == "503" else 200)

    async def read(self, format, timeout):
        return NS(content=TEXT)

    async def release(self):
        await asyncio.sleep(self.router.release_time)


class Router:
    def __init__(self, plan=None, render_time=0.05, open_error=None):
        self.plan = plan or (lambda url: (0.05, "ok"))
        self.render_time, self.release_time, self.open_error = render_time, 0.01, open_error
        self.sent, self.refused = {}, {}   # url -> when its load was sent / its read refused for budget

    async def open_browser(self, provider):
        if self.open_error:
            raise self.open_error
        return Handle(self)

    async def extract(self, url, **kwargs):
        await asyncio.sleep(self.render_time)
        return NS(documents=[NS(content=TEXT)])


def gateway(router, pool, *, live=False, age=0.0, answer=0.5, units=80):
    job = Job()
    gw = Gateway(router, job, time.monotonic() + 270 - age, 30.0, False, live,
                 asyncio.Semaphore(256), pool)
    gw.started -= age
    gw._answer_times = [answer]
    if answer > 1.0:
        gw._fast = False
    gw.budget = Budget(job, units)
    return gw, job


async def b1():
    cases = [("mock, 0.95 s answers, 6.0 s in", False, 0.95, 6.0),
             ("mock, 3 s answers, 12 s in", False, 3.0, 12.0),
             ("LIVE, 5 s answers, 6 s in", True, 5.0, 6.0),
             ("LIVE, 1.5 s answers, 20 s in", True, 1.5, 20.0),
             ("LIVE, 20 s answers, 200 s in", True, 20.0, 200.0),
             ("mock, 0.95 s answers, 8.7 s in", False, 0.95, 8.7)]
    for idle in (4, 0):
        for name, live, answer, age in cases:
            router = Router()
            pool = KernelPool(router)
            if idle:
                pool._idle = [Handle(router) for _ in range(idle)]
                pool._open = idle
            pool._load_times.extend([answer] * 5)
            gw, job = gateway(router, pool, live=live, age=age, answer=answer)
            results = await asyncio.gather(*(gw.read_page(f"u{i}") for i in range(4)),
                                           return_exceptions=True)
            via = [r[1] if isinstance(r, tuple) else str(r) for r in results]
            check(f"B1 {name}, {idle} idle sessions", via == ["kernel"] * 4 and job.spent == 4,
                  f"{via} units {job.spent}")


async def run_pages(pages, plan, units, age, answer, load, render_time, live=False,
                    busy_builds=0, open_error=None):
    """``pages`` reads of one build in priority order; returns (marks, job, gw, pool)."""
    router = Router(plan, render_time, open_error)
    pool = KernelPool(router)
    pool._load_times.extend([load] * 5)
    gw, job = gateway(router, pool, live=live, age=age, answer=answer, units=units)

    async def one(i):
        try:
            text, provider = await gw.read_page(f"u{i}")
            return "K" if provider == "kernel" else "n"
        except CallFailed as exc:
            # reserve_render gives the same words for "out of time" and "out of budget"
            if "budget" in str(exc) and not gw.out_of_time():
                router.refused.setdefault(i, time.monotonic())
                return "-"
            return "t"

    marks = await asyncio.wait_for(asyncio.gather(*(one(i) for i in range(pages))), 120)
    gw.probe_router = router
    return "".join(marks), job, gw, pool


def inversion(marks, readers="Kn"):
    """A later page read (by one of ``readers``) although an earlier one was refused for
    budget."""
    first = marks.find("-")
    return first >= 0 and any(m in readers for m in marks[first:])


def leftovers(gw):
    b = gw.budget
    return {k: v for k, v in (("reserved", b.reserved), *(
        (n, getattr(b, "_" + n, None)) for n in ("claims", "requests", "held"))) if v}


async def b2_fixed():
    for units in (24, 30):
        for age in (0.0, 2.0, 4.0, 5.0, 6.0):
            for answer in (0.7,):
                marks, job, gw, pool = await run_pages(
                    24, lambda url: (1.5, "ok"), units, age, answer, 0.7, 0.7)
                bad = inversion(marks) or job.spent > units or leftovers(gw)
                check(f"B2 24 pages, {units} units, {age:.0f} s in", not bad,
                      f"{marks} spent {job.spent} {leftovers(gw) or ''}")
    # a kernel timeout on the first pages: their renders keep their turn
    for outcome in ("timeout", "dies", "503"):
        marks, job, gw, pool = await run_pages(
            24, lambda url: (1.0, outcome) if url in ("u0", "u1") else (0.3, "ok"),
            24, 0.0, 0.5, 0.3, 0.3)
        bad = inversion(marks) or job.spent > 24 or leftovers(gw) or marks[:2] != "nn"
        check(f"B2 first two kernel loads end in {outcome}", not bad,
              f"{marks} spent {job.spent} {leftovers(gw) or ''}")


async def b2_fuzz(n):
    async def trial(seed):
        r = random.Random(seed)
        pages, units = r.randint(2, 24), r.randint(3, 40)
        live = r.random() < 0.3
        base = r.choice((0.01, 0.05, 0.2))
        outcomes = {f"u{i}": (r.choice((base, base, base * 3, base * 8)),
                              r.choices(("ok", "timeout", "dies", "503"), (8, 1, 1, 1))[0])
                    for i in range(pages)}
        # a build close to the cut-off makes the queue limit bite
        age = r.choice((0.0, 3.0, 6.0, 7.0, 7.3, 7.6))
        marks, job, gw, pool = await run_pages(
            pages, lambda url: outcomes[url], units, age, base, base, base * r.choice((1, 3)),
            live=live)
        await asyncio.sleep(0.05)
        problems = []
        if inversion(marks, "n"):
            problems.append("later-render")
        elif inversion(marks):
            # C-07: a later kernel read whose load was already SENT when the earlier page was
            # refused is an accepted limit (b); one still QUEUED then is a breach (a).
            r = gw.probe_router
            first = min(r.refused)
            queued = [j for j in range(first + 1, len(marks)) if marks[j] == "K"
                      and not (f"u{j}" in r.sent and r.sent[f"u{j}"] <= r.refused[first])]
            problems.append("later-kernel-QUEUED" if queued else "later-kernel-sent")
        if job.spent > units:
            problems.append(f"spent {job.spent} > {units}")
        if leftovers(gw):
            problems.append(f"left {leftovers(gw)}")
        if pool._open != len(pool._idle):
            problems.append(f"sessions open {pool._open} idle {len(pool._idle)}")
        if "-" in marks and "t" not in marks:
            # something was refused for budget: could one more render still have fitted?
            if units - job.spent >= 3:
                problems.append(f"refused for budget with {units - job.spent} units unused")
        return seed, marks, units, age, live, problems, "-" in marks

    results = []
    for start in range(0, n, 40):
        results += await asyncio.gather(*(trial(s) for s in range(start, min(n, start + 40))))
    bad = [x for x in results if x[5]]
    kinds = {}
    for x in bad:
        for p in x[5]:
            kinds.setdefault(p.split()[0], []).append(x)
    check(f"B2 fuzz, {n} seeded trials ({sum(x[6] for x in results)} ran out of budget)",
          not bad, "; ".join(f"{k}: {len(v)} e.g. seed {v[0][0]} {v[0][1]} units {v[0][2]} "
                             f"age {v[0][3]} live {v[0][4]} {v[0][5]}" for k, v in kinds.items()))


async def wake():
    for live in (False, True):
        router = Router(lambda url: (0.3, "dies") if url == "first" else (0.05, "ok"))
        pool = KernelPool(router)
        pool._load_times.extend([2.0] * 5)  # a queue wait that would be allowed, and long
        busy = NS(status_code=429)
        error = RuntimeError("429 too many sessions")
        gw, job = gateway(router, pool, live=live, age=0.0, answer=0.5)
        first = asyncio.ensure_future(gw.read_page("first"))   # opens the only session
        await asyncio.sleep(0.05)
        router.open_error = error
        second = asyncio.ensure_future(gw.read_page("second"))  # open refused: pause begins
        await asyncio.sleep(0.05)
        router.open_error = None
        started = time.monotonic()
        third = asyncio.ensure_future(gw.read_page("third"))    # queues during the pause
        got = await asyncio.wait_for(third, 15)
        took = time.monotonic() - started
        await asyncio.gather(first, second, return_exceptions=True)
        check(f"WAKE {'LIVE' if live else 'mock'}: last session ends inside the 429 pause",
              got[1] == "kernel" and took < 1.6, f"third read via {got[1]} after {took:.2f} s")


async def main():
    p = argparse.ArgumentParser()
    p.add_argument("--fuzz", type=int, default=800)
    a = p.parse_args()
    await b1()
    await b2_fixed()
    await b2_fuzz(a.fuzz)
    await wake()
    print(f"kernel regime probes: {len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    asyncio.run(main())
