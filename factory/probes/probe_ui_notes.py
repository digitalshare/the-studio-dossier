"""Design notes N1-N4 of the stage-2 screen review, checked in the DOM at 375 and 1440 px.

    python probe_ui_notes.py [--service URL] [--mock URL]
"""
import sys

from playwright.sync_api import sync_playwright

from appendixa import FIELDS
from common import PASSWORD, Mock, Service, args_parser, fixture

KNOWN, GAP, SLOW, DOWN = ("mosaic-freight.test", "ashgrove-solar.test", "quillmate.test",
                          "down-company.test")
NOT_FOUND = "Not found in the sources read"
METHODS = ["search", "extract", "research"]


def main():
    a = args_parser(__doc__).parse_args()
    svc, mock = Service(a.service, timeout=60), Mock(a.mock, a.token)
    failed = 0

    def check(name, bad):
        nonlocal failed
        failed += bool(bad)
        print(("FAIL " if bad else "PASS ") + name + (f": {bad[:6]}" if bad else ""), flush=True)

    with sync_playwright() as p:
        browser = p.chromium.launch(channel="chromium")
        for width, height in ((375, 812), (1440, 900)):
            mock.reset()
            svc.reset(fixture())
            token = svc.login()
            for d in (KNOWN, GAP, "brightwater-labs.test"):
                assert svc.create(token, d).status_code == 202
                svc.settle(token, d)
            context = browser.new_context(base_url=a.service, viewport={"width": width, "height": height})
            context.set_default_timeout(30000)
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            tid = page.get_by_test_id
            page.goto("/login")
            tid("login-email").fill("ada@example.com")
            tid("login-password").fill(PASSWORD)
            tid("login-submit").click()
            tid("current-user").wait_for()

            def empties(state, want):
                """Every empty field says `want`, keeps data-status unknown and has no value."""
                body = svc.dossier(token, page.url.rsplit("/", 1)[1])
                bad, seen = [], 0
                for f in FIELDS:
                    if body["fields"][f]["value"] is not None:
                        continue
                    seen += 1
                    card = tid(f"field-{f}")
                    text = card.inner_text()
                    if want not in text:
                        bad.append(f"{f}: {text!r}")
                    if want != NOT_FOUND and NOT_FOUND in text:
                        bad.append(f"{f} still says not found")
                    if card.get_attribute("data-status") != "unknown" or tid(f"field-value-{f}").count():
                        bad.append(f"{f}: status or value element wrong")
                if tid("dossier-state").inner_text() != state or not seen:
                    bad.append(f"state {tid('dossier-state').inner_text()} want {state}; empty fields {seen}")
                return bad

            # N1: first build running, failed first build, completed build, refresh, failed refresh
            mock.reset()
            for provider in ("nimble", "tavily"):
                mock.fault(provider, METHODS, "delay", 5)
            assert svc.create(token, SLOW).status_code == 202
            page.goto(f"/dossiers/{SLOW}")
            tid("field-ceo").wait_for()
            check(f"{width} N1 first build running", empties("building", "Researching…"))
            mock.reset()
            for provider in ("nimble", "tavily"):
                mock.fault(provider, METHODS, "error")
            assert svc.create(token, DOWN).status_code == 202
            svc.settle(token, DOWN)
            page.goto(f"/dossiers/{DOWN}")
            tid("field-ceo").wait_for()
            check(f"{width} N1/X1 failed first build", empties("failed", "No source could be reached yet"))
            mock.reset()
            page.goto(f"/dossiers/{GAP}")
            tid("field-ceo").wait_for()
            check(f"{width} N1 ready with a gap", empties("ready", NOT_FOUND))
            for provider in ("nimble", "tavily"):
                mock.fault(provider, METHODS, "delay", 3)
            tid("dossier-refresh").click()
            page.wait_for_function("document.querySelector('[data-testid=dossier-state]').textContent === 'building'")
            check(f"{width} N1 refresh running keeps the completed wording", empties("building", NOT_FOUND))
            svc.settle(token, GAP, 120)
            mock.reset()
            for provider in ("nimble", "tavily"):
                mock.fault(provider, METHODS, "error")
            assert svc.refresh(token, GAP).status_code == 202
            svc.settle(token, GAP)
            page.goto(f"/dossiers/{GAP}")
            tid("field-ceo").wait_for()
            check(f"{width} N1 failed refresh keeps the completed wording", empties("failed", NOT_FOUND))
            mock.reset()

            # N2: the header keeps its spacing above the paragraph
            page.goto(f"/dossiers/{KNOWN}/evidence")
            tid("candidate-ceo-1").wait_for()
            gap = page.evaluate("""() => { const h = document.querySelector('#app .section-head');
                const p = h.nextElementSibling;
                const low = Math.max(...[...h.children].map(c => c.getBoundingClientRect().bottom));
                return p.getBoundingClientRect().top - low; }""")
            check(f"{width} N2 evidence header gap {gap:.0f}px", [] if gap >= 8 else ["too small"])

            # N3: exactly the selected value's pill is marked, and every distinct value is there
            page.goto("/contested")
            tid("contested-list").wait_for()
            bad, n = [], 0
            for item in page.locator("[data-testid^='contested-item-']").all():
                n += 1
                marked = item.locator(".value-pill.selected")
                raw = item.get_attribute("data-value")
                if marked.count() != 1 or raw not in marked.inner_text().replace(",", "") + marked.inner_text():
                    bad.append(f"{item.get_attribute('data-testid')}: {marked.all_inner_texts()} want {raw}")
                if item.locator(".value-pill").count() < 2:
                    bad.append("fewer than two values")
            check(f"{width} N3 selected pill on {n} contested items", bad + ([] if n else ["no items"]))

            # N4: citations name kind, provider and date like the evidence screen
            body = svc.dossier(token, KNOWN)
            page.goto(f"/dossiers/{KNOWN}")
            tid("field-ceo").wait_for()
            badges = "els => els.map(e => e.textContent)"
            on_dossier = {}
            bad = []
            for f in FIELDS:
                for i, c in enumerate(body["fields"][f]["citations"], 1):
                    el = tid(f"citation-{f}-{i}")
                    on_dossier[f, c["url"]] = el.locator(".badge").evaluate_all(badges)
                    text = el.inner_text()
                    if ("published " in text) != ("no publication date" not in text):
                        bad.append(f"{f} {i}: date wording {text!r}")
            page.goto(f"/dossiers/{KNOWN}/evidence")
            tid("candidate-ceo-1").wait_for()
            for f in FIELDS:
                for i, c in enumerate(body["fields"][f]["candidates"], 1):
                    if (f, c["url"]) in on_dossier:
                        got = [b for b in tid(f"candidate-{f}-{i}").locator(".badge").evaluate_all(badges)
                               if b != "Selected"]
                        if got != on_dossier[f, c["url"]]:
                            bad.append(f"{f}: dossier {on_dossier[f, c['url']]} evidence {got}")
            check(f"{width} N4 same source facts on {len(on_dossier)} citations", bad)
            check(f"{width} no page errors", errors)
            context.close()
        browser.close()
    mock.reset()
    for line in svc.server_errors:
        check("no 5xx", [line])
    print(f"design note probes: {failed} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
