"""Stage-3 screens with the seventh field: `executives` takes none of the stage-2 testids,
"no field is contested" means none of the six, and the screens still render.

    python probe_ui_s3.py CRAFTED_DIR --service URL --mock URL   # mock must serve CRAFTED_DIR
"""
import sys

from playwright.sync_api import sync_playwright

from appendixa import FIELDS
from common import PASSWORD, Mock, Service, args_parser, fixture

DOMAIN = "elm-wharf.test"


def main():
    p = args_parser(__doc__)
    p.add_argument("corpus_dir")
    a = p.parse_args()
    svc, mock = Service(a.service, timeout=30), Mock(a.mock, a.token)
    mock.reset()
    svc.reset(fixture())
    token = svc.login()
    assert svc.create(token, DOMAIN).status_code == 202
    body = svc.settle(token, DOMAIN, 120)
    failed = 0

    def check(name, bad):
        nonlocal failed
        failed += bool(bad)
        print(("FAIL " if bad else "PASS ") + name + (f": {bad[:6]}" if bad else ""))

    execs = body["fields"].get("executives", {})
    check("the API has contested executives and no contested stage-2 field",
          [] if execs.get("status") == "contested"
          and all(body["fields"][f]["status"] != "contested" for f in FIELDS)
          else [f"executives {execs.get('status')}"])
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        for width, height in ((375, 812), (1440, 900)):
            page = browser.new_page(base_url=a.service, viewport={"width": width, "height": height})
            errors = []
            page.on("pageerror", lambda e: errors.append(str(e)))
            tid = page.get_by_test_id
            page.goto("/login")
            tid("login-email").fill("ada@example.com")
            tid("login-password").fill(PASSWORD)
            tid("login-submit").click()
            tid("current-user").wait_for()
            for path, marker in ((f"/dossiers/{DOMAIN}", "field-founded_year"),
                                 (f"/dossiers/{DOMAIN}/evidence", "evidence-founded_year"),
                                 ("/contested", "empty-contested")):
                page.goto(path)
                bad = []
                try:
                    tid(marker).wait_for(timeout=8000)
                except Exception:  # noqa: BLE001
                    bad.append(f"{marker} never appeared")
                ids = page.eval_on_selector_all("[data-testid]", "els => els.map(e => e.dataset.testid)")
                bad += [f"testid {i}" for i in ids if "executives" in i]
                if path == "/contested" and tid("contested-list").count():
                    bad.append("contested-list shown for executives alone")
                if page.evaluate("document.documentElement.scrollWidth - window.innerWidth") > 0:
                    bad.append("horizontal scroll")
                shown = page.locator("#app").inner_text()
                if "[object Object]" in shown:
                    bad.append("an executives object printed as [object Object]")
                names = [m["name"] for m in execs.get("value") or []]
                print(f"     {width} {path}: executive names visible: {[n for n in names if n in shown]}")
                check(f"{width} {path}", bad)
            check(f"{width} no page errors", errors)
            page.close()
        browser.close()
    mock.reset()
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
