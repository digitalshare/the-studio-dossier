"""Screen checklist lines probe_ui.py does not reach: R1.11/R4.2 (past 200 dossiers), G12
(hostile web text, at 375 and 1440 px), G1 with long text, G10/R4.5 (failed reads), R5.4.

    python probe_ui_edges.py [--service URL] [--mock URL]
"""
import copy
import json
import sys

from playwright.sync_api import sync_playwright

from common import PASSWORD, Mock, Service, args_parser, fixture

SEED = "mosaic-freight.test"
EVIL = '<img src=x onerror="window.__pwn=1"><script>window.__pwn=2</script>'
LONG = ("word " * 40) + "x" * 300


def wait(page, fn, seconds=20):
    for _ in range(int(seconds * 10)):
        v = fn()
        if v:
            return v
        page.wait_for_timeout(100)
    return fn()


def main():
    a = args_parser(__doc__).parse_args()
    svc, mock = Service(a.service, timeout=60), Mock(a.mock, a.token)
    failed = []

    def check(name, bad):
        print(("FAIL " if bad else "PASS ") + name + ("" if not bad else f": {bad[:6]}"), flush=True)
        if bad:
            failed.append(name)

    mock.reset()
    svc.reset(fixture())
    token = svc.login()
    assert svc.create(token, SEED).status_code == 202
    seed = svc.settle(token, SEED)
    export = svc.get("/_test/export").json()
    row = export["state"]["dossiers"][0]
    for i in range(230):
        clone = copy.deepcopy(row)
        clone["id"], clone["domain"] = f"d_clone_{i:03d}", f"clone-{i:03d}.test"
        export["state"]["dossiers"].append(clone)
    r = svc.post("/_test/import", json=export)
    assert r.status_code == 204, r.text[:300]
    domains = sorted(d["domain"] for d in export["state"]["dossiers"])

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chromium")
        for width, height in ((375, 812), (1440, 900)):
            context = browser.new_context(base_url=a.service, viewport={"width": width, "height": height})
            context.set_default_timeout(15000)
            page = context.new_page()
            errors, dialogs = [], []
            page.on("pageerror", lambda e: errors.append(str(e)))
            page.on("dialog", lambda d: (dialogs.append(d.message), d.dismiss()))
            tid = page.get_by_test_id
            ids = lambda prefix: page.eval_on_selector_all(
                f"[data-testid^='{prefix}']", "els => els.map(e => e.dataset.testid)")
            overflow = lambda: page.evaluate("document.documentElement.scrollWidth - window.innerWidth")

            def sign_in():
                tid("login-email").fill("ada@example.com")
                tid("login-password").fill(PASSWORD)
                tid("login-submit").click()
                tid("current-user").wait_for()

            page.goto("/login")
            sign_in()
            page.goto("/")
            wait(page, lambda: len(ids("dossier-item-")) == len(domains))
            got = [x[len("dossier-item-"):] for x in ids("dossier-item-")]
            check(f"{width} list reaches all {len(domains)} dossiers in order",
                  [] if got == domains else [f"{len(got)} shown"])
            page.goto("/contested")
            want = [f"contested-item-{d}-funding_total" for d in domains]
            wait(page, lambda: len(ids("contested-item-")) == len(want), 40)
            got = ids("contested-item-")
            check(f"{width} contested reaches every dossier in order", [] if got == want else [f"{len(got)} of {len(want)}"])

            # hostile and very long web text, injected into the API answer the screens read
            def poison(route):
                if route.request.resource_type not in ("fetch", "xhr"):
                    return route.continue_()
                body = route.fetch().json()
                for name, field in body["fields"].items():
                    for key in ("candidates", "citations"):
                        for n, c in enumerate(field.get(key, [])):
                            c["excerpt"] = f"{EVIL} {LONG}"
                            c["url"] = ("javascript:window.__pwn=3" if n == 0
                                        else "https://evil.test/" + "p" * 200)
                body["fields"]["legal_name"]["value"] = EVIL + "y" * 120
                for c in body["fields"]["legal_name"]["candidates"]:
                    c["value"] = EVIL + "y" * 120
                body["fields"]["funding_total"]["candidates"][-1]["value"] = 12000000
                return route.fulfill(status=200, content_type="application/json", body=json.dumps(body))

            pattern = "**/dossiers/" + SEED
            for path, marker in ((f"/dossiers/{SEED}", "field-legal_name"),
                                 (f"/dossiers/{SEED}/evidence", "candidate-legal_name-1")):
                page.route(pattern, poison)
                page.goto(path)
                tid(marker).wait_for()
                bad = []
                if overflow() > 0:
                    bad.append(f"horizontal scroll {overflow()}px")
                if page.evaluate("window.__pwn") is not None:
                    bad.append("script ran")
                if page.locator("#app img, #app script").count():
                    bad.append("markup was built from web text")
                if page.locator("#app a[href^='javascript']").count():
                    bad.append("javascript: link")
                if EVIL not in page.locator("#app").inner_text():
                    bad.append("hostile text not shown literally")
                check(f"{width} hostile and long text on {path}", bad + dialogs)
                page.unroute(pattern)

            # failed reads: a clear error with a retry; never an empty state or a blank page
            for path, glob, marker in (("/", "**/dossiers?*", "dossier-list"),
                                       ("/contested", "**/dossiers?*", "contested-list"),
                                       ("/contested", "**/dossiers/clone-007.test", "contested-list"),
                                       (f"/dossiers/{SEED}", "**/dossiers/" + SEED, "field-ceo"),
                                       (f"/dossiers/{SEED}/evidence", "**/dossiers/" + SEED, "evidence-ceo")):
                for how in ("abort", "500"):
                    def fail(route, how=how):
                        if route.request.resource_type not in ("fetch", "xhr"):
                            return route.continue_()
                        if how == "abort":
                            return route.abort()
                        return route.fulfill(status=500, body="Traceback: boom")
                    page.route(glob, fail)
                    page.goto(path)
                    again = page.get_by_role("button", name="Try again")
                    bad = []
                    if not wait(page, lambda: again.count() == 1, 40):
                        bad.append("no error with a retry")
                    for absent in ("empty-dossiers", "empty-contested", "dossier-not-found", marker):
                        if tid(absent).count():
                            bad.append(f"shows {absent}")
                    if "Traceback" in page.locator("body").inner_text():
                        bad.append("stack text shown")
                    page.unroute(glob)
                    if not bad:
                        again.click()
                        if not wait(page, lambda: tid(marker).count() >= 1, 40):
                            bad.append("retry did not load")
                    check(f"{width} {path} read {how} ({glob[3:]})", bad)

            # a 401 during use signs out and sign-in returns to the same screen
            page.goto(f"/dossiers/{SEED}")
            tid("field-ceo").wait_for()
            page.evaluate("localStorage.setItem('dossier.token', 'revoked')")
            tid("dossier-reload").click()
            bad = []
            if not wait(page, lambda: "/login" in page.url, 10):
                bad.append(f"stayed on {page.url}")
            else:
                tid("login-submit").wait_for()
                if tid("current-user").count():
                    bad.append("still shows current-user")
                sign_in()
                if not wait(page, lambda: page.url.endswith(f"/dossiers/{SEED}"), 10):
                    bad.append(f"did not come back: {page.url}")
            check(f"{width} 401 during use", bad)
            check(f"{width} no page errors", errors)
            context.close()
        browser.close()
    for line in svc.server_errors:
        check("no 5xx", [line])
    print(f"ui edge probes: {len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
