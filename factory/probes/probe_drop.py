"""Cost and timing of calls whose answer never arrives (S1-116, S1-122, S1-124, S1-155, S1-156).

For each scenario this starts its own stub (dropstub.py) and its own service container on
`editor-net`, builds one dossier, and removes both containers again.

    python probe_drop.py IMAGE [--slow]

Requires the editor's mock (container editor-web) for the calls that are forwarded.
`--slow` adds the never-answering case: no call may be given up before 30 s and the build
must end within 300 s.
"""
import argparse
import json
import subprocess
import sys
import time

import httpx

from common import HERE, Service

DOMAIN = "mosaic-freight.test"
STUB, SVC = "editor-drop-stub", "editor-drop-svc"
LIVE_HOST = "sdk.nimbleway.com"
STUB_PORT, SVC_PORT = 18495, 18496


def docker(*args, check=True):
    done = subprocess.run(["docker", *args], capture_output=True, text=True, check=False)
    if check and done.returncode:
        raise RuntimeError(f"docker {args[:3]}: {done.stderr}")
    return done.stdout


def wait(url):
    deadline = time.monotonic() + 60
    while time.monotonic() < deadline:
        try:
            if httpx.get(url, timeout=2).status_code == 200:
                return
        except httpx.HTTPError:
            pass
        time.sleep(0.25)
    raise RuntimeError(f"not ready: {url}")


def scenario(image, name, stub_env, base=f"http://{STUB}:8080", domain=DOMAIN):
    for c in (STUB, SVC):
        docker("rm", "-f", c, check=False)
    env = [x for k, v in stub_env.items() for x in ("-e", f"{k}={v}")]
    docker("run", "-d", "--name", STUB, "--network", "editor-net",
           "-v", f"{HERE / 'dropstub.py'}:/stub/dropstub.py:ro", "-p", f"127.0.0.1:{STUB_PORT}:8080",
           "-e", "UPSTREAM=http://editor-web:8080", *env,
           "python:3.12-alpine", "python", "-u", "/stub/dropstub.py")
    hosts = []
    if LIVE_HOST in base:
        # The service must believe it talks to Nimble's live host, and must reach only the
        # stub: a hosts-file entry inside its container maps the name to the stub's address.
        ip = docker("inspect", "-f", "{{(index .NetworkSettings.Networks \"editor-net\").IPAddress}}",
                    STUB).strip()
        assert ip, "no stub address"
        hosts = ["--add-host", f"{LIVE_HOST}:{ip}"]
    docker("run", "-d", "--name", SVC, "--network", "editor-net", "--cpus", "2", "--memory", "3g", *hosts,
           "-e", "PORT=8080", "-e", "NIMBLE_API_KEY=local", "-e", f"NIMBLE_BASE_URL={base}/nimble",
           "-e", "TAVILY_API_KEY=local", "-e", f"TAVILY_BASE_URL={base}/tavily",
           "-p", f"127.0.0.1:{SVC_PORT}:8080", image)
    wait(f"http://127.0.0.1:{STUB_PORT}/_log")
    wait(f"http://127.0.0.1:{SVC_PORT}/health")
    if hosts:
        seen = docker("exec", SVC, "python", "-c",
                      f"import socket; print(socket.gethostbyname('{LIVE_HOST}'))").strip()
        assert seen == hosts[1].split(":")[1], f"{LIVE_HOST} resolves to {seen}, not the stub"
    svc = Service(f"http://127.0.0.1:{SVC_PORT}")
    svc.reset()
    token = svc.login()
    started = time.monotonic()
    assert svc.create(token, domain).status_code == 202
    body = svc.settle(token, domain, 320)
    took = time.monotonic() - started
    time.sleep(3)
    after = svc.dossier(token, domain)
    log = httpx.get(f"http://127.0.0.1:{STUB_PORT}/_log", timeout=5).json()
    return svc, body, after, log, took


def main():
    p = argparse.ArgumentParser(description=__doc__)
    p.add_argument("image")
    p.add_argument("--slow", action="store_true")
    p.add_argument("-k", default="")
    p.add_argument("--live-host", action="store_true",
                   help=f"NIMBLE_BASE_URL has host {LIVE_HOST}, resolved to the stub")
    a = p.parse_args()
    runs = [
        ("every call dropped", {}, "failed"),
        ("every call dropped after the provider served it", {"FORWARD": "1"}, "failed"),
        ("extract and research dropped", {"FAIL": "extract,research", "FORWARD": "1"}, "ready"),
        ("research dropped", {"FAIL": "research"}, "ready"),
        ("connection refused", None, "failed"),
    ]
    runs += [
        ("garbled 200 answers to every call", {"MODE": "garbage", "FORWARD": "1"}, None),
        ("garbled 200 answers to extract and research",
         {"MODE": "garbage", "FAIL": "extract,research", "FORWARD": "1"}, "ready")]
    if a.slow:
        # windrush-bakery's founded_year is supported only by research
        runs += [(f"research run takes {n} s, as a live one does", {"FAIL": "none", "RESEARCH_SECONDS": str(n)},
                  "ready") for n in (35, 60)]
        runs += [("search and extract never answer", {"MODE": "hang", "FAIL": "search,extract"}, None),
                 ("every call never answers", {"MODE": "hang"}, "failed")]
    failures = 0
    try:
        for name, env, state in runs:
            if a.k not in name:
                continue
            refused = env is None
            bad = []
            live_like = "as a live one does" in name
            try:
                # partial failures need a company that goes on to extract and research
                extra = {"base": f"http://{STUB}:9"} if refused else (
                    {"domain": "windrush-bakery.test"}
                    if live_like or (env or {}).get("FAIL") else {})
                if a.live_host and not refused:
                    extra["base"] = f"http://{LIVE_HOST}:8080"
                svc, body, after, log, took = scenario(a.image, name, env or {}, **extra)
                if live_like and body["fields"]["founded_year"]["value"] != 2008:
                    bad.append(f"founded_year {body['fields']['founded_year']['value']!r}: the research "
                               "claim (founded 2008) was not used although the run completed")
                price = sum(e["price"] for e in log)
                spent = body["spent_units"]
                if state and body["state"] != state:
                    bad.append(f"state {body['state']}, expected {state}")
                if after["spent_units"] != spent:
                    bad.append(f"spent_units moved after the build ended: {spent} -> {after['spent_units']}")
                if spent > 80 or price > 80:
                    bad.append(f"budget: spent_units {spent}, attempts received cost {price}")
                if refused:
                    if spent <= 0:
                        bad.append("connection failures cost their units, but spent_units is 0")
                elif spent != price:
                    bad.append(f"spent_units {spent} != price of the {len(log)} attempts received {price}")
                if took > 300:
                    bad.append(f"build took {took:.0f}s")
                early = [e for e in log if e["waited"] is not None and e["waited"] < 30]
                if early:
                    bad.append(f"calls given up before 30s: {[(e['method'], e['waited']) for e in early]}")
                bad += [f"5xx {x}" for x in svc.server_errors]
                detail = (f"state={body['state']} spent={spent} attempts={len(log)} price={price} "
                          f"took={took:.1f}s " + json.dumps(
                              [(e['provider'], e['method'], e['price'], e['failed'], e['waited'])
                               for e in log]))
            except Exception as exc:  # noqa: BLE001
                detail = ""
                bad.append(f"crashed: {exc}\n{docker('logs', '--tail', '15', SVC, check=False)}")
            failures += bool(bad)
            print(("FAIL " if bad else "PASS ") + name)
            print("     " + detail[:1500])
            for line in bad:
                print("     " + line)
            sys.stdout.flush()
    finally:
        for c in (STUB, SVC):
            docker("rm", "-f", c, check=False)
    print(f"drop probes: {failures} failing scenarios")
    sys.exit(1 if failures else 0)


if __name__ == "__main__":
    main()
