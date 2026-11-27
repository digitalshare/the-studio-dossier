"""Clients for the service under test and for the mock web's admin API."""
from __future__ import annotations

import argparse
import time
import uuid
from pathlib import Path

import httpx

HERE = Path(__file__).resolve().parent
WORKSPACE = HERE.parents[3]
CORPUS = WORKSPACE / "sf-buildathon-2026/challenges/dossier/web/corpus/sample"
NOW = "2026-03-01T09:00:00+00:00"
PASSWORD = "correct horse"


def args_parser(description):
    p = argparse.ArgumentParser(description=description)
    p.add_argument("--service", default="http://127.0.0.1:18481")
    p.add_argument("--service2", help="a second, independent instance (import target)")
    p.add_argument("--mock", default="http://127.0.0.1:18480")
    p.add_argument("--token", default="editor-admin")
    p.add_argument("--corpus", default=str(CORPUS))
    return p


def fixture(now=NOW):
    return {"now": now, "users": [
        {"id": "u_ada", "email": "ada@example.com", "password": PASSWORD, "display_name": "Ada"},
        {"id": "u_bob", "email": "bob@example.com", "password": PASSWORD, "display_name": "Bob"}]}


def key():
    return uuid.uuid4().hex


class Mock:
    def __init__(self, url, token):
        self.c = httpx.Client(base_url=url, headers={"X-Mock-Admin": token}, timeout=15)

    def _post(self, path, body):
        r = self.c.post(path, json=body)
        assert r.status_code == 204, f"mock {path} {r.status_code} {r.text}"

    def reset(self, epoch=0):
        self._post("/_mock/reset", {"epoch": epoch})

    def fault(self, provider, methods, mode, seconds=None):
        body = {"provider": provider, "methods": methods, "mode": mode}
        if seconds is not None:
            body["seconds"] = seconds
        self._post("/_mock/faults", body)

    def weather(self, on):
        self._post("/_mock/weather", {"on": on})

    def log(self):
        return self.c.get("/_mock/log").json()["calls"]


class Service:
    def __init__(self, url, timeout=5.0):
        self.url = url
        self.timeout = timeout
        self.c = self._client()
        self.slowest = 0.0
        self.server_errors = []

    def _client(self):
        return httpx.Client(base_url=self.url, timeout=self.timeout,
                            limits=httpx.Limits(max_connections=100))

    def req(self, method, path, token=None, idem=None, headers=None, **kw):
        h = dict(headers or {})
        if token:
            h["Authorization"] = f"Bearer {token}"
        if idem is not None:
            h["Idempotency-Key"] = idem
        if path.startswith("/_test/"):
            kw.setdefault("timeout", 10.0)
        started = time.monotonic()
        r = self.c.request(method, path, headers=h, **kw)
        if not path.startswith("/_test/"):
            self.slowest = max(self.slowest, time.monotonic() - started)
        if r.status_code >= 500:
            self.server_errors.append(f"{method} {path[:120]} -> {r.status_code} {r.text[:200]}")
            self.c = self._client()  # a server may drop the connection after a 500
        return r

    def get(self, path, token=None, **kw):
        return self.req("GET", path, token, **kw)

    def post(self, path, token=None, **kw):
        return self.req("POST", path, token, **kw)

    def reset(self, fx=None):
        r = self.req("POST", "/_test/reset", json=fx or fixture())
        assert r.status_code == 204, f"reset {r.status_code} {r.text[:300]}"

    def clock(self, now):
        return self.post("/_test/clock", json={"now": now})

    def login(self, email="ada@example.com", password=PASSWORD):
        r = self.post("/auth/login", json={"email": email, "password": password})
        assert r.status_code == 200, f"login {r.status_code} {r.text[:300]}"
        return r.json()["token"]

    def create(self, token, domain, idem=None):
        return self.post("/dossiers", token, idem=idem or key(), json={"domain": domain})

    def refresh(self, token, domain, idem=None):
        return self.post(f"/dossiers/{domain}/refresh", token, idem=idem or key())

    def dossier(self, token, domain):
        r = self.get(f"/dossiers/{domain}", token)
        assert r.status_code == 200, f"get {domain} {r.status_code} {r.text[:300]}"
        return r.json()

    def settle(self, token, domain, seconds=60.0):
        deadline = time.monotonic() + seconds
        while True:
            body = self.dossier(token, domain)
            if body["state"] != "building":
                return body
            assert time.monotonic() < deadline, f"{domain} still building after {seconds}s"
            time.sleep(0.1)


def kinds(calls):
    """{'nimble/search/lite': [calls, units, non-200]}"""
    out = {}
    for c in calls:
        name = "/".join(x for x in (c["provider"], c["method"], c["depth"]) if x)
        row = out.setdefault(name, [0, 0, 0])
        row[0] += 1
        row[1] += c["cost"]
        row[2] += c["status"] != 200
    return out
