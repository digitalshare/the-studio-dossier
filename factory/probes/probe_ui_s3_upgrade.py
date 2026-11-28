"""S3-112: a browser signed in on stage 2 stays signed in across the upgrade, and the screens
work. The browser runs the stage-3 screens; until the upgrade its API calls go to the frozen
stage-2 service. A research answer is lost, the stage-2 export is imported into stage 3, and
the retry (same key, same body) recovers.

    python probe_ui_s3_upgrade.py --source STAGE2_URL --service STAGE3_URL [--mock URL]
"""
import sys

from playwright.sync_api import expect, sync_playwright

from appendixa import FIELDS, collapse
from common import PASSWORD, Mock, Service, args_parser, fixture

DOMAINS = ["mosaic-freight.test", "ashgrove-solar.test", "ferncliff-foods.test"]
NEW = "quillmate.test"


def main():
    p = args_parser(__doc__)
    p.add_argument("--source", required=True)
    a = p.parse_args()
    old, new, mock = Service(a.source, timeout=20), Service(a.service, timeout=20), Mock(a.mock, a.token)
    failed = 0

    def check(name, bad):
        nonlocal failed
        failed += bool(bad)
        print(("FAIL " if bad else "PASS ") + name + (f": {bad[:8]}" if bad else ""), flush=True)

    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        for width, height in ((375, 812), (1440, 900)):
            mock.reset(0)
            old.reset(fixture())
            new.reset({"now": "2027-01-01T00:00:00+00:00", "users": []})
            token = old.login()
            before = {}
            for d in DOMAINS:
                old.create(token, d)
                before[d] = old.settle(token, d, 120)
            upstream, sent, lose = {"base": a.source}, [], {"on": False}
            context = browser.new_context(base_url=a.service, viewport={"width": width, "height": height})
            context.set_default_timeout(15000)

            def handle(route):
                r = route.request
                if not r.url.startswith(a.service) or r.resource_type not in ("fetch", "xhr"):
                    return route.continue_()
                path = r.url[len(a.service):]
                if r.method == "POST" and path.startswith("/dossiers"):
                    sent.append((r.headers.get("idempotency-key"), r.post_data, path))
                if upstream["base"] == a.service:
                    return route.continue_()
                answer = route.fetch(url=upstream["base"] + path)
                if lose["on"] and r.method == "POST" and path.startswith("/dossiers"):
                    return route.abort()
                return route.fulfill(response=answer)

            context.route("**/*", handle)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            tid = page.get_by_test_id
            page.goto("/login")
            tid("login-email").fill("ada@example.com")
            tid("login-password").fill(PASSWORD)
            tid("login-submit").click()
            tid("current-user").wait_for()

            def screens(label, expected):
                bad = []
                for d, body in expected.items():
                    page.goto(f"/dossiers/{d}")
                    try:
                        tid("field-funding_total").wait_for(timeout=8000)
                        for f in FIELDS:
                            got = tid(f"field-{f}").get_attribute("data-status")
                            if got != body["fields"][f]["status"]:
                                bad.append(f"{d} {f}: data-status {got} != {body['fields'][f]['status']}")
                        page.goto(f"/dossiers/{d}/evidence")
                        tid("evidence-funding_total").wait_for(timeout=8000)
                        for f in FIELDS:
                            n = page.locator(f"[data-testid^='candidate-{f}-']").count()
                            if n != len(body["fields"][f]["candidates"]):
                                bad.append(f"{d} {f}: {n} candidates shown, {len(body['fields'][f]['candidates'])} held")
                            shown = collapse(tid(f"evidence-{f}").inner_text())
                            bad += [f"{d} {f}: excerpt not shown" for c in body["fields"][f]["candidates"]
                                    if collapse(c["excerpt"]) not in shown]
                    except Exception as exc:  # noqa: BLE001
                        bad.append(f"{d}: {type(exc).__name__} {str(exc)[:200]}")
                    if page.evaluate("document.documentElement.scrollWidth - window.innerWidth") > 0:
                        bad.append(f"{d}: horizontal scroll")
                check(f"{width} {label}", bad)

            screens("stage-3 screens on the stage-2 API", before)
            page.goto("/")
            tid("research-domain").wait_for()
            lose["on"] = True
            tid("research-domain").fill(NEW)
            tid("research-submit").click()
            expect(tid("research-uncertain")).to_be_visible()
            original = old.settle(token, NEW, 120)
            export = old.get("/_test/export").json()
            mock.reset(0)
            r = new.post("/_test/import", json=export)
            check(f"{width} stage-2 export imports with no provider call",
                  ([] if r.status_code == 204 else [r.status_code]) + (["calls"] if mock.log() else []))
            upstream["base"], lose["on"] = a.service, False
            tid("research-submit").click()
            bad = []
            try:
                page.wait_for_url(f"**/dossiers/{NEW}")
                expect(tid("dossier-state")).to_have_text("ready")
                expect(tid("current-user")).to_be_visible()
            except Exception as exc:  # noqa: BLE001
                bad.append(f"{type(exc).__name__} {str(exc)[:200]}")
            if len(sent) < 2 or sent[-1] != sent[-2]:
                bad.append(f"retry changed key or body: {sent[-2:]}")
            if mock.log():
                bad.append("the retry built again")
            if not bad and tid("dossier-spent").get_attribute("data-units") != str(original["spent_units"]):
                bad.append("spend differs")
            check(f"{width} still signed in; the lost research recovers after the upgrade", bad)
            after = {d: new.dossier(token, d) for d in DOMAINS + [NEW]}
            screens("stage-3 screens on the imported state", after)
            check(f"{width} imported executives are unknown",
                  [d for d, b in after.items() if b["fields"]["executives"]["status"] != "unknown"])
            mock.reset(1)
            page.goto(f"/dossiers/{DOMAINS[0]}")
            tid("dossier-refresh").click()
            bad = []
            try:
                for _ in range(100):      # the POST has been answered once the build exists
                    if new.dossier(token, DOMAINS[0])["spent_units"] > after[DOMAINS[0]]["spent_units"]:
                        break
                    page.wait_for_timeout(100)
                body = new.settle(token, DOMAINS[0], 60)
                names = [m["name"] for m in body["fields"]["executives"]["value"] or []]
                started = page.evaluate("performance.now()")
                while page.evaluate("performance.now()") - started < 6000:   # polls are 1.5 s apart
                    shown = page.locator("#app").inner_text()
                    if tid("dossier-state").inner_text() == "ready" and all(n in shown for n in names):
                        break
                    page.wait_for_timeout(200)
                print(f"     screen caught up {page.evaluate('performance.now()') - started:.0f} ms after the build ended; state {tid('dossier-state').inner_text()}")
                bad += [f"executive {n} not shown after refresh" for n in names if n not in shown]
                if not names:
                    bad.append("no executives after the first stage-3 build")
            except Exception as exc:  # noqa: BLE001
                bad.append(f"{type(exc).__name__} {str(exc)[:200]}")
            check(f"{width} first stage-3 refresh from the browser shows executives", bad)
            check(f"{width} no page errors", errors)
            context.close()
        browser.close()
    mock.reset()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
