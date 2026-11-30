"""C-13: the C-08 deferred read against the 10 s bound (S4-068, S4-098).

Two halves, one file.

Inside a probe image (FROM the service image) it starts the service with the read queue
instrumented, changing no behaviour:
    python /probes/probe_s4_c13.py serve
It logs "C13 DEFER" when a round holds a read back, "C13 LATE-START" when a held read is
started after the round's texts are in, and "C13 DROP-FREE" when a held read is left unread
by the time cut-off although it still fits the room.

On the host it builds every company of the mock's corpus, without delay and then with every
provider method answering after --delay seconds, alone and (--batch B) as one batch, and
compares status, value, candidates and origins:
    python probe_s4_c13.py run CONTAINER CORPUS_DIR [--delay 0.95] [--batch 400] --service S --mock M
"""
import inspect
import subprocess
import sys
import textwrap
import time


def serve():
    import runpy

    from dossier.research import engine

    src = textwrap.dedent(inspect.getsource(engine._Build._read_queue))

    def swap(old, new):
        nonlocal src
        assert src.count(old) == 1, old
        src = src.replace(old, new)

    swap("    reads = [self._start_read(url) for url in urls]\n",
         "    if waiting:\n"
         "        log.warning('C13 DEFER %s n=%d t=%.2f', self.company.domain, len(waiting), time.monotonic() - self.t0)\n"
         "    reads = [self._start_read(url) for url in urls]\n")
    swap("                if room < cost or self.gw.out_of_time():\n",
         "                if room >= cost and self.gw.out_of_time():\n"
         "                    log.warning('C13 DROP-FREE %s %s room=%d cost=%d t=%.2f', self.company.domain, url, room, cost, time.monotonic() - self.t0)\n"
         "                if room < cost or self.gw.out_of_time():\n")
    swap("                reads.append(self._start_read(url))\n",
         "                log.warning('C13 LATE-START %s %s t=%.2f', self.company.domain, url, time.monotonic() - self.t0)\n"
         "                reads.append(self._start_read(url))\n")
    space = dict(vars(engine))
    space["time"] = time
    exec(compile(src, "c13_read_queue", "exec"), space)
    patched = space["_read_queue"]
    # the compiled copy must see the module's own globals
    engine.time = time
    engine._Build._read_queue = type(patched)(patched.__code__, vars(engine), "_read_queue",
                                              patched.__defaults__)
    init = engine._Build.__init__

    def timed(self, *a, **kw):
        init(self, *a, **kw)
        self.t0 = time.monotonic()

    engine._Build.__init__ = timed
    sys.argv = ["dossier"]
    runpy.run_module("dossier", run_name="__main__")


def run():
    import json
    from pathlib import Path

    from common import Mock, Service, args_parser, fixture, key
    from probe_load import view

    p = args_parser(__doc__)
    p.add_argument("command")
    p.add_argument("container")
    p.add_argument("corpus_dir")
    p.add_argument("--delay", type=float, default=0.95)
    p.add_argument("--batch", type=int)
    a = p.parse_args()
    domains = sorted(json.loads(f.read_text())["domain"]
                     for f in Path(a.corpus_dir).glob("*.json")
                     if "domain" in json.loads(f.read_text()) and "pages" in json.loads(f.read_text()))
    svc, mock = Service(a.service, timeout=40), Mock(a.mock, a.token)

    def lines():
        out = subprocess.run(["docker", "logs", a.container], capture_output=True, text=True)
        return [x for x in (out.stdout + out.stderr).splitlines() if "C13 " in x]

    def pass_(delay):
        svc.reset(fixture())
        token = svc.login()
        mock.reset(0)
        if delay:
            for provider in ("nimble", "tavily"):
                mock.fault(provider, ["search", "extract", "research"], "delay", delay)
        before = len(lines())
        got, times = {}, {}
        if a.batch:
            started = time.monotonic()
            r = svc.post("/batches", token, idem=key(),
                         json={"domains": domains[:50], "budget_units": a.batch})
            assert r.status_code == 202, r.text
            while time.monotonic() - started < 120:
                state = svc.get(f"/batches/{r.json()['batch_id']}", token).json()
                if state["state"] != "running":
                    break
                time.sleep(0.05)
            times["(batch)"] = time.monotonic() - started
            rows = {x["domain"] for x in svc.get("/dossiers?limit=200", token).json()["dossiers"]}
            for d in domains:
                if d in rows:
                    got[d] = svc.dossier(token, d)
        else:
            for d in domains:
                started = time.monotonic()
                assert svc.create(token, d).status_code == 202
                got[d] = svc.settle(token, d, 60)
                times[d] = time.monotonic() - started
        mock.reset(0)
        return got, times, lines()[before:]

    base, base_t, base_log = pass_(0)
    slow, slow_t, slow_log = pass_(a.delay)
    diffs = []
    for d in sorted(set(base) | set(slow)):
        for f in base.get(d, slow.get(d))["fields"]:
            x = view(base[d]["fields"][f]) if d in base else None
            y = view(slow[d]["fields"][f]) if d in slow else None
            if x != y:
                diffs.append((d, f, x, y))
    for name, log, t in (("no delay", base_log, base_t), (f"delay {a.delay}", slow_log, slow_t)):
        n = {k: sum(f"C13 {k} " in x for x in log) for k in ("DEFER", "LATE-START", "DROP-FREE")}
        worst = max(t.items(), key=lambda kv: kv[1])
        print(f"{name}: {len(t)} timed, slowest {worst[1]:.2f}s ({worst[0]}), {n}")
        for x in log:
            if "DROP-FREE" in x or "LATE-START" in x:
                print("   ", x[-160:])
    print(f"units no delay {sum(b['spent_units'] for b in base.values())}, delayed "
          f"{sum(b['spent_units'] for b in slow.values())}")
    print(f"fields differing (status, value, candidates, origins): {len(diffs)}")
    for row in diffs[:12]:
        print("   ", row)


if __name__ == "__main__":
    serve() if sys.argv[1] == "serve" else run()
