"""Black-box probes for stage-1.md requirements. Every probe resets service and mock itself.

    python probe_stage1.py [--service URL] [--service2 URL] [--mock URL] [-k SUBSTR] [--slow]

Prints one PASS/FAIL/SKIP line per probe, then the totals. Exit status 1 on any FAIL.
`--service2` is a second container of the same image, used for export/import across instances.
"""
import json
import re
import sys
import time
import traceback
from concurrent.futures import ThreadPoolExecutor
from datetime import datetime

from appendixa import FIELDS, Corpus, citation_problems
from stage2 import Corpus2
from common import NOW, PASSWORD, Mock, Service, args_parser, fixture, key

D, E = "windrush-bakery.test", "mosaic-freight.test"
PROVIDERS = ("nimble", "tavily")
METHODS = ["search", "extract", "research"]
PROBES = []
SKIP = object()


def probe(fn):
    PROBES.append(fn)
    return fn


class Fail(AssertionError):
    pass


class Checks:
    """Collects every failed expectation of one probe, so one run shows them all."""

    def __init__(self):
        self.bad = []

    def __call__(self, ok, what):
        if not ok:
            self.bad.append(what)

    def status(self, r, code, error=None, what=""):
        codes = code if isinstance(code, tuple) else (code,)
        label = what or f"{r.request.method} {r.request.url.path} {r.request.content[:120]!r}"
        if r.status_code not in codes:
            self.bad.append(f"{label}: expected {codes}, got {r.status_code} {r.text[:200]}")
            return
        if error:
            try:
                body = r.json()["error"]
                got = body["code"]
                assert isinstance(body["message"], str)
            except Exception:  # noqa: BLE001
                self.bad.append(f"{label}: bad error body {r.text[:200]!r}")
                return
            errors = error if isinstance(error, tuple) else (error,)
            if got not in errors:
                self.bad.append(f"{label}: expected code {errors}, got {got}")


class Ctx:
    def __init__(self, a):
        self.a = a
        self.svc = Service(a.service)
        self.svc2 = Service(a.service2) if a.service2 else None
        self.mock = Mock(a.mock, a.token)
        # stage 2 judges pages by their browser text (ruling B-03), stage 1 by served text
        self.corpus = (Corpus2 if a.stage == 2 else Corpus)(a.corpus)

    def fresh(self, now=NOW):
        self.mock.reset()
        self.svc.reset(fixture(now))
        return self.svc.login(), self.svc.login("bob@example.com")

    def built(self, token, domain=D):
        r = self.svc.create(token, domain)
        assert r.status_code == 202, f"create {r.status_code} {r.text}"
        return self.svc.settle(token, domain)

    def exact_searches(self, domain):
        return sum(1 for c in self.mock.log() if c["method"] == "search"
                   and c["status"] == 200 and c["query"] == domain)

    def units(self):
        return sum(c["cost"] for c in self.mock.log())

    def delay(self, seconds, methods=("search",)):
        for p in PROVIDERS:
            self.mock.fault(p, list(methods), "delay", seconds)


def when(text):
    return datetime.fromisoformat(text.replace("Z", "+00:00"))


def parallel(n, fn):
    with ThreadPoolExecutor(max_workers=n) as pool:
        return list(pool.map(fn, range(n)))


# ---- runtime, auth, errors -----------------------------------------------------------

@probe
def health_and_content_type(x, ok):
    x.fresh()
    x.mock.reset()
    r = x.svc.get("/health")
    ok.status(r, 200)
    ok(r.json() == {"status": "ok"}, f"health body {r.text}")
    ok(r.headers.get("content-type", "").replace(" ", "").lower().startswith("application/json"),
       f"content-type {r.headers.get('content-type')}")
    ok(x.mock.log() == [], "health made a provider call")


@probe
def signup_login_validation(x, ok):
    x.fresh()
    s = x.svc
    good = {"email": "n@example.com", "password": "12345678", "display_name": "N" * 100}
    r = s.post("/auth/signup", json={**good, "extra": [1]})
    ok.status(r, 201)
    ok(set(r.json()) >= {"user_id", "display_name", "token"}, f"signup body {r.text}")
    ok.status(s.post("/auth/signup", json=good), 409, "email_taken")
    ok.status(s.post("/auth/signup", json={**good, "email": "ada@example.com"}), 409, "email_taken")
    base = {**good, "email": "m@example.com"}
    for patch in ({"password": "1234567"}, {"email": "nope"}, {"email": "@x.com"},
                  {"email": "a@"}, {"email": ""}, {"display_name": ""},
                  {"display_name": "N" * 101}):
        ok.status(s.post("/auth/signup", json={**base, **patch}), 422, "validation_failed")
    for missing in base:
        ok.status(s.post("/auth/signup", json={k: v for k, v in base.items() if k != missing}),
                  422, "validation_failed")
    for patch in ({"password": 12345678}, {"email": 5}, {"display_name": ["a"]}):
        ok.status(s.post("/auth/signup", json={**base, **patch}), 400, "malformed_request")
    for raw in (b"{", b"", b"[]", b'"x"', b"\xff\xfe"):
        ok.status(s.post("/auth/signup", content=raw, headers={"Content-Type": "application/json"}),
                  400, "malformed_request", f"signup raw body {raw!r}")
    for patch in ({"email": "a@b@c"}, {"email": "a b@c.test"}):
        ok.status(s.post("/auth/signup", json={**base, **patch}), 422, "validation_failed")
    for name in base:
        ok.status(s.post("/auth/signup", json={**base, name: None}), 400, "malformed_request", f"A-15 null {name}")
    ok.status(s.post("/auth/signup", json={**base, "email": "dee@localhost"}), 201, what="no dot needed")
    ok.status(s.post("/auth/signup", json={**base, "email": "ADA@example.com"}), 201, what="A-16 exact email")
    ok.status(s.post("/auth/login", json={"email": "Ada@example.com", "password": PASSWORD}), 401,
              "unauthenticated", "A-16 login is exact")
    long_pw = "a" * 72 + "x" * 28
    s.post("/auth/signup", json={**base, "email": "long@x.com", "password": long_pw})
    ok.status(s.post("/auth/login", json={"email": "long@x.com", "password": long_pw[:-1] + "y"}), 401,
              "unauthenticated", "whole password significant")
    r = s.post("/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
    ok.status(r, 200)
    ok(r.json().get("user_id") == "u_ada" and r.json().get("display_name") == "Ada",
       f"seeded login {r.text}")
    ok.status(s.post("/auth/login", json={"email": "ada@example.com", "password": "wrong horse"}),
              401, "unauthenticated")
    ok.status(s.post("/auth/login", json={"email": "who@example.com", "password": PASSWORD}),
              401, "unauthenticated")
    t1, t2 = s.login(), s.login()
    ok.status(s.get("/dossiers", t1), 200, what="first of two tokens")
    ok.status(s.get("/dossiers", t2), 200, what="second of two tokens")


@probe
def concurrent_signup_same_email(x, ok):
    x.fresh()
    body = {"email": "race@example.com", "password": "12345678", "display_name": "R"}
    rs = parallel(12, lambda _: x.svc.post("/auth/signup", json=body))
    codes = sorted(r.status_code for r in rs)
    ok(codes == [201] + [409] * 11, f"concurrent signup statuses {codes}")


@probe
def bearer_required_and_precedes_idempotency(x, ok):
    x.fresh()
    x.mock.reset()
    s = x.svc
    routes = (("GET", "/dossiers"), ("GET", f"/dossiers/{D}"), ("POST", "/dossiers"),
              ("POST", f"/dossiers/{D}/refresh"))
    for method, path in routes:
        for headers in ({}, {"Authorization": "Bearer nope"}, {"Authorization": "nope"},
                        {"Authorization": "Bearer"}, {"Authorization": "Basic YTpi"}):
            ok.status(s.req(method, path, headers=headers, json={"domain": D}), 401,
                      "unauthenticated", f"{method} {path} {headers}")
    ok.status(s.post("/dossiers", content=b"{"), (401,), "unauthenticated", "unauth+bad json")
    ok(x.mock.log() == [], "unauthenticated requests made provider calls")


@probe
def unknown_route_error_shape(x, ok):
    t, _ = x.fresh()
    ok.status(x.svc.get("/nothing/here", t), 404, "not_found")
    ok.status(x.svc.get(f"/dossiers/{D}", t), 404, "not_found")
    for method, path in (("DELETE", "/dossiers"), ("DELETE", "/health"), ("PUT", f"/dossiers/{D}"),
                         ("GET", "/auth/login")):
        ok.status(x.svc.req(method, path, t), 404, "not_found", f"A-18 {method} {path}")


# ---- domains ---------------------------------------------------------------------------

@probe
def domain_normalisation_same_dossier(x, ok):
    t, _ = x.fresh()
    r = x.svc.create(t, "  WWW.Windrush-Bakery.TEST.  ")
    ok.status(r, 202)
    ident = r.json().get("dossier_id")
    ok(r.json().get("domain") == D, f"normalised domain {r.text}")
    ok(isinstance(ident, str) and 0 < len(ident) <= 64, f"id {ident!r}")
    x.svc.settle(t, D)
    for variant in (D, "www." + D, D + ".", "Windrush-Bakery.test", "\t" + D + "\n"):
        r = x.svc.create(t, variant)
        ok.status(r, 200, what=f"existing {variant!r}")
        if r.status_code == 200:
            ok(r.json() == {"dossier_id": ident, "domain": D, "state": "ready"}, f"{variant!r} {r.text}")
    for path in ("WWW.Windrush-Bakery.TEST.", "www." + D, "%20" + D + "%20"):
        r = x.svc.get(f"/dossiers/{path}", t)
        ok.status(r, 200, what=f"GET path {path!r}")
        if r.status_code == 200:
            ok(r.json()["domain"] == D and r.json()["dossier_id"] == ident, f"{path} {r.text[:100]}")
    r = x.svc.refresh(t, "WWW.Windrush-Bakery.TEST.")
    ok.status(r, 202, what="refresh via variant path")
    if r.status_code == 202:
        ok(r.json() == {"dossier_id": ident, "domain": D, "state": "building"}, f"refresh body {r.text}")
    x.svc.settle(t, D)


@probe
def domain_validation(x, ok):
    t, _ = x.fresh()
    long_ok = ".".join(["a" * 63] * 3 + ["b" * 56, "test"])    # 253
    long_bad = ".".join(["a" * 63] * 3 + ["b" * 57, "test"])   # 254
    assert len(long_ok) == 253 and len(long_bad) == 254
    for bad in ("", " ", "test", "localhost", "https://acme.test", "acme.test/about", "acme.test/",
                "acme..test", ".acme.test", "acme.test..", "-acme.test", "acme-.test", "ac_me.test",
                "ac me.test", "acme.test:80", "user@acme.test", "acmé.test", "a" * 64 + ".test",
                "www.test", long_bad, "acme.test?x=1"):
        ok.status(x.svc.create(t, bad), 422, "validation_failed", f"create domain {bad!r}")
    for good in ("a" * 63 + ".test", long_ok, "www.www.no-such.test", "1.2.test", "xn--abc.test"):
        r = x.svc.create(t, good)
        ok.status(r, 202, what=f"valid domain {good[:40]!r} len {len(good)}")
        if good.startswith("www.www.") and r.status_code == 202:
            ok(r.json()["domain"] == "www.no-such.test", f"only one www. removed: {r.text}")
    for bad in (5, ["a.test"], {"a": 1}, True):
        ok.status(x.svc.post("/dossiers", t, idem=key(), json={"domain": bad}), 400,
                  "malformed_request", f"domain {bad!r}")
    ok.status(x.svc.post("/dossiers", t, idem=key(), json={}), 422, "validation_failed", "no domain")
    ok.status(x.svc.post("/dossiers", t, idem=key(), json={"domain": None}), 400,
              "malformed_request", "A-15 null domain")
    for path in ("test", "ac_me.test", "-a.test"):
        ok.status(x.svc.get(f"/dossiers/{path}", t), 422, "validation_failed", f"GET {path}")
        ok.status(x.svc.refresh(t, path), 422, "validation_failed", f"refresh {path}")
    ok.status(x.svc.get("/dossiers/no-dossier.test", t), 404, "not_found")
    ok.status(x.svc.refresh(t, "no-dossier.test"), 404, "not_found")
    for body in x.svc.get("/dossiers?limit=200", t).json()["dossiers"]:
        listed = body["domain"]  # a path is normalised again, so "www.x" is read as "www.www.x"
        x.svc.settle(t, "www." + listed if listed.startswith("www.") else listed)
    ok.status(x.svc.get("/dossiers/www.www.no-such.test", t), 200, what="S1-040 www.www path")


# ---- idempotency -------------------------------------------------------------------------

@probe
def idempotency_header_and_replay(x, ok):
    t, bob = x.fresh()
    s = x.svc
    for idem in (None, ""):
        r = s.req("POST", "/dossiers", t, idem=idem, json={"domain": D})
        ok.status(r, 400, "missing_idempotency_key", f"create key {idem!r}")
        r = s.req("POST", f"/dossiers/{D}/refresh", t, idem=idem)
        ok.status(r, 400, "missing_idempotency_key", f"refresh key {idem!r}")
    ok.status(s.create(t, D, "k" * 256), 422, "validation_failed", "256 char key")
    k = "k" * 255
    first = s.create(t, D, k)
    ok.status(first, 202, what="255 char key")
    s.settle(t, D)
    n = len(x.mock.log())
    for body in ({"domain": D}, {"domain": D, "unknown": 1}):
        r = s.post("/dossiers", t, idem=k, json=body)
        ok.status(r, 200, what=f"replay {body}")
        ok(r.json() == first.json(), f"replay body {r.text} != {first.text}")
    r = s.post("/dossiers", t, idem=k, content=('  { "z" : null ,\n "domain" : "%s" } ' % D).encode())
    ok.status(r, 200, what="replay reordered/whitespace")
    for body in ({"domain": E}, {"domain": D.upper()}, {"domain": "bad domain"}, {}, {"domain": 5}):
        ok.status(s.post("/dossiers", t, idem=k, json=body), 409, "idempotency_key_reuse",
                  f"claimed key with {body}")
    ok.status(s.post("/dossiers", t, idem=k, content=b"{"), 400, "malformed_request", "claimed+bad json")
    time.sleep(0.3)
    ok(len(x.mock.log()) == n, "replays/conflicts made provider calls")
    ok.status(s.create(bob, E, k), 202, what="same key, other user")
    s.settle(bob, E)
    r = s.refresh(t, D, k)
    ok.status(r, 202, what="same key, other path")
    s.settle(t, D)
    n = len(x.mock.log())
    again = s.req("POST", f"/dossiers/{D}/refresh", t, idem=k, content=b"not json at all")
    ok.status(again, 200, what="refresh replay ignores body")
    ok(again.json() == r.json(), f"refresh replay body {again.text}")
    time.sleep(0.5)
    ok(len(x.mock.log()) == n, "refresh replay started a build")
    ok(s.dossier(t, D)["state"] == "ready", "refresh replay changed state")
    ok.status(s.refresh(t, D.upper(), k), 202, what="refresh same key, differently-cased path")
    s.settle(t, D)


@probe
def idempotency_failed_key_reusable_and_existing_200(x, ok):
    t, _ = x.fresh()
    s = x.svc
    k = key()
    ok.status(s.create(t, "bad", k), 422, "validation_failed")
    ok.status(s.post("/dossiers", t, idem=k, json={}), 422, "validation_failed")
    ok.status(s.create(t, D, k), 202, what="key reused after 422")
    s.settle(t, D)
    k2 = key()
    ok.status(s.refresh(t, E, k2), 404, "not_found")
    x.built(t, E)
    ok.status(s.refresh(t, E, k2), 202, what="key reused after 404")
    s.settle(t, E)
    k3 = key()
    first = s.create(t, D, k3)
    ok.status(first, 200, what="existing dossier, new key")
    x.delay(2)
    s.refresh(t, D)
    again = s.create(t, D, k3)
    ok.status(again, 200, what="replay of a 200 while now building")
    ok(again.json() == first.json(), f"replay must be original {first.text}, got {again.text}")
    s.settle(t, D)


@probe
def idempotency_concurrent_identical(x, ok):
    t, _ = x.fresh()
    for round_ in range(3):
        domain = ("windrush-bakery.test", "mosaic-freight.test", "quillmate.test")[round_]
        x.mock.reset()
        k = key()
        rs = parallel(25, lambda _: x.svc.create(t, domain, k))
        codes = sorted(r.status_code for r in rs)
        ok(codes == [200] * 24 + [202], f"identical creates: {codes}")
        ok(len({r.text for r in rs}) == 1, f"bodies differ: {set(r.text for r in rs)}")
        x.svc.settle(t, domain)
        ok(x.exact_searches(domain) == 1, f"{x.exact_searches(domain)} builds for {domain}")
        ok(x.units() == x.svc.dossier(t, domain)["spent_units"], "spent_units != log")
        x.mock.reset()
        k = key()
        rs = parallel(25, lambda _: x.svc.refresh(t, domain, k))
        codes = sorted(r.status_code for r in rs)
        ok(codes == [200] * 24 + [202], f"identical refreshes: {codes}")
        x.svc.settle(t, domain)
        time.sleep(0.5)
        ok(x.exact_searches(domain) == 1, f"{x.exact_searches(domain)} refresh builds")


@probe
def concurrent_creates_distinct_keys_one_dossier(x, ok):
    t, bob = x.fresh()
    variants = [D, D.upper(), "www." + D, D + "."]
    rs = parallel(24, lambda i: x.svc.create(t if i % 2 else bob, variants[i % 4]))
    codes = sorted(r.status_code for r in rs)
    ok(codes == [200] * 23 + [202], f"statuses {codes}")
    ok(len({r.json().get("dossier_id") for r in rs}) == 1, "more than one dossier id")
    x.svc.settle(t, D)
    time.sleep(0.5)
    ok(x.exact_searches(D) == 1, f"{x.exact_searches(D)} builds")


@probe
def refresh_while_building_one_build(x, ok):
    t, _ = x.fresh()
    x.delay(2)
    x.svc.create(t, D)
    body = x.svc.dossier(t, D)
    ok(body["state"] == "building" and body["researched_at"] is None, f"first build view {body}")
    ok(set(body["fields"]) == set(FIELDS) and all(
        f in ({"value": None, "status": "unknown", "citations": []},
              {"value": None, "status": "unknown", "citations": [], "candidates": []})  # stage 2
        for f in body["fields"].values()),
       f"fields before first ready {body['fields']}")
    rs = parallel(10, lambda _: x.svc.refresh(t, D))
    ok(all(r.status_code == 202 and r.json()["state"] == "building" for r in rs),
       f"refresh while building {[(r.status_code, r.text) for r in rs][:3]}")
    first = x.svc.settle(t, D)
    time.sleep(0.7)
    ok(x.svc.dossier(t, D)["state"] == "ready" and x.exact_searches(D) == 1,
       f"extra builds: {x.exact_searches(D)}")
    x.svc.refresh(t, D)
    during = x.svc.dossier(t, D)
    ok(during["state"] == "building", f"state during refresh {during['state']}")
    ok(during["fields"] == first["fields"] and during["researched_at"] == first["researched_at"],
       "fields/researched_at changed during refresh")
    x.svc.settle(t, D)


# ---- clock and reset ---------------------------------------------------------------------

@probe
def clock_rules(x, ok):
    t, _ = x.fresh("2026-03-01T09:00:00+02:00")
    body = x.built(t)
    ok(body["researched_at"] and when(body["researched_at"]) == when("2026-03-01T09:00:00+02:00")
       and when(body["researched_at"]).tzinfo, f"researched_at {body['researched_at']}")
    time.sleep(1.1)
    x.svc.refresh(t, D)
    same = x.svc.settle(t, D)
    ok(when(same["researched_at"]) == when(body["researched_at"]), "clock moved on its own")
    ok.status(x.svc.clock("2026-03-01T07:00:00Z"), 204, what="same instant, other offset")
    ok.status(x.svc.clock("2026-03-01T06:59:59+00:00"), 422, "validation_failed", "earlier")
    for bad in ("2026-03-02T09:00:00", "tomorrow", "2026-03-02", "", "2026-13-02T09:00:00+00:00",
                "2026-03-02T25:00:00+00:00"):
        ok.status(x.svc.clock(bad), 422, "validation_failed", f"clock {bad!r}")
    ok.status(x.svc.post("/_test/clock", json={}), 422, "validation_failed", "clock no now")
    for bad in ("2026-03-02T09:00+00:00", "2026-03-02T09:00:00+0000", "2026-03-02T09:00:00+00",
                " 2026-03-02T09:00:00Z ", "2026-03-02T09:00:00,5Z", "2026-W14-3T00:00:00+00:00"):
        ok.status(x.svc.clock(bad), 422, "validation_failed", f"not RFC 3339: {bad!r}")
    ok.status(x.svc.post("/_test/clock", json={"now": 5}), 400, "malformed_request", "clock int")
    ok.status(x.svc.post("/_test/clock", content=b"{"), 400, "malformed_request", "clock bad json")
    x.svc.refresh(t, D)
    unchanged = x.svc.settle(t, D)
    ok(when(unchanged["researched_at"]) == when(body["researched_at"]), "rejected clock changed time")
    ok.status(x.svc.clock("2026-04-01T10:00:00+00:00"), 204)
    x.delay(2)
    x.svc.refresh(t, D)
    ok.status(x.svc.clock("2026-05-01T10:00:00+00:00"), 204)
    later = x.svc.settle(t, D)
    ok(when(later["researched_at"]) == when("2026-04-01T10:00:00+00:00"),
       f"build time must be when the request arrived: {later['researched_at']}")


@probe
def reset_replaces_state_and_bad_fixture_changes_nothing(x, ok):
    t, _ = x.fresh()
    k = key()
    x.svc.create(t, D, k)
    x.svc.settle(t, D)
    before = x.svc.dossier(t, D)
    dup = fixture("2030-01-01T00:00:00+00:00")
    dup["users"][1]["email"] = "ada@example.com"
    ok.status(x.svc.post("/_test/reset", json=dup), 422, "validation_failed", "duplicate email")
    r = x.svc.get(f"/dossiers/{D}", t)
    ok(r.status_code == 200 and r.json() == before, "failed reset changed state")
    ok.status(x.svc.post("/_test/reset", content=b"{"), 400, "malformed_request", "reset bad json")
    ok.status(x.svc.post("/_test/reset", json={"users": []}), 422, "validation_failed", "no now")
    odd = fixture()
    odd["users"][0]["password"] = "\ud800abcdefgh"
    r = x.svc.post("/_test/reset", content=json.dumps(odd).encode())
    ok(r.status_code in (204, 400, 422), f"surrogate fixture password -> {r.status_code}")
    if r.status_code == 204:
        x.svc.reset()
        t = x.svc.login()
        x.built(t)
        before = x.svc.dossier(t, D)
    x.svc.reset()
    ok.status(x.svc.get("/dossiers", t), 401, "unauthenticated", "old token after reset")
    t = x.svc.login()
    ok(x.svc.get("/dossiers", t).json() == {"dossiers": [], "has_more": False}, "dossiers survive reset")
    ok.status(x.svc.create(t, E, k), 202, what="old key after reset with new body")
    x.svc.settle(t, E)
    x.svc.reset({"now": NOW, "users": []})
    ok.status(x.svc.post("/auth/login", json={"email": "ada@example.com", "password": PASSWORD}),
              401, "unauthenticated", "user removed")
    for _ in range(5):
        x.svc.reset()


@probe
def reset_during_build_leaves_no_trace(x, ok):
    for seconds in (2, 4):
        t, _ = x.fresh()
        x.delay(seconds, ("search", "extract", "research"))
        x.svc.create(t, D)
        x.svc.create(t, E)
        time.sleep(0.4)
        started = time.monotonic()
        x.svc.reset()
        ok(time.monotonic() - started < 10, "reset slower than 10s")
        t = x.svc.login()
        x.mock.reset()
        r = x.svc.create(t, D)
        ok.status(r, 202, what="same domain right after reset")
        body = x.svc.settle(t, D)
        time.sleep(seconds + 1.5)
        listing = x.svc.get("/dossiers", t).json()["dossiers"]
        ok([d["domain"] for d in listing] == [D], f"after reset {listing}")
        after = x.svc.dossier(t, D)
        ok(after == body, f"old build changed the new dossier: {body['spent_units']} -> {after['spent_units']}")
        ok(after["spent_units"] <= x.units(), f"spent {after['spent_units']} > calls since reset {x.units()}")


# ---- provider failure and budget ---------------------------------------------------------

def check_dossier(x, ok, body, history, label):
    for f in FIELDS:
        got = body["fields"][f]
        ok((got["value"] is None) == (got["status"] == "unknown")
           and bool(got["citations"]) == (got["value"] is not None), f"{label} {f} shape {got}")
        for cite in got["citations"]:
            for p in citation_problems(x.corpus, history, body["domain"], f, got["value"], cite):
                ok(False, f"{label} {f}={got['value']!r}: {p} [{cite}]")
        if got["value"] is not None:
            ok(got["value"] in x.corpus.evidence(body["domain"])[f],
               f"{label} {f}={got['value']!r} not supported by evidence")


@probe
def all_providers_fail_build_failed(x, ok):
    for mode in ("error",):
        t, _ = x.fresh()
        for p in PROVIDERS:
            x.mock.fault(p, METHODS, mode)
        x.svc.create(t, D)
        body = x.svc.settle(t, D)
        ok(body["state"] == "failed" and body["researched_at"] is None and body["spent_units"] == 0
           and all(f["status"] == "unknown" for f in body["fields"].values()),
           f"{mode}: {body['state']} spent {body['spent_units']}")
        ok(x.units() == 0, "faulted calls cost units")
        x.mock.reset()
        x.svc.refresh(t, D)
        good = x.svc.settle(t, D)
        ok(good["state"] == "ready", f"recovery state {good['state']}")
        for p in PROVIDERS:
            x.mock.fault(p, METHODS, mode)
        x.svc.clock("2026-03-05T00:00:00+00:00")
        x.svc.refresh(t, D)
        bad = x.svc.settle(t, D)
        ok(bad["state"] == "failed" and bad["fields"] == good["fields"]
           and bad["researched_at"] == good["researched_at"]
           and bad["spent_units"] == good["spent_units"], f"failed refresh changed the dossier: {bad['state']}")
        r = x.svc.get("/dossiers", t).json()["dossiers"][0]
        ok(r["state"] == "failed" and r["legal_name"] == good["fields"]["legal_name"]["value"], f"list {r}")


@probe
def partial_faults_budget_and_citations(x, ok):
    scenarios = {
        "tavily down": [("tavily", METHODS, "error")],
        "nimble search error": [("nimble", ["search"], "error")],
        "nimble extract error": [("nimble", ["extract"], "error")],
        "nimble research error": [("nimble", ["research"], "error")],
        "nimble extract+research error": [("nimble", ["extract", "research"], "error")],
        "all rate_limit": [(p, METHODS, "rate_limit") for p in PROVIDERS],
        "nimble throttle": [("nimble", METHODS, "throttle")],
        "weather": "weather",
    }
    for name, faults in scenarios.items():
        t, _ = x.fresh()
        if faults == "weather":
            x.mock.weather(True)
        else:
            for f in faults:
                x.mock.fault(*f)
        history = []
        for domain in (D, E, "quillmate.test", "ashgrove-solar.test", "ostrava-mobility.test"):
            x.mock.reset() if False else None
            before = len(x.mock.log())
            x.svc.create(t, domain)
            body = x.svc.settle(t, domain, 90)
            calls = x.mock.log()[before:]
            history += calls
            units = sum(c["cost"] for c in calls)
            ok(body["state"] in ("ready", "failed"), f"{name} {domain} {body['state']}")
            ok(units == body["spent_units"], f"{name} {domain}: spent {body['spent_units']} log {units}")
            ok(units <= 80, f"{name} {domain}: budget {units}")
            if body["state"] == "ready":
                n = sum(1 for c in calls if c["method"] == "search" and c["status"] == 200
                        and c["query"] == domain)
                searched = any(c["method"] == "search" and c["status"] == 200 for c in calls)
                ok(n == 1 or not searched, f"{name} {domain}: {n} exact-domain searches")
            else:
                ok(not any(c["status"] == 200 for c in calls),
                   f"{name} {domain}: failed although a call succeeded")
            check_dossier(x, ok, body, history, f"{name} {domain}")
            if name == "tavily down":
                ev = x.corpus.evidence(domain)
                missed = [f for f in FIELDS if ev[f] and body["fields"][f]["value"] is None]
                ok(not missed, f"tavily down {domain}: missed {missed} although nimble answers")


@probe
def slow_calls_under_one_second_end_in_ten(x, ok):
    t, _ = x.fresh()
    x.delay(0.9, METHODS)
    for domain in ("quillmate.test", "ostrava-mobility.test", "ashgrove-solar.test", E):
        started = time.monotonic()
        x.svc.create(t, domain)
        body = x.svc.settle(t, domain, 30)
        took = time.monotonic() - started
        calls = [c["method"] for c in x.mock.log()]
        ok(took <= 10, f"{domain}: {took:.1f}s with 0.9s per call ({len(calls)} calls so far)")
        ok(body["state"] == "ready", f"{domain} {body['state']}")


@probe
def slow_calls_ten_seconds_not_abandoned(x, ok):
    """--slow: every call takes 10 s; the build must use the answers."""
    if not x.a.slow:
        return SKIP
    t, _ = x.fresh()
    normal = x.built(t, E)
    t, _ = x.fresh()
    x.delay(10, METHODS)
    x.svc.create(t, E)
    body = x.svc.settle(t, E, 300)
    ok(body["state"] == "ready", f"state {body['state']}")
    ok({f: v["value"] is None for f, v in body["fields"].items()}
       == {f: v["value"] is None for f, v in normal["fields"].items()}, "slow providers lose fields")
    ok(body["spent_units"] == x.units() <= 80, f"spent {body['spent_units']} log {x.units()}")
    return None


@probe
def many_builds_at_once(x, ok):
    t, _ = x.fresh()
    domains = sorted(x.corpus.companies)
    started = time.monotonic()
    rs = parallel(12, lambda i: x.svc.create(t, domains[i]))
    ok(all(r.status_code == 202 for r in rs), "creates")
    history_bodies = [x.svc.settle(t, d, 60) for d in domains]
    ok(time.monotonic() - started <= 10, f"12 concurrent builds took {time.monotonic() - started:.1f}s")
    history = x.mock.log()
    ok(sum(b["spent_units"] for b in history_bodies) == sum(c["cost"] for c in history),
       "sum spent_units != log units")
    for body in history_bodies:
        ok(body["spent_units"] <= 80, f"budget {body['domain']} {body['spent_units']}")
        ok(x.exact_searches(body["domain"]) == 1, f"{body['domain']} exact searches {x.exact_searches(body['domain'])}")
        check_dossier(x, ok, body, history, f"concurrent {body['domain']}")
        ev = x.corpus.evidence(body["domain"])
        wrong = [f for f in FIELDS if bool(ev[f]) != (body["fields"][f]["value"] is not None)]
        ok(not wrong, f"concurrent {body['domain']}: known/unknown wrong for {wrong}")


@probe
def unknown_company_and_unmatched_domain(x, ok):
    t, _ = x.fresh()
    body = x.built(t, "no-such-company.test")
    ok(body["state"] == "ready", f"state {body['state']}")
    ok(all(f["status"] == "unknown" for f in body["fields"].values()), f"invented {body['fields']}")
    ok(body["spent_units"] == x.units() <= 80, f"spent {body['spent_units']}")


# ---- listing -------------------------------------------------------------------------------

@probe
def list_filter_paging(x, ok):
    t, bob = x.fresh()
    domains = ["windrush-bakery.test", "ashgrove-solar.test", "mosaic-freight.test", "zzz-none.test"]
    for d in domains:
        x.built(t, d)
    x.mock.reset()
    s = x.svc
    body = s.get("/dossiers", bob).json()
    ok([d["domain"] for d in body["dossiers"]] == sorted(domains) and body["has_more"] is False,
       f"all/shared/sorted {body}")
    ok(set(body["dossiers"][0]) >= {"dossier_id", "domain", "state", "legal_name", "researched_at",
                                    "spent_units"}, f"item keys {body['dossiers'][0]}")

    def names(q):
        r = s.get("/dossiers", t, params=q)
        ok.status(r, 200, what=f"list {q}")
        return ([d["domain"] for d in r.json().get("dossiers", [])], r.json().get("has_more"))

    ok(names({"q": ""}) == (sorted(domains), False), "empty q")
    ok(names({"q": "ASHGROVE"})[0] == ["ashgrove-solar.test"], "q domain case")
    ok(names({"q": "bakery ltd"})[0] == ["windrush-bakery.test"], "q legal_name only")
    ok(names({"q": "Pty L"})[0] == ["mosaic-freight.test"], "q legal_name case")
    ok(names({"q": "nothing-here"}) == ([], False), "q none")
    ok(names({"q": "%"}) == ([], False), "q percent is literal")
    ok(names({"q": "_"}) == ([], False), "q underscore is literal")
    ok(names({"limit": "2"}) == (sorted(domains)[:2], True), "limit 2")
    ok(names({"limit": "2", "offset": "2"}) == (sorted(domains)[2:], False), "limit 2 offset 2")
    ok(names({"limit": "4"}) == (sorted(domains), False), "limit exact")
    ok(names({"offset": "99"}) == ([], False), "offset past end")
    ok(names({"limit": "200", "junk": "1"}) == (sorted(domains), False), "limit 200 + unknown param")
    ok(names({"q": "solar", "limit": "1"}) == (["ashgrove-solar.test"], False), "q then page")
    for param, bad in [("limit", v) for v in ("0", "201", "-1", "1e1", "4.0", "+4", "abc", "", " 4")] + [
            ("offset", v) for v in ("-1", "1.0", "+0", "x", "", "1e2")]:
        ok.status(s.get("/dossiers", t, params={param: bad}), 422, "validation_failed", f"{param}={bad!r}")
    for big in ("99999999999999999999999", "1" * 5000):
        r = s.get("/dossiers", t, params={"offset": big})
        ok(r.status_code == 200 and r.json() == {"dossiers": [], "has_more": False},
           f"S1-079 huge offset -> {r.status_code} {r.text[:100]}")
        ok.status(s.get("/dossiers", t, params={"limit": big}), 422, "validation_failed", "S1-079 huge limit")
    r = s.get("/dossiers?limit=1&limit=abc", t)
    ok(r.status_code == 200 and len(r.json()["dossiers"]) == 1, f"A-20 repeated param {r.text[:100]}")
    ok(x.mock.log() == [], "listing made provider calls")


@probe
def hostile_inputs_no_5xx(x, ok):
    t, _ = x.fresh()
    s = x.svc
    payloads = [b"[" * 100000 + b"]" * 100000, b'{"domain": "' + b"a" * 200000 + b'"}',
                b'{"domain": "\\u0000.test"}', b'{"domain": "\\ud800.test"}', b"null", b"123",
                b'{"domain": null}', b'{"domain": 1e999}', b"{" * 50000]
    def send(raw):
        try:
            r = s.post("/auth/signup", content=raw)
            ok(r.status_code < 500, f"signup {raw[:40]!r} len {len(raw)} -> {r.status_code}")
        except Exception as exc:  # noqa: BLE001
            ok(False, f"signup {raw[:40]!r} len {len(raw)} -> no response: {exc}")
    for raw in payloads:
        send(raw)
        r = s.req("POST", "/dossiers", t, idem=key(), content=raw,
                  headers={"Content-Type": "application/json"})
        ok(400 <= r.status_code < 500, f"payload {raw[:40]!r} -> {r.status_code} {r.text[:100]}")
    for body in ({"email": "a@\u0000.com", "password": "x" * 100000, "display_name": "a"},
                 {"email": "\ud800@x.com", "password": "12345678", "display_name": "\ud800"}):
        r = s.post("/auth/signup", content=json.dumps(body).encode())
        ok(r.status_code < 500, f"signup odd -> {r.status_code}")
    for q in ("limit=" + "1" * 5000, "offset=" + "1" * 5000):
        r = s.get("/dossiers?" + q, t)
        ok(r.status_code < 500, f"5000-digit {q.split('=')[0]} -> {r.status_code} {r.text[:100]}")
    for path in ("/auth/login", "/_test/clock", "/_test/reset"):
        r = s.post(path, content=b"[" * 100000 + b"]" * 100000)
        ok(400 <= r.status_code < 500, f"deep nesting {path} -> {r.status_code}")
    for path in ("/dossiers/%00.test", "/dossiers/%ff.test", "/dossiers?q=%00", "/dossiers/" + "a" * 5000):
        r = s.get(path, t)
        ok(r.status_code < 500, f"{path[:40]} -> {r.status_code}")


@probe
def fifty_concurrent_requests(x, ok):
    t, bob = x.fresh()
    domains = sorted(x.corpus.companies)
    s = x.svc
    for d in domains[:3]:
        x.built(t, d)
    s.slowest = 0.0

    def one(i):
        kind = i % 6
        if kind == 0:
            return s.create(t, domains[i % 12])
        if kind == 1:
            return s.get(f"/dossiers/{domains[i % 3]}", bob)
        if kind == 2:
            return s.get("/dossiers", t)
        if kind == 3:
            return s.post("/auth/signup", json={"email": f"c{i}@x.com", "password": "12345678",
                                                "display_name": "C"})
        if kind == 4:
            return s.post("/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
        return s.refresh(bob, domains[i % 3])

    for _ in range(3):
        rs = parallel(50, one)
        ok(all(r.status_code < 500 for r in rs), "5xx under load")
        s.reset() if False else None
        s.post("/_test/clock", json={"now": "2027-01-01T00:00:00+00:00"})
        rs = parallel(50, lambda i: s.post("/auth/login", json={"email": "ada@example.com", "password": PASSWORD}))
        ok(all(r.status_code == 200 for r in rs), "50 logins")
        parallel(50, lambda i: one(i) if i % 6 != 3 else s.get("/health"))
    ok(s.slowest < 5.0, f"slowest request {s.slowest:.2f}s (limit 5s)")
    for d in s.get("/dossiers?limit=200", t).json()["dossiers"]:
        s.settle(t, d["domain"])


# ---- export and import -------------------------------------------------------------------

def snapshot(svc, token):
    listing = svc.get("/dossiers?limit=200", token).json()
    return listing, {d["domain"]: svc.dossier(token, d["domain"]) for d in listing["dossiers"]}


@probe
def export_import_round_trip(x, ok):
    t, bob = x.fresh()
    source, target = x.svc, x.svc2 or x.svc
    signed = source.post("/auth/signup", json={"email": "zed@example.com", "password": "zed-secret-pw",
                                               "display_name": "Zed"}).json()
    k1, k2, kbad = key(), key(), key()
    r1 = source.create(t, D, k1)
    source.settle(t, D)
    r2 = source.refresh(bob, D, k2)
    source.settle(t, D)
    x.built(t, E)
    for p in PROVIDERS:
        x.mock.fault(p, METHODS, "error")
    source.create(t, "quillmate.test")
    source.settle(t, "quillmate.test")
    x.mock.reset()
    source.create(t, "bad", kbad)
    before = snapshot(source, t)
    ex = source.get("/_test/export")
    ok.status(ex, 200)
    doc = ex.json()
    ok(doc.get("track") == "dossier" and doc.get("format_version") == 1
       and isinstance(doc.get("state"), dict), f"export envelope {str(doc)[:200]}")
    ok("zed-secret-pw" not in ex.text and PASSWORD not in ex.text, "plaintext password in export")
    x.built(t, "ashgrove-solar.test")
    # destination has other data that import must remove
    target.reset({"now": "2027-07-07T00:00:00+00:00", "users": [
        {"id": "u_eve", "email": "eve@example.com", "password": PASSWORD, "display_name": "Eve"}]})
    eve = target.login("eve@example.com")
    target.create(eve, "tidemark-energy.test")
    target.settle(eve, "tidemark-energy.test")
    x.mock.reset()
    for attempt in range(2):
        ok.status(target.post("/_test/import", json=doc, timeout=10), 204, what=f"import {attempt}")
        ok(snapshot(target, t) == before, f"import {attempt}: dossiers differ")
    ok.status(target.get("/dossiers", eve), 401, "unauthenticated", "destination token must be gone")
    ok.status(target.post("/auth/login", json={"email": "eve@example.com", "password": PASSWORD}),
              401, "unauthenticated", "destination user must be gone")
    ok.status(target.get("/dossiers", signed["token"]), 200, what="signup token after import")
    r = target.post("/auth/login", json={"email": "zed@example.com", "password": "zed-secret-pw"})
    ok(r.status_code == 200 and r.json()["user_id"] == signed["user_id"], f"login after import {r.text}")
    ok(target.login() is not None, "seeded login after import")
    for token, path, k, original, body in ((t, "/dossiers", k1, r1, {"domain": D}),
                                           (bob, f"/dossiers/{D}/refresh", k2, r2, None)):
        r = target.req("POST", path, token, idem=k, json=body)
        ok(r.status_code == 200 and r.json() == original.json(), f"replay {path} after import {r.status_code} {r.text}")
    ok.status(target.post("/dossiers", t, idem=k1, json={"domain": E}), 409, "idempotency_key_reuse")
    ok(x.mock.log() == [], "import or replay made provider calls")
    # invalid imports change nothing
    for bad in ({}, {**doc, "track": "other"}, {**doc, "format_version": 2},
                {**doc, "format_version": "1"}, {k: v for k, v in doc.items() if k != "state"},
                {**doc, "state": []}, {**doc, "state": {}}, {**doc, "state": {"junk": 1}},
                {**doc, "state": {k: "junk" for k in doc.get("state", {})}},
                {**doc, "state": {k: [None] for k in doc.get("state", {})}}):
        r = target.post("/_test/import", json=bad)
        ok.status(r, (422, 400) if bad.get("format_version") == "1" or bad.get("state") == [] else 422,
                  what=f"invalid import {str(bad)[:100]}")
    ok.status(target.post("/_test/import", content=b"{"), 400, "malformed_request", "import bad json")
    ok(snapshot(target, t) == before, "invalid import changed state")
    ok.status(target.create(t, "bad", kbad), 422, "validation_failed", "failed key stays unclaimed")
    ok.status(target.create(t, "pemberton-analytics.test", kbad), 202, what="failed key reusable after import")
    target.settle(t, "pemberton-analytics.test")
    ok.status(target.create(t, "brightwater-labs.test"), 202, what="new ids after import do not collide")
    target.settle(t, "brightwater-labs.test")
    ids = [d["dossier_id"] for d in target.get("/dossiers?limit=200", t).json()["dossiers"]]
    ok(len(ids) == len(set(ids)), f"duplicate dossier ids after import {ids}")
    target.reset()
    ok.status(target.get("/dossiers", signed["token"]), 401, "unauthenticated", "reset clears imported")


@probe
def export_during_build(x, ok):
    t, _ = x.fresh()
    done = x.built(t, D)
    x.delay(3, ("search",))
    x.svc.refresh(t, D)
    kn = key()
    started = x.svc.create(t, E, kn)
    time.sleep(0.3)
    doc = x.svc.get("/_test/export").json()
    ok(x.svc.dossier(t, D)["state"] == "building", "export must not disturb the build")
    x.svc.settle(t, D)
    x.svc.settle(t, E)
    target = x.svc2 or x.svc
    ok.status(target.post("/_test/import", json=doc, timeout=10), 204)
    got = target.dossier(t, D)
    ok(got["state"] == "ready" and got["fields"] == done["fields"]
       and got["researched_at"] == done["researched_at"], f"mid-refresh import {got['state']}")
    first = target.dossier(t, E)
    ok(first["state"] == "failed" and first["researched_at"] is None
       and all(f["status"] == "unknown" for f in first["fields"].values()),
       f"mid-first-build import {first['state']}")
    r = target.create(t, E, kn)
    ok(r.status_code == 200 and r.json() == started.json(), f"replay of mid-build create {r.text}")
    x.mock.reset()
    ok.status(target.refresh(t, E), 202, what="refresh after import")
    ok(target.settle(t, E)["state"] == "ready", "build after import")


@probe
def export_import_clock_unchanged(x, ok):
    t, _ = x.fresh("2026-01-01T00:00:00+00:00")
    doc = x.svc.get("/_test/export").json()
    target = x.svc2 or x.svc
    target.reset(fixture("2028-01-01T00:00:00+00:00"))
    ok.status(target.post("/_test/import", json=doc), 204)
    ok.status(target.clock("2027-12-31T00:00:00+00:00"), 422, "validation_failed",
              "clock after import must be the destination's, not the export's")


# ---- more API requirements ------------------------------------------------------------------

RFC3339 = re.compile(r"\d{4}-\d\d-\d\dT\d\d:\d\d:\d\d(\.\d+)?(Z|[+-]\d\d:\d\d)")


@probe
def unknown_fields_params_ids_timestamps_content_types(x, ok):
    x.mock.reset()
    s = x.svc
    json_type = lambda r: r.headers.get("content-type", "").replace(" ", "").lower() == "application/json;charset=utf-8"
    ok.status(s.post("/_test/reset?q=1", json={**fixture(), "zz": 1}), 204)
    ok.status(s.post("/_test/clock?q=1", json={"now": NOW, "zz": 1}), 204)
    r = s.post("/auth/login?q=1", json={"email": "ada@example.com", "password": PASSWORD, "zz": 1})
    ok.status(r, 200)
    t = r.json()["token"]
    ok(len(r.json()["user_id"]) <= 64 and json_type(r), "login id/content type")
    ok.status(s.get("/health?x=1"), 200)
    r = s.req("POST", "/dossiers?x=1", t, idem="same-key", json={"domain": D})
    ok.status(r, 202, what="create with query string")
    ok(len(r.json()["dossier_id"]) <= 64 and json_type(r), f"202 content type {r.headers.get('content-type')}")
    again = s.req("POST", "/dossiers", t, idem="same-key", json={"domain": D})
    ok(again.status_code == 200 and again.json() == r.json(), f"A-12 query string not part of scope {again.text}")
    s.settle(t, D)
    r = s.get(f"/dossiers/{D}?x=1", t)
    ok.status(r, 200)
    ok(json_type(r) and (r.json()["researched_at"] is None or RFC3339.fullmatch(r.json()["researched_at"])),
       f"researched_at {r.json().get('researched_at')}")
    for bad in (s.get("/dossiers", None), s.get("/nope", t), s.get("/dossiers?limit=0", t)):
        ok(json_type(bad), f"error content type {bad.headers.get('content-type')}")
    doc = s.get("/_test/export?x=1").json()
    ok.status(s.post("/_test/import?x=1", json={**doc, "zz": 1}), 204, what="import envelope extra field")


@probe
def no_effect_requests_and_failed_dossier(x, ok):
    """S1-127, S1-130, S1-142, A-27."""
    t, _ = x.fresh()
    s = x.svc
    for r in (s.create(t, "bad"), s.post("/dossiers", t, idem=key(), json={}),
              s.post("/dossiers", t, json={"domain": D}), s.refresh(t, D), s.create(None, D)):
        ok(400 <= r.status_code < 500, f"rejected {r.status_code}")
    time.sleep(0.5)
    ok(s.get("/dossiers", t).json()["dossiers"] == [] and x.mock.log() == [], "rejected request had effects")
    for p in PROVIDERS:
        x.mock.fault(p, METHODS, "error")
    s.create(t, D)
    ok(s.settle(t, D)["state"] == "failed", "expected failed")
    x.mock.reset()
    r = s.create(t, D)
    ok(r.status_code == 200 and r.json()["state"] == "failed", f"A-27 {r.text}")
    time.sleep(0.5)
    ok(x.mock.log() == [], "re-POST of failed dossier called a provider")
    x.built(t, E)
    x.mock.reset()
    ok(s.create(t, E).json()["state"] == "ready", "existing ready")
    time.sleep(0.5)
    ok(x.mock.log() == [], "existing-dossier POST called a provider")


@probe
def reads_consistent_during_refresh(x, ok):
    """S1-134, S1-137, S1-145, A-10."""
    t, _ = x.fresh()
    s = x.svc
    first = x.built(t, D)
    legal = first["fields"]["legal_name"]["value"]
    s.clock("2026-06-01T00:00:00+00:00")
    x.delay(2)
    s.refresh(t, D)
    spent, seen = first["spent_units"], []
    while True:
        body = s.dossier(t, D)
        ok(body["spent_units"] >= spent, f"spent_units decreased {spent} -> {body['spent_units']}")
        spent = body["spent_units"]
        if body["state"] != "building":
            break
        ok(body["fields"] == first["fields"] and body["researched_at"] == first["researched_at"],
           "mixed builds while building")
        row = s.get("/dossiers", t, params={"q": (legal or D)[:10]}).json()["dossiers"]
        if not seen:
            ok(bool(row) and row[0]["legal_name"] == legal, f"S1-145 list during refresh {row}")
        seen.append(1)
        time.sleep(0.05)
    ok(bool(seen), "never observed building")


@probe
def path_decoding(x, ok):
    """A-19."""
    t, _ = x.fresh()
    x.built(t, D)
    ok.status(x.svc.get("/dossiers/%57indrush-bakery%2Etest", t), 200, what="percent-encoded domain")
    for path in (f"/dossiers/{D}%2Fabout", "/dossiers/https%3A%2F%2Facme.test", "/dossiers/a%20b.test"):
        ok.status(x.svc.get(path, t), 422, "validation_failed", f"A-19 GET {path}")
        ok.status(x.svc.req("POST", path + "/refresh", t, idem=key()), 422, "validation_failed",
                  f"A-19 refresh {path}")
    ok.status(x.svc.get(f"/dossiers/{D}/about", t), 404, "not_found", "literal extra segment")


@probe
def default_limit_and_large_state(x, ok):
    """S1-149, S1-167, S1-148."""
    t, _ = x.fresh()
    s = x.svc
    domains = [f"load-{i:03d}.test" for i in range(200)]
    rs = parallel(20, lambda i: s.create(t, domains[i]))
    rs += [s.create(t, d) for d in domains[20:]]
    ok(all(r.status_code == 202 for r in rs), "200 creates")
    for d in domains:
        s.settle(t, d)
    body = s.get("/dossiers", t).json()
    ok([d["domain"] for d in body["dossiers"]] == domains[:50] and body["has_more"] is True, "default limit 50")
    body = s.get("/dossiers?offset=150", t).json()
    ok(len(body["dossiers"]) == 50 and body["has_more"] is False, "offset 150")
    started = time.monotonic()
    doc = s.get("/_test/export").json()
    target = x.svc2 or s
    ok.status(target.post("/_test/import", json=doc), 204)
    ok(time.monotonic() - started < 10, "export+import over 10s")
    ok(len(target.get("/dossiers?limit=200", t).json()["dossiers"]) == 200, "200 after import")


@probe
def import_cancels_destination_build(x, ok):
    """S1-179, A-22."""
    t, _ = x.fresh()
    x.built(t, D)
    doc = x.svc.get("/_test/export").json()
    target = x.svc2 or x.svc
    target.reset()
    tt = target.login()
    x.delay(3)
    target.create(tt, D)
    target.create(tt, E)
    time.sleep(0.3)
    ok.status(target.post("/_test/import", json=doc), 204)
    first = snapshot(target, t)
    time.sleep(4)
    ok(snapshot(target, t) == first, "old build changed imported state")
    ok([d["domain"] for d in first[0]["dossiers"]] == [D], f"imported list {first[0]}")


def mutations(node, path=()):
    """Every position of a JSON value, for replacing it."""
    yield path
    items = node.items() if isinstance(node, dict) else enumerate(node) if isinstance(node, list) else ()
    for k, v in items:
        yield from mutations(v, path + (k,))


@probe
def import_fuzz_never_guard_400(x, ok):
    """S1-166: a well-formed JSON import is 204 or 422 (never the catch-all 400 or a 5xx); a
    422 changes nothing; after a 204 every read, export and replay still works."""
    t, _ = x.fresh()
    s = x.svc
    k = key()
    s.create(t, D, k)
    s.settle(t, D)
    doc = s.get("/_test/export").json()
    base = snapshot(s, t)
    seen, positions = set(), []
    for path in mutations(doc):
        shape = tuple("#" if isinstance(p, int) else p for p in path)
        if shape not in seen:
            seen.add(shape)
            positions.append(path)
    values = (None, 5, -1, 1.5, True, "", "x", [], {}, [None], 10 ** 30, "\ud800",
              json.loads("[" * 900 + "]" * 900))
    for path in positions[1:]:
        for value in values:
            mutated = json.loads(json.dumps(doc))
            node = mutated
            for p in path[:-1]:
                node = node[p]
            node[path[-1]] = value
            label = f"import {'.'.join(map(str, path))}={json.dumps(value)[:20]}"
            r = s.post("/_test/import", content=json.dumps(mutated).encode())
            ok(r.status_code in (204, 422), f"{label} -> {r.status_code} {r.text[:120]}")
            if r.status_code == 422:
                ok(s.get("/dossiers", t).status_code == 200, f"{label}: 422 changed state")
                continue
            for read in (s.get("/_test/export"), s.get("/health")):
                ok(read.status_code == 200, f"{label}: then export/health {read.status_code} {read.text[:100]}")
            r = s.post("/auth/login", json={"email": "ada@example.com", "password": PASSWORD})
            ok(r.status_code in (200, 401), f"{label}: then login {r.status_code} {r.text[:100]}")
            if r.status_code == 200:
                tk = r.json()["token"]
                for read in (s.get("/dossiers", tk), s.get(f"/dossiers/{D}", tk),
                             s.req("POST", "/dossiers", tk, idem=k, json={"domain": D})):
                    ok(read.status_code in (200, 202, 404, 409), f"{label}: then {read.request.url.path} "
                       f"{read.status_code} {read.text[:100]}")
            ok.status(s.post("/_test/import", json=doc), 204, what=f"{label}: restore")
    ok(snapshot(s, t) == base, "restore differs")


@probe
def reset_and_import_stop_provider_calls(x, ok):
    """A-22: after a reset or import, calls already sent may still be answered, but a replaced
    build makes no new one. Every call is delayed 2 s, so a call logged more than 2.5 s after
    the swap was sent after it. Swapping at several moments catches each phase of a build."""
    for how in ("reset", "import"):
        for after in (0.5, 2.5, 4.5, 6.5):
            t, _ = x.fresh()
            doc = x.svc.get("/_test/export").json()
            x.delay(2, METHODS)
            for domain in ("ostrava-mobility.test", "quillmate.test", D):
                x.svc.create(t, domain)
            time.sleep(after)
            if how == "reset":
                x.svc.reset()
            else:
                ok.status(x.svc.post("/_test/import", json=doc), 204)
            time.sleep(2.5)
            before = len(x.mock.log())
            time.sleep(9)
            late = x.mock.log()[before:]
            ok(not late, f"A-22 {how} after {after}s: {len(late)} calls sent after the swap: "
                         f"{[(c['provider'], c['method']) for c in late][:6]}")


@probe
def audit_gaps(x, ok):
    """Cases the code audit of 657b331 found that this set had missed."""
    t, _ = x.fresh()
    s = x.svc
    ok.status(s.create(t, "www.www.windrush-bakery.test"), 202, what="www.www create")
    s.settle(t, "www.www.windrush-bakery.test")
    doc = s.get("/_test/export").json()
    ok.status(s.post("/_test/import", json=doc), 204, what="import of an export holding a www.x dossier")
    for path in ("/dossiers/", f"/dossiers/{D}/", "/health/"):
        ok.status(s.get(path, t), 404, "not_found", f"A-18 trailing slash {path}")
    for raw in (b'{"domain": "a.test", "n": NaN}', b'{"domain": "a.test", "n": Infinity}'):
        ok.status(s.req("POST", "/dossiers", t, idem=key(), content=raw), 400, "malformed_request",
                  f"non-JSON constant {raw!r}")
    ok.status(s.post("/_test/reset", json={"now": "not a time", "users": "x"}), 400,
              "malformed_request", "A-15 wrong type wins over invalid value in reset")
    bad = fixture("not a time")
    bad["users"][0]["email"] = 5
    ok.status(s.post("/_test/reset", json=bad), 400, "malformed_request", "A-15 nested wrong type wins")
    ok.status(s.get("/dossiers", t), 200, what="rejected resets changed nothing")


@probe
def fifty_builds_at_once_end_in_ten(x, ok):
    """S1-121 / S1-014: 50 requests in flight, providers answering at once: every build ends
    within 10 s of its request. The companies have no pages, so every field stays unknown."""
    t, _ = x.fresh()
    domains = [f"ghost-{key()[:8]}.test" for _ in range(50)]
    started, ended = time.monotonic(), {}
    rs = parallel(50, lambda i: x.svc.create(t, domains[i]))
    ok(all(r.status_code == 202 for r in rs), "creates")
    while len(ended) < 50 and time.monotonic() - started < 120:
        for row in x.svc.get("/dossiers?limit=200", t).json()["dossiers"]:
            if row["state"] != "building":
                ended.setdefault(row["domain"], time.monotonic() - started)
        time.sleep(0.2)
    late = sum(v > 10 for v in ended.values()) + 50 - len(ended)
    ok(late == 0, f"{late}/50 builds took over 10 s; slowest {max(ended.values(), default=0):.1f}s; "
                  f"{len(x.mock.log())} provider calls")


def knowns_and_misses(x, body):
    evidence = x.corpus.evidence(body["domain"])
    return [f for f in FIELDS if evidence[f] and body["fields"][f]["value"] is None]


@probe
def rate_limited_searches_do_not_disable_search(x, ok):
    """F3: every nimble search call is refused until its fourth attempt (mock rule). One call
    refused on all its attempts must not stop the build from making later searches."""
    for domain in ("ashgrove-solar.test", "brightwater-labs.test", "mosaic-freight.test",
                   "tidemark-energy.test", D):
        t, _ = x.fresh()
        x.mock.fault("nimble", ["search"], "rate_limit")
        x.svc.create(t, domain)
        body = x.svc.settle(t, domain, 120)
        calls = x.mock.log()
        searches = [c for c in calls if c["method"] == "search" and c["provider"] == "nimble"]
        answered = [c["query"] for c in searches if c["status"] == 200]
        refused = {c["query"] for c in searches if c["status"] == 429} - set(answered)
        missed = knowns_and_misses(x, body)
        ok(not missed, f"{domain}: missed {missed}; state {body['state']} spent {body['spent_units']}; "
                       f"{len(searches)} search attempts, {len(answered)} answered, "
                       f"{len(refused)} queries given up")


@probe
def extract_fault_cleared_during_the_build(x, ok):
    """F3: extract errors until the first extract has been tried (and, second case, until
    one extract call has used up its attempts), then works again."""
    for attempts in (1, 3):
        for domain in ("ostrava-mobility.test", "ashgrove-solar.test", "quillmate.test"):
            t, _ = x.fresh()
            x.mock.fault("nimble", ["extract"], "error")
            x.mock.fault("nimble", ["research"], "delay", 3)
            x.svc.create(t, domain)
            deadline = time.monotonic() + 60
            while time.monotonic() < deadline:
                tried = [c for c in x.mock.log() if c["method"] == "extract"]
                per_url = [sum(c["urls"] == u["urls"] for c in tried) for u in tried]
                if per_url and max(per_url) >= attempts:
                    break
                if x.svc.dossier(t, domain)["state"] != "building":
                    break
                time.sleep(0.02)
            x.mock.fault("nimble", ["extract"], "none")
            body = x.svc.settle(t, domain, 120)
            extracts = [c for c in x.mock.log() if c["method"] == "extract"]
            good = sum(c["status"] == 200 for c in extracts)
            missed = knowns_and_misses(x, body)
            ok(not missed, f"cleared after {attempts} attempt(s), {domain}: missed {missed}; "
                           f"{len(extracts)} extract attempts, {good} answered, spent {body['spent_units']}")


@probe
def newline_in_path_domain(x, ok):
    """F11: %0A inside a domain is invalid (422); at the end it is surrounding whitespace,
    which normalisation removes."""
    t, _ = x.fresh()
    x.built(t, D)
    ok.status(x.svc.get(f"/dossiers/{D}%0Ax", t), 422, "validation_failed", "GET a%0Ax")
    ok.status(x.svc.req("POST", f"/dossiers/{D}%0Ax/refresh", t, idem=key()), 422,
              "validation_failed", "refresh a%0Ax")
    ok.status(x.svc.get(f"/dossiers/{D}%0A", t), 200, what="GET with trailing %0A")
    ok.status(x.svc.req("POST", f"/dossiers/{D}%0A/refresh", t, idem=key()), 202,
              what="refresh with trailing %0A")
    x.svc.settle(t, D)


@probe
def reset_in_a_refresh_first_half_second(x, ok):
    """A-22 / R-02b: a refresh waits up to 0.5 s for its domain search before re-reading; a
    reset or import inside that window must leave nothing running."""
    for how in ("reset", "import"):
        for after in (0.05, 0.2, 0.45, 0.6):
            t, _ = x.fresh()
            for d in (D, E):
                x.built(t, d)
            doc = x.svc.get("/_test/export").json()
            x.mock.reset()
            x.delay(2, METHODS)
            for d in (D, E):
                x.svc.refresh(t, d)
            time.sleep(after)
            if how == "reset":
                x.svc.reset()
            else:
                ok.status(x.svc.post("/_test/import", json=doc), 204)
            time.sleep(2.6)
            before = len(x.mock.log())
            time.sleep(6)
            late = x.mock.log()[before:]
            ok(not late, f"A-22 refresh, {how} after {after}s: {len(late)} calls sent after the swap "
                         f"{[(c['method'], c['urls'] or c['query']) for c in late][:4]}")


def main():
    p = args_parser(__doc__)
    p.add_argument("-k", default="", help="only probes whose name contains this")
    p.add_argument("--slow", action="store_true")
    p.add_argument("--stage", type=int, default=1, choices=(1, 2))
    a = p.parse_args()
    x = Ctx(a)
    failed = passed = skipped = 0
    for fn in PROBES:
        if a.k not in fn.__name__:
            continue
        ok = Checks()
        result = None
        try:
            result = fn(x, ok)
        except Exception as exc:  # noqa: BLE001
            ok.bad.append(f"crashed: {type(exc).__name__}: {exc}\n{traceback.format_exc(limit=-3)}")
        for svc in filter(None, (x.svc, x.svc2)):
            for line in svc.server_errors:
                ok.bad.append("5xx: " + line)
            svc.server_errors.clear()
        if result is SKIP:
            skipped += 1
            print(f"SKIP {fn.__name__}")
        elif ok.bad:
            failed += 1
            print(f"FAIL {fn.__name__}")
            for line in list(dict.fromkeys(ok.bad))[:25]:
                print(f"     {line}")
            if len(set(ok.bad)) > 25:
                print(f"     ... {len(set(ok.bad)) - 25} more")
        else:
            passed += 1
            print(f"PASS {fn.__name__}")
        sys.stdout.flush()
    x.mock.reset()
    print(f"probes: {passed} passed, {failed} failed, {skipped} skipped"
          + ("" if a.service2 else "  (no --service2: import was into the source instance)"))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
