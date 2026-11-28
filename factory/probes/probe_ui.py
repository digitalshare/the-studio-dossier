"""Behaviour probes for the stage-2 screens (stage-2.md, Screens and Upgrade).

    <kickoff venv>/bin/python probe_ui.py [--service URL] [--mock URL] [--source URL] [-k SUBSTR]

`--service` is the stage-2 service. `--source` is a running stage-1 service (the frozen image at
03155744) for the upgrade probes. Every probe resets the services and the mock itself.
"""
import json
import re
import sys
import time
import traceback

import httpx
from playwright.sync_api import expect, sync_playwright

from appendixa import FIELDS, collapse, sentences, supported_value
from common import PASSWORD, Mock, Service, args_parser, fixture, key
from stage2 import Corpus2, rank_key

CONTESTED, UNKNOWN, PLAIN = "mosaic-freight.test", "ashgrove-solar.test", "windrush-bakery.test"
PROBES = []
expect.set_options(timeout=12000)


def probe(fn):
    PROBES.append(fn)
    return fn


class X:
    def __init__(self, a, browser):
        self.a, self.browser = a, browser
        self.svc, self.mock = Service(a.service, timeout=15), Mock(a.mock, a.token)
        self.src = Service(a.source, timeout=15) if a.source else None
        self.corpus = Corpus2(a.corpus)
        self.bad, self.contexts = [], []

    def ok(self, cond, what):
        if not cond:
            self.bad.append(what)

    def fresh(self):
        self.mock.reset()
        self.svc.reset(fixture())
        return self.svc.login()

    def built(self, token, domain, svc=None):
        svc = svc or self.svc
        r = svc.create(token, domain)
        assert r.status_code == 202, f"create {domain}: {r.status_code} {r.text[:200]}"
        return svc.settle(token, domain)

    def page(self, signed=True):
        context = self.browser.new_context(base_url=self.a.service)
        context.set_default_timeout(12000)
        self.contexts.append(context)
        page = context.new_page()
        page.errors = []
        page.on("pageerror", lambda e: page.errors.append(str(e)))
        if signed:
            self.sign_in(page)
        return page

    def sign_in(self, page):
        page.goto("/login")
        page.get_by_test_id("login-email").fill("ada@example.com")
        page.get_by_test_id("login-password").fill(PASSWORD)
        page.get_by_test_id("login-submit").click()
        expect(page.get_by_test_id("current-user")).to_be_visible()

    def searches(self, domain):
        return sum(c["method"] == "search" and c["query"] == domain and c["status"] == 200 for c in self.mock.log())


def tid(page, name):
    return page.get_by_test_id(name)


def ids(page, pattern):
    found = page.eval_on_selector_all("[data-testid]", "els => els.map(e => e.getAttribute('data-testid'))")
    return [n for n in found if re.fullmatch(pattern, n)]


def links(locator):
    return locator.evaluate("el => [el.closest('a[href]'), el.matches('a[href]') ? el : null, ...el.querySelectorAll('a[href]')]"
                            ".filter(Boolean).map(a => a.getAttribute('href'))")


def text(locator):
    return " ".join((locator.text_content() or "").split())


def wait_for(fn, seconds=8):
    deadline = time.monotonic() + seconds
    while True:
        value = fn()
        if value or time.monotonic() > deadline:
            return value
        time.sleep(0.1)


# ---- route negotiation -------------------------------------------------------------------

@probe
def accept_negotiation_and_routes(x):
    t = x.fresh()
    x.built(t, PLAIN)
    x.mock.reset()
    base, auth = x.a.service, {"Authorization": f"Bearer {t}"}
    url = f"{base}/dossiers/{PLAIN}"
    for accept in ("text/html", "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"):
        for headers in ({"Accept": accept}, {**auth, "Accept": accept}):
            r = httpx.get(url, headers=headers)
            x.ok(r.status_code == 200 and r.headers.get("content-type", "").startswith("text/html"),
                 f"UI for Accept {accept!r} auth={'Authorization' in headers}: {r.status_code} {r.headers.get('content-type')}")
    for headers in (auth, {**auth, "Accept": "application/json"}, {**auth, "Accept": "*/*"}):
        r = httpx.get(url, headers=headers)
        x.ok(r.status_code == 200 and r.headers["content-type"].startswith("application/json")
             and r.json()["domain"] == PLAIN, f"JSON for {headers.get('Accept')}: {r.status_code} {r.headers.get('content-type')}")
    r = httpx.get(url)
    x.ok(r.status_code == 401 and r.headers["content-type"].startswith("application/json"),
         f"API without token and without Accept must be JSON 401: {r.status_code}")
    r = httpx.get(f"{base}/dossiers", headers=auth)
    x.ok(r.headers["content-type"].startswith("application/json"), "GET /dossiers stays the API")
    for path in ("/", "/contested", "/signup", "/login", f"/dossiers/{PLAIN}/evidence",
                 f"/dossiers/WWW.{PLAIN.upper()}./evidence", "/dossiers/never-asked.test"):
        r = httpx.get(base + path, headers={"Accept": "text/html"})
        x.ok(r.status_code == 200 and r.headers.get("content-type", "").startswith("text/html"),
             f"browser route {path}: {r.status_code} {r.headers.get('content-type')}")
        for ref in re.findall(r"""(?:src|href)=["'](https?:)?//[^"']+""", r.text):
            x.ok(False, f"{path}: external asset reference in HTML {ref}")
    page = x.page()
    for path in (f"/dossiers/WWW.{PLAIN.upper()}.", f"/dossiers/WWW.{PLAIN.upper()}./evidence"):
        page.goto(path)
        if not path.endswith("evidence"):
            expect(tid(page, "dossier-domain")).to_have_text(PLAIN)
        else:
            expect(tid(page, "evidence-legal_name")).to_be_attached()
            x.ok(bool(wait_for(lambda: ids(page, "candidate-legal_name-1"))), f"{path}: no candidates for a spelled-out domain")
    x.ok(x.mock.log() == [], "browser routes caused provider calls")


# ---- screen contracts --------------------------------------------------------------------

def check_dossier_screen(x, page, body):
    d = body["domain"]
    expect(tid(page, "dossier-domain")).to_have_text(d)
    x.ok(tid(page, "dossier-domain").text_content() == d, f"dossier-domain text {tid(page, 'dossier-domain').text_content()!r}")
    expect(tid(page, "dossier-state")).to_have_text(body["state"])
    x.ok(tid(page, "dossier-state").text_content() == body["state"], "dossier-state text must be exactly the state")
    x.ok(tid(page, "dossier-spent").get_attribute("data-units") == str(body["spent_units"]), "data-units")
    x.ok(len(ids(page, "dossier-researched-at")) == (body["researched_at"] is not None), "dossier-researched-at presence")
    order = ids(page, "field-(" + "|".join(FIELDS) + ")")
    x.ok(order == [f"field-{f}" for f in FIELDS], f"field order {order}")
    for f, field in ((f, body["fields"][f]) for f in FIELDS):  # stage 3: executives has no testids
        x.ok(tid(page, f"field-{f}").get_attribute("data-status") == field["status"], f"{f} data-status")
        values = ids(page, f"field-value-{f}")
        x.ok(len(values) == (field["value"] is not None), f"{f} field-value presence")
        if values and field["value"] is not None:
            x.ok(tid(page, f"field-value-{f}").get_attribute("data-value") == str(field["value"]), f"{f} data-value")
            x.ok(text(tid(page, f"field-value-{f}")) != "", f"{f} empty value text")
        x.ok(len(ids(page, f"field-contested-{f}")) == (field["status"] == "contested"), f"{f} contested marker")
        got = ids(page, rf"citation-{f}-\d+")
        x.ok(got == [f"citation-{f}-{n}" for n in range(1, len(field["citations"]) + 1)], f"{f} citations {got}")
        for n, cite in enumerate(field["citations"], 1):
            if f"citation-{f}-{n}" not in got:
                continue
            el = tid(page, f"citation-{f}-{n}")
            x.ok(collapse(cite["excerpt"]) in text(el), f"{f} citation {n} text lacks the excerpt")
            x.ok(cite["url"] in links(el), f"{f} citation {n} link {links(el)}")
            x.ok(el.get_attribute("data-provider") == cite["provider"], f"{f} citation {n} provider")
        if got:
            x.ok(tid(page, f"field-citations-{f}").locator(f"[data-testid='citation-{f}-1']").count() == 1,
                 f"{f} citations outside field-citations")
    x.ok(any(h.endswith(f"/dossiers/{d}/evidence") for h in links(tid(page, "dossier-evidence-link"))), "evidence link")


@probe
def dossier_evidence_contested_and_list_screens(x):
    t = x.fresh()
    bodies = {d: x.built(t, d) for d in (CONTESTED, UNKNOWN, PLAIN, "pemberton-analytics.test")}
    page = x.page()
    for d, body in bodies.items():
        page.goto(f"/dossiers/{d}")
        check_dossier_screen(x, page, body)
        page.goto(f"/dossiers/{d}/evidence")
        for f, field in ((f, body["fields"][f]) for f in FIELDS):  # stage 3: executives has no testids
            expect(tid(page, f"evidence-{f}")).to_be_attached()
            cands = field.get("candidates", [])
            wait_for(lambda: len(ids(page, rf"candidate-{f}-\d+")) == len(cands), 6)
            got = ids(page, rf"candidate-{f}-\d+")
            x.ok(got == [f"candidate-{f}-{n}" for n in range(1, len(cands) + 1)], f"{d} {f} candidates {got}")
            x.ok(len(ids(page, f"evidence-empty-{f}")) == (not cands), f"{d} {f} evidence-empty")
            for n, c in enumerate(cands, 1):
                if f"candidate-{f}-{n}" not in got:
                    continue
                el = tid(page, f"candidate-{f}-{n}")
                attrs = {a: el.get_attribute(a) for a in ("data-value", "data-provider", "data-kind", "data-url",
                                                          "data-published-at", "data-selected")}
                want = {"data-value": str(c["value"]), "data-provider": c["provider"], "data-kind": c["kind"] or "",
                        "data-url": c["url"], "data-published-at": c["published_at"] or "",
                        "data-selected": "true" if c["selected"] else "false"}
                x.ok(attrs == want, f"{d} {f} candidate {n}: {attrs} != {want}")
                x.ok(collapse(c["excerpt"]) in text(el), f"{d} {f} candidate {n} lacks excerpt")
                x.ok(tid(page, f"evidence-{f}").locator(f"[data-testid='candidate-{f}-{n}']").count() == 1,
                     f"{d} {f} candidate outside its container")
    page.goto("/contested")
    expected = [(d, f) for d in sorted(bodies) for f in FIELDS if bodies[d]["fields"][f]["status"] == "contested"]
    x.ok(bool(expected), "no contested field in the sample dossiers (candidates missing?)")
    expect(tid(page, "contested-list" if expected else "empty-contested")).to_be_attached()
    wait_for(lambda: len(ids(page, "contested-item-.*")) == len(expected), 6)
    got = ids(page, "contested-item-.*")
    x.ok(got == [f"contested-item-{d}-{f}" for d, f in expected], f"contested items/order {got}")
    for d, f in expected:
        name = f"contested-item-{d}-{f}"
        if name not in got:
            continue
        el, field = tid(page, name), bodies[d]["fields"][f]
        x.ok(el.get_attribute("data-value") == str(field["value"]), f"{name} data-value")
        shown = text(el)
        x.ok(d in shown and (f in shown or f.replace("_", " ") in shown.lower() or f.split("_")[0] in shown.lower()),
             f"{name}: text lacks domain/field: {shown[:150]}")
        for v in {c["value"] for c in field["candidates"]}:
            plain = re.sub(r"[,\s]", "", shown)
            forms = [str(v)] if isinstance(v, str) else [str(v), f"{v / 1e6:g}M", f"{v / 1e6:g} million", f"{v / 1e9:g}B"]
            x.ok(any(re.sub(r"[,\s]", "", s) in plain for s in forms), f"{name}: value {v!r} not shown in {shown[:200]}")
        x.ok(any(h.endswith(f"/dossiers/{d}/evidence") for h in links(el)), f"{name} link {links(el)}")
    page.goto("/")
    wait_for(lambda: len(ids(page, "dossier-item-.*")) == len(bodies), 6)
    x.ok(ids(page, "dossier-item-.*") == [f"dossier-item-{d}" for d in sorted(bodies)], f"list order {ids(page, 'dossier-item-.*')}")
    for d, body in bodies.items():
        el = tid(page, f"dossier-item-{d}")
        x.ok(el.get_attribute("data-state") == body["state"], f"{d} data-state")
        legal = body["fields"]["legal_name"]["value"]
        x.ok(d in text(el) and (not legal or legal in text(el)), f"{d} item text {text(el)}")
        x.ok(any(h.endswith(f"/dossiers/{d}") for h in links(el)), f"{d} item link")
    tid(page, "dossier-search").fill("MOSAIC")
    x.ok(bool(wait_for(lambda: ids(page, "dossier-item-.*") == [f"dossier-item-{CONTESTED}"])), "search by domain case-insensitive")
    legal = bodies[PLAIN]["fields"]["legal_name"]["value"]
    tid(page, "dossier-search").fill(legal.lower())
    x.ok(bool(wait_for(lambda: ids(page, "dossier-item-.*") == [f"dossier-item-{PLAIN}"])), "search by legal name")
    tid(page, "dossier-search").fill("zzzz")
    expect(tid(page, "empty-dossiers")).to_be_visible()
    x.ok(ids(page, "dossier-item-.*") == [], "items shown with no match")
    x.ok(not page.errors, f"page errors {page.errors[:3]}")


@probe
def auth_screens(x):
    x.fresh()
    page = x.page(signed=False)
    page.goto("/login")
    x.ok(ids(page, "auth-error") == [], "auth-error present before any error")
    tid(page, "login-email").fill("ada@example.com")
    tid(page, "login-password").fill("wrong password")
    tid(page, "login-submit").click()
    expect(tid(page, "auth-error")).to_be_visible()
    page.goto("/signup")
    x.ok(ids(page, "auth-error") == [], "auth-error carried to signup")
    for email, password, name in (("ada@example.com", "12345678", "N"), ("bad", "12345678", "N"), ("z@x.com", "short", "N")):
        page.goto("/signup")
        tid(page, "signup-email").fill(email)
        tid(page, "signup-password").fill(password)
        tid(page, "signup-display-name").fill(name)
        tid(page, "signup-submit").click()
        page.wait_for_timeout(500)
        x.ok(len(ids(page, "auth-error")) == 1 or page.url.endswith("/signup"), f"signup refused {email} left the page without error")
    page.goto("/signup")
    tid(page, "signup-email").fill("new@example.com")
    tid(page, "signup-password").fill("12345678")
    tid(page, "signup-display-name").fill("Zoë <b>Quill</b>")
    tid(page, "signup-submit").click()
    expect(tid(page, "current-user")).to_contain_text("Zoë <b>Quill</b>")
    for path in ("/", "/contested", f"/dossiers/{PLAIN}", f"/dossiers/{PLAIN}/evidence", "/login", "/signup"):
        page.goto(path)
        expect(tid(page, "current-user")).to_contain_text("Quill")
    tid(page, "logout-button").click()
    expect(tid(page, "current-user")).to_have_count(0)
    page.goto("/")
    page.wait_for_timeout(500)
    x.ok(ids(page, "current-user") == [], "still signed in after logout and reload")
    x.ok(not page.errors, f"page errors {page.errors[:3]}")


# ---- research and refresh ------------------------------------------------------------------

@probe
def research_flows(x):
    t = x.fresh()
    page = x.page()
    page.goto("/")
    for bad in ("localhost", "https://acme.test/x", ""):
        tid(page, "research-domain").fill(bad)
        tid(page, "research-submit").click()
        expect(tid(page, "research-error")).to_be_visible()
        x.ok(ids(page, "research-uncertain") == [], f"refused {bad!r} shown as uncertain")
    tid(page, "research-domain").fill("  WWW.Windrush-Bakery.TEST. ")
    tid(page, "research-submit").click()
    page.wait_for_url(f"**/dossiers/{PLAIN}")
    expect(tid(page, "dossier-state")).to_have_text("ready", timeout=20000)
    x.ok(x.searches(PLAIN) == 1, "one build")
    page.goto("/")
    page.wait_for_timeout(500)
    x.built(x.svc.login("bob@example.com"), CONTESTED)       # another client, after this list was read
    n = len(x.mock.log())
    tid(page, "research-domain").fill(CONTESTED)
    tid(page, "research-submit").click()
    page.wait_for_url(f"**/dossiers/{CONTESTED}")
    expect(tid(page, "dossier-state")).to_have_text("ready")
    x.ok(len(x.mock.log()) == n, "existing domain started a build")


def lost_then_retry(x, page, pattern, submit, uncertain, error, commit=True):
    """First POST is lost (after the server committed it, or before it was sent); retry."""
    sent, mode = [], {"lose": True}

    def handle(route):
        r = route.request
        if r.method != "POST":
            return route.continue_()
        sent.append((r.headers.get("idempotency-key"), r.post_data, r.url))
        if mode["lose"]:
            if commit:
                route.fetch()
            return route.abort()
        return route.continue_()

    page.route(pattern, handle)
    submit()
    expect(tid(page, uncertain)).to_be_visible()
    x.ok(text(tid(page, uncertain)) != "", f"{uncertain} is empty")
    x.ok(ids(page, error) == [], f"lost response shown as {error}")
    mode["lose"] = False
    submit()
    wait_for(lambda: not ids(page, uncertain) and not ids(page, error))
    x.ok(ids(page, uncertain) == [] and ids(page, error) == [], f"{uncertain}/{error} remain after a successful retry")
    x.ok(len(sent) >= 2 and sent[0][0] and sent[0] == sent[1], f"retry must reuse key, body and path: {sent[:3]}")
    page.unroute_all()
    return sent


@probe
def research_uncertain_retry_same_key(x):
    for commit in (True, False):
        x.fresh()
        page = x.page()
        page.goto("/")
        tid(page, "research-domain").fill(PLAIN)
        lost_then_retry(x, page, "**/dossiers", lambda: tid(page, "research-submit").click(),
                        "research-uncertain", "research-error", commit)
        page.wait_for_url(f"**/dossiers/{PLAIN}")
        expect(tid(page, "dossier-state")).to_have_text("ready", timeout=20000)
        time.sleep(0.5)
        x.ok(x.searches(PLAIN) == 1, f"commit={commit}: {x.searches(PLAIN)} builds")


@probe
def refresh_uncertain_retry_same_key(x):
    for commit in (True, False):
        t = x.fresh()
        x.built(t, PLAIN)
        page = x.page()
        page.goto(f"/dossiers/{PLAIN}")
        expect(tid(page, "dossier-state")).to_have_text("ready")
        x.mock.reset()
        sent = lost_then_retry(x, page, "**/refresh", lambda: tid(page, "dossier-refresh").click(),
                               "refresh-uncertain", "refresh-error", commit)
        expect(tid(page, "dossier-state")).to_have_text("ready", timeout=20000)
        time.sleep(0.7)
        x.ok(x.searches(PLAIN) == 1, f"commit={commit}: {x.searches(PLAIN)} refresh builds")
        first_key = sent[0][0]
        tid(page, "dossier-refresh").click()                    # a new action gets a new key
        seen = []
        page.on("request", lambda r: seen.append(r.headers.get("idempotency-key")) if r.method == "POST" else None)
        tid(page, "dossier-refresh").click()
        page.wait_for_timeout(800)
        x.ok(not seen or seen[-1] != first_key, "a later refresh reused the completed key")


@probe
def polling_while_building(x):
    t = x.fresh()
    for p in ("nimble", "tavily"):
        x.mock.fault(p, ["search"], "delay", 5)
    x.svc.create(t, PLAIN)
    page = x.page()
    reads = []
    page.on("request", lambda r: reads.append(time.monotonic()) if r.method == "GET" and r.url.endswith(f"/dossiers/{PLAIN}")
            and r.resource_type in ("fetch", "xhr") else None)
    page.goto(f"/dossiers/{PLAIN}")
    expect(tid(page, "dossier-state")).to_have_text("building")
    expect(tid(page, "dossier-state")).to_have_text("ready", timeout=30000)
    gaps = [round(b - a, 2) for a, b in zip(reads, reads[1:])]
    x.ok(len(reads) >= 3 and max(gaps, default=99) <= 2.1, f"reads while building: {len(reads)} gaps {gaps}")
    body = x.svc.dossier(t, PLAIN)
    check_dossier_screen(x, page, body)
    n = len(reads)
    page.wait_for_timeout(4500)
    x.ok(len(reads) - n <= 1, f"still polling after ready: {len(reads) - n} more reads")


@probe
def other_client_refresh_and_failed(x):
    t = x.fresh()
    x.built(t, PLAIN)
    page = x.page()
    page.goto(f"/dossiers/{PLAIN}")
    expect(tid(page, "dossier-state")).to_have_text("ready")
    for p in ("nimble", "tavily"):
        x.mock.fault(p, ["search"], "delay", 4)
    x.svc.refresh(x.svc.login("bob@example.com"), PLAIN)
    x.mock.reset() if False else None
    tid(page, "dossier-refresh").click()
    expect(tid(page, "dossier-state")).to_have_text("building")
    x.ok(ids(page, "refresh-error") == [] and ids(page, "refresh-uncertain") == [], "202 during a running build shown as a problem")
    expect(tid(page, "dossier-state")).to_have_text("ready", timeout=30000)
    for p in ("nimble", "tavily"):
        x.mock.fault(p, ["search", "extract", "research"], "error")
    tid(page, "dossier-refresh").click()
    expect(tid(page, "dossier-state")).to_have_text("failed", timeout=30000)
    check_dossier_screen(x, page, x.svc.dossier(t, PLAIN))


@probe
def latest_read_wins(x):
    """A reload answered late, after a newer one, must not overwrite it; also for polls."""
    for trigger in ("reload", "poll"):
        t = x.fresh()
        x.built(t, PLAIN)
        page = x.page()
        if trigger == "poll":
            for p in ("nimble", "tavily"):
                x.mock.fault(p, ["search"], "delay", 6)
            x.svc.refresh(t, PLAIN)
        page.goto(f"/dossiers/{PLAIN}")
        expect(tid(page, "dossier-state")).to_have_text("ready" if trigger == "reload" else "building")
        held, mode = [], {"hold": True}

        def handle(route):
            r = route.request
            if r.method == "GET" and r.resource_type in ("fetch", "xhr") and mode["hold"] and not held:
                held.append((route, route.fetch()))      # the OLD answer, delivered later
                return None
            return route.continue_()

        page.route(f"**/dossiers/{PLAIN}", handle)
        if trigger == "reload":
            tid(page, "dossier-reload").click()
        wait_for(lambda: page.wait_for_timeout(100) or held)
        if not held:
            x.ok(False, f"{trigger}: no read was made")
            continue
        mode["hold"] = False
        old_units = json.loads(held[0][1].body())["spent_units"]
        if trigger == "reload":
            for p in ("nimble", "tavily"):
                x.mock.fault(p, ["search"], "delay", 0.1)
            x.svc.refresh(t, PLAIN)
        new = x.svc.settle(t, PLAIN, 40)
        tid(page, "dossier-reload").click()
        expect(tid(page, "dossier-spent")).to_have_attribute("data-units", str(new["spent_units"]), timeout=15000)
        held[0][0].fulfill(response=held[0][1])
        page.wait_for_timeout(1500)
        shown = tid(page, "dossier-spent").get_attribute("data-units")
        x.ok(shown == str(new["spent_units"]) and tid(page, "dossier-state").text_content() == new["state"],
             f"{trigger}: late old read overwrote the newer one (units {shown}, old {old_units}, new {new['spent_units']})")
        page.unroute_all(behavior="ignoreErrors")


@probe
def insecure_origin_works(x):
    """Over plain HTTP on a non-loopback name the UI cannot use secure-context-only APIs."""
    x.fresh()
    browser = x.pw.chromium.launch(channel="chromium", args=["--host-resolver-rules=MAP dossier.internal 127.0.0.1"])
    try:
        page = browser.new_context(base_url=x.a.service.replace("127.0.0.1", "dossier.internal")).new_page()
        errors = []
        page.on("pageerror", lambda e: errors.append(str(e)))
        x.sign_in(page)
        x.ok(page.evaluate("window.isSecureContext") is False, "origin unexpectedly secure")
        page.goto("/")
        tid(page, "research-domain").fill(PLAIN)
        tid(page, "research-submit").click()
        page.wait_for_url(f"**/dossiers/{PLAIN}")
        expect(tid(page, "dossier-state")).to_have_text("ready", timeout=20000)
        tid(page, "dossier-refresh").click()
        page.wait_for_timeout(1500)
        x.ok(not errors and not ids(page, "refresh-error"), f"errors on an insecure origin: {errors[:3]}")
    finally:
        browser.close()


# ---- upgrade from stage 1 ------------------------------------------------------------------

@probe
def upgrade_from_stage1_with_a_signed_in_browser(x):
    if not x.src:
        x.ok(False, "no --source stage-1 service given")
        return
    x.mock.reset()
    x.src.reset(fixture())
    x.svc.reset({"now": "2027-01-01T00:00:00+00:00", "users": []})
    token = x.src.login()
    domains = [CONTESTED, UNKNOWN, PLAIN, "ostrava-mobility.test"]
    old = {}
    for d in domains:
        x.mock.reset()
        old[d] = x.built(token, d, x.src)
    x.mock.reset()
    # The browser runs the stage-2 UI; until the upgrade its API calls reach the stage-1 service.
    upstream = {"base": x.a.source}
    context = x.browser.new_context(base_url=x.a.service)
    context.set_default_timeout(12000)
    x.contexts.append(context)
    sent, lose = [], {"on": False}

    def handle(route):
        r = route.request
        path = r.url[len(x.a.service):] if r.url.startswith(x.a.service) else None
        if path is None or r.resource_type not in ("fetch", "xhr"):
            return route.continue_()
        if r.method == "POST" and path.startswith("/dossiers"):
            sent.append((r.headers.get("idempotency-key"), r.post_data, path))
        if upstream["base"] == x.a.service:
            return route.continue_()
        answer = route.fetch(url=upstream["base"] + path)
        if lose["on"] and r.method == "POST" and path.startswith("/dossiers"):
            return route.abort()
        return route.fulfill(response=answer)

    context.route("**/*", handle)
    page = context.new_page()
    errors = []
    page.on("pageerror", lambda e: errors.append(str(e)))
    x.sign_in(page)
    page.goto("/")
    wait_for(lambda: len(ids(page, "dossier-item-.*")) == len(domains))
    x.ok(len(ids(page, "dossier-item-.*")) == len(domains), "stage-2 UI cannot list a stage-1 service's dossiers")
    for d in domains:
        fields = old[d]["fields"]
        page.goto(f"/dossiers/{d}")
        for f in FIELDS:
            shown = wait_for(lambda: tid(page, f"field-{f}").count() == 1, 6)
            x.ok(bool(shown), f"B-21 {d} dossier lacks field-{f} against stage 1")
            if shown:
                got = tid(page, f"field-{f}").get_attribute("data-status")
                x.ok(got == fields[f]["status"], f"B-21 {d} {f} data-status {got} != {fields[f]['status']}")
        page.goto(f"/dossiers/{d}/evidence")
        for f in FIELDS:
            shown = wait_for(lambda: tid(page, f"evidence-{f}").count() == 1, 6)
            x.ok(bool(shown), f"B-21 {d} evidence lacks evidence-{f} against stage 1")
            if shown:
                body_text = text(tid(page, f"evidence-{f}"))
                for c in fields[f]["citations"]:
                    x.ok(collapse(c["excerpt"]) in body_text, f"B-21 {d} {f} cited excerpt not shown")
    page.goto("/contested")
    x.ok(bool(wait_for(lambda: tid(page, "empty-contested").count() == 1, 6)),
         "B-21 /contested against stage 1 does not show empty-contested")
    x.ok(not errors, f"B-21 page errors against the stage-1 API: {errors[:3]}")
    page.goto("/")
    wait_for(lambda: len(ids(page, "dossier-item-.*")) == len(domains))
    lose["on"] = True
    tid(page, "research-domain").fill("quillmate.test")
    tid(page, "research-submit").click()
    expect(tid(page, "research-uncertain")).to_be_visible()
    original = x.src.settle(token, "quillmate.test")
    x.mock.reset()
    export = x.src.get("/_test/export")
    assert export.status_code == 200
    r = x.svc.post("/_test/import", json=export.json())
    x.ok(r.status_code == 204, f"stage-2 import of a stage-1 export: {r.status_code} {r.text[:300]}")
    x.ok(x.mock.log() == [], "import made provider calls")
    upstream["base"], lose["on"] = x.a.service, False
    tid(page, "research-submit").click()
    page.wait_for_url("**/dossiers/quillmate.test")
    expect(tid(page, "dossier-state")).to_have_text("ready")
    expect(tid(page, "current-user")).to_be_visible()
    x.ok(len(sent) >= 2 and sent[-1] == sent[-2], f"retry after upgrade changed key/body: {sent[-2:]}")
    x.ok(x.mock.log() == [], "the retried request built again")
    x.ok(tid(page, "dossier-spent").get_attribute("data-units") == str(original["spent_units"]), "imported spend")
    for d in domains:
        new = x.svc.dossier(token, d)
        x.ok(new["dossier_id"] == old[d]["dossier_id"] and new["spent_units"] == old[d]["spent_units"]
             and new["researched_at"] == old[d]["researched_at"] and new["state"] == old[d]["state"], f"{d} identity changed")
        for f in FIELDS:
            field = new["fields"][f]
            cands = field.get("candidates")
            x.ok(isinstance(cands, list), f"{d} {f}: imported field has no candidates list")
            cands = cands or []
            before = old[d]["fields"][f]
            want = sorted((str(before["value"]), c["url"], c["excerpt"], c["provider"]) for c in before["citations"])
            got = sorted((str(c["value"]), c["url"], c["excerpt"], c["provider"]) for c in cands)
            x.ok(got == want, f"{d} {f}: B-01 imported candidates {got} != exported citations {want}"[:600])
            for c in cands:
                x.ok(c["kind"] is None and c["published_at"] is None, f"{d} {f}: B-01 kind/published_at not null: {c}"[:300])
                x.ok(c["retrieved_at"].replace("Z", "+00:00") == new["researched_at"].replace("Z", "+00:00"),
                     f"{d} {f}: retrieved_at {c['retrieved_at']} != researched_at")
            if cands:
                x.ok(cands == sorted(cands, key=rank_key), f"{d} {f}: imported candidates not in rank order")
                x.ok([c["selected"] for c in cands] == [True] + [False] * (len(cands) - 1), f"{d} {f}: selected flags")
                status = "contested" if len({c["value"] for c in cands}) > 1 else "known"
                x.ok(field["status"] == status and field["value"] == cands[0]["value"], f"{d} {f}: value/status do not follow")
                x.ok([(c["url"], c["excerpt"]) for c in field["citations"]]
                     == [(c["url"], c["excerpt"]) for c in cands if c["value"] == field["value"]], f"{d} {f}: citations")
            else:
                x.ok(field["status"] == "unknown" and field["value"] is None, f"{d} {f}: no candidates yet not unknown")
        page.goto(f"/dossiers/{d}")
        check_dossier_screen(x, page, new)
    page.goto("/")
    wait_for(lambda: len(ids(page, "dossier-item-.*")) == len(domains) + 1)
    x.ok(len(ids(page, "dossier-item-.*")) == len(domains) + 1, "imported dossiers missing from the list")
    x.ok(not errors, f"page errors across the upgrade: {errors[:3]}")
    x.mock.reset()
    x.svc.refresh(token, PLAIN)
    after = x.svc.settle(token, PLAIN)
    truth = x.corpus.expected(PLAIN)
    x.ok(all((after["fields"][f]["value"], after["fields"][f]["status"]) == truth[f] for f in FIELDS),
         "first stage-2 build after import does not replace the imported candidates correctly")


def main():
    p = args_parser(__doc__)
    p.add_argument("--source", help="a running stage-1 service, for the upgrade probe")
    p.add_argument("-k", default="")
    a = p.parse_args()
    failed = passed = 0
    with sync_playwright() as driver:
        browser = driver.chromium.launch(channel="chromium")
        for fn in PROBES:
            if a.k not in fn.__name__:
                continue
            x = X(a, browser)
            x.pw = driver
            try:
                fn(x)
            except Exception as exc:  # noqa: BLE001
                x.bad.append(f"crashed: {type(exc).__name__}: {str(exc)[:600]}\n{traceback.format_exc(limit=-2)[:900]}")
            x.bad += [f"5xx {line}" for line in x.svc.server_errors]
            for context in x.contexts:
                context.close()
            failed += bool(x.bad)
            passed += not x.bad
            print(("FAIL " if x.bad else "PASS ") + fn.__name__, flush=True)
            for line in list(dict.fromkeys(x.bad))[:20]:
                print(f"     {line}"[:700])
            if len(set(x.bad)) > 20:
                print(f"     ... {len(set(x.bad)) - 20} more")
        browser.close()
    Mock(a.mock, a.token).reset()
    print(f"ui probes: {passed} passed, {failed} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
