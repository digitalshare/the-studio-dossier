"""Two behaviours added in 4aae3e4: a read sent before a refresh's 202 must not put the old
state back (S2-095), and ?next= after sign-in never leaves this origin.

    python probe_ui_late.py [--service URL] [--mock URL]
"""
import sys
from urllib.parse import quote, urlsplit

from playwright.sync_api import sync_playwright

from common import PASSWORD, Mock, Service, args_parser, fixture

DOMAIN = "mosaic-freight.test"


def main():
    a = args_parser(__doc__).parse_args()
    svc, mock = Service(a.service, timeout=60), Mock(a.mock, a.token)
    mock.reset()
    svc.reset(fixture())
    token = svc.login()
    assert svc.create(token, DOMAIN).status_code == 202
    svc.settle(token, DOMAIN)
    failed = 0

    def check(name, bad):
        nonlocal failed
        failed += bool(bad)
        print(("FAIL " if bad else "PASS ") + name + (f": {bad}" if bad else ""))

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chromium")
        page = browser.new_page(base_url=a.service)
        tid = page.get_by_test_id

        def sign_in():
            tid("login-email").fill("ada@example.com")
            tid("login-password").fill(PASSWORD)
            tid("login-submit").click()
            tid("current-user").wait_for()

        page.goto("/login")
        sign_in()
        page.goto(f"/dossiers/{DOMAIN}")
        tid("field-ceo").wait_for()
        # hold one reload's answer (the old "ready" body), refresh, then deliver it late
        held, state = [], {"hold": True}

        def route(r):
            if r.request.resource_type in ("fetch", "xhr") and r.request.method == "GET":
                if state["hold"]:
                    state["hold"] = False
                    held.append((r, r.fetch()))
                    return None
                return r.abort()  # later reads fail, so only the 202 can say "building"
            return r.continue_()

        mock.reset()
        for provider in ("nimble", "tavily"):
            mock.fault(provider, ["search", "extract", "research"], "delay", 3)
        page.route("**/dossiers/**", route)
        tid("dossier-reload").click()
        for _ in range(50):
            if held:
                break
            page.wait_for_timeout(100)
        tid("dossier-refresh").click()
        page.wait_for_timeout(1000)
        before = tid("dossier-state").inner_text()
        held[0][0].fulfill(response=held[0][1])
        page.wait_for_timeout(1500)
        after = tid("dossier-state").inner_text()
        check("a read sent before the 202 does not put the old state back",
              None if (before, after) == ("building", "building") else f"before {before}, after {after}")
        page.unroute("**/dossiers/**")
        mock.reset()

        own = urlsplit(a.service).netloc
        for target in ("//evil.example/x", "https://evil.example/x", "/\\evil.example/x",
                       "/.//evil.example/x", "/%2F%2Fevil.example/x", "javascript:alert(1)",
                       f"/dossiers/{DOMAIN}/evidence"):
            outside = []
            page.on("request", lambda r: outside.append(r.url) if urlsplit(r.url).netloc not in (own, "") else None)
            page.evaluate("localStorage.clear()")
            page.goto(f"/login?next={quote(target, safe='')}")
            tid("login-email").fill("ada@example.com")
            tid("login-password").fill(PASSWORD)
            tid("login-submit").click()
            page.wait_for_url(lambda u: urlsplit(u).path != "/login")
            page.wait_for_timeout(800)
            print(f"     lands on {page.url}")
            bad = None
            if urlsplit(page.url).netloc != own or outside:
                bad = f"left the origin: {page.url} {outside[:3]}"
            elif target.startswith("/dossiers/") and not page.url.endswith(target):
                bad = f"did not return to {target}: {page.url}"
            check(f"next={target!r}", bad)
        browser.close()
    mock.reset()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
