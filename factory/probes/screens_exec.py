"""Screenshots of the executives card and evidence section in each state, at 375x812 and
1440x900, with overflow, test-id and console checks. Looking at them is the review.

    python screens_exec.py NEW_DIR --service S --mock M     # mock serves the sample corpus
"""
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import PASSWORD, Mock, Service, args_parser, fixture
from stage3 import Corpus3

METHODS = ["search", "extract", "research"]


def main():
    p = args_parser(__doc__)
    p.add_argument("out")
    a = p.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    svc, mock = Service(a.service, timeout=30), Mock(a.mock, a.token)
    corpus = Corpus3(a.corpus)
    domains = sorted(corpus.companies)
    mock.reset(0)
    svc.reset(fixture())
    token = svc.login()
    bodies = {}
    for d in domains:
        svc.create(token, d)
        bodies[d] = svc.settle(token, d, 120)
    members = {d: bodies[d]["fields"]["executives"] for d in domains}
    most = max(domains, key=lambda d: (len(members[d]["candidates"]), d))
    contested = next((d for d in domains if members[d]["status"] == "contested"), None)
    for provider in ("nimble", "tavily"):
        mock.fault(provider, METHODS, "error")
    svc.create(token, "down-company.test")
    svc.settle(token, "down-company.test", 60)
    mock.reset(0)
    svc.create(token, "ghost-pageless.test")
    svc.settle(token, "ghost-pageless.test", 60)
    print({d: (members[d]["status"], [m["title"] for m in members[d]["value"] or []]) for d in domains})
    print("most candidates:", most, "| contested executives:", contested)
    bad = []
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        for label, width, height in (("phone", 375, 812), ("desktop", 1440, 900)):
            context = browser.new_context(base_url=a.service, viewport={"width": width, "height": height})
            page = context.new_page()
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            tid = page.get_by_test_id
            page.goto("/login")
            tid("login-email").fill("ada@example.com")
            tid("login-password").fill(PASSWORD)
            tid("login-submit").click()
            tid("current-user").wait_for()

            def shot(name, path, marker):
                page.goto(path)
                tid(marker).wait_for(timeout=10000)
                page.wait_for_timeout(300)
                page.screenshot(path=out / f"{label}-{name}.png", full_page=True)
                over = page.evaluate("document.documentElement.scrollWidth - window.innerWidth")
                ids = page.eval_on_selector_all("[data-testid]", "els => els.map(e => e.dataset.testid)")
                if over > 0:
                    bad.append(f"{label} {name}: horizontal scroll {over}px")
                bad.extend(f"{label} {name}: testid {i}" for i in ids if "executives" in i or "exec" in i)
                if "[object Object]" in page.locator("#app").inner_text():
                    bad.append(f"{label} {name}: [object Object]")

            shot("01-dossier-most", f"/dossiers/{most}", "field-ceo")
            shot("02-evidence-most", f"/dossiers/{most}/evidence", "evidence-ceo")
            if contested:
                shot("03-dossier-contested", f"/dossiers/{contested}", "field-ceo")
            shot("04-dossier-failed-first", "/dossiers/down-company.test", "field-ceo")
            shot("05-evidence-failed-first", "/dossiers/down-company.test/evidence", "evidence-ceo")
            shot("06-dossier-none-found", "/dossiers/ghost-pageless.test", "field-ceo")
            shot("07-evidence-none-found", "/dossiers/ghost-pageless.test/evidence", "evidence-ceo")
            if label == "phone":
                for provider in ("nimble", "tavily"):
                    mock.fault(provider, METHODS, "delay", 8)
                svc.create(token, f"slow-{label}.test")
                shot("08-dossier-researching", f"/dossiers/slow-{label}.test", "field-ceo")
                svc.settle(token, f"slow-{label}.test", 90)
                mock.reset(0)
            else:
                for provider in ("nimble", "tavily"):
                    mock.fault(provider, METHODS, "delay", 8)
                svc.create(token, f"slow-{label}.test")
                shot("08-dossier-researching", f"/dossiers/slow-{label}.test", "field-ceo")
                svc.settle(token, f"slow-{label}.test", 90)
                mock.reset(0)
            bad.extend(f"{label}: page error {e}" for e in errors)
            context.close()
        browser.close()
    mock.reset()
    for line in bad:
        print("FAIL", line)
    print(f"{len(list(out.glob('*.png')))} screenshots; automated failures: {len(bad)}")
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
