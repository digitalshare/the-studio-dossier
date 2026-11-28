"""Screen review: every stage-2 route in every state at 375x812 and 1440x900.

    <kickoff venv>/bin/python screens_review.py NEW_OUT_DIR [--service URL] [--mock URL] [--insecure-host NAME]

Writes one full-page PNG per state and width, plus report.txt. The PNGs are for a person (the
editor) to LOOK at; the automated checks only catch what a machine can:
horizontal page scrolling, console errors, requests to any other origin (assets must be in the
image), controls without an accessible name, inputs without a visible label, focus that does
not change how an element looks, and text contrast under WCAG AA.
Exit 1 when an automated check fails or a state's expected data-testid never appears.
"""
import sys
import time
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import PASSWORD, Mock, Service, args_parser, fixture

WIDTHS = {"phone": (375, 812), "desktop": (1440, 900)}
CONTESTED, UNKNOWN = "mosaic-freight.test", "ashgrove-solar.test"
OTHERS = ["windrush-bakery.test", "pemberton-analytics.test", "ferncliff-foods.test"]
LONG = "an-extraordinarily-long-company-label-for-wrapping-checks-abc." * 3 + "test"

CHECKS_JS = r"""
() => {
  const out = {overflow: 0, offenders: [], unnamed: [], unlabelled: [], contrast: []};
  const doc = document.documentElement;
  out.overflow = Math.max(doc.scrollWidth, document.body.scrollWidth) - doc.clientWidth;
  const visible = e => { const s = getComputedStyle(e), r = e.getBoundingClientRect();
    return r.width > 1 && r.height > 1 && s.visibility !== 'hidden' && s.display !== 'none' && +s.opacity > 0; };
  const label = e => (e.getAttribute('data-testid') || e.tagName.toLowerCase() + (e.className ? '.' + String(e.className).split(' ')[0] : ''));
  if (out.overflow > 0) for (const e of document.querySelectorAll('body *'))
    if (visible(e) && e.getBoundingClientRect().right > doc.clientWidth + 1 && out.offenders.length < 6) out.offenders.push(label(e));
  for (const e of document.querySelectorAll('button, a[href], input, select, textarea')) {
    if (!visible(e) || e.type === 'hidden') continue;
    const aria = e.getAttribute('aria-label') || (e.getAttribute('aria-labelledby') ? 'y' : '');
    const lab = e.labels && [...e.labels].some(visible);
    if (['INPUT','SELECT','TEXTAREA'].includes(e.tagName)) { if (!lab) out.unlabelled.push(label(e)); }
    else if (!(e.textContent.trim() || aria || e.title)) out.unnamed.push(label(e));
  }
  const cv = document.createElement('canvas').getContext('2d', {willReadFrequently: true});
  const rgba = c => { cv.clearRect(0,0,1,1); cv.fillStyle = '#000'; cv.fillStyle = c; cv.fillRect(0,0,1,1);
    const d = cv.getImageData(0,0,1,1).data; return [d[0], d[1], d[2], d[3]/255]; };
  const over = (top, under) => [0,1,2].map(i => top[i]*top[3] + under[i]*(1-top[3])).concat(1);
  const lum = c => { const f = v => { v /= 255; return v <= .03928 ? v/12.92 : Math.pow((v+.055)/1.055, 2.4); };
    return .2126*f(c[0]) + .7152*f(c[1]) + .0722*f(c[2]); };
  const bg = e => { const chain = []; for (let n = e; n; n = n.parentElement) chain.push(n);
    let colour = [255,255,255,1], image = false;
    for (const n of chain.reverse()) { const s = getComputedStyle(n); if (s.backgroundImage !== 'none') image = true;
      const c = rgba(s.backgroundColor); if (c[3] > 0) colour = over(c, colour); }
    return image ? null : colour; };
  const seen = new Set();
  for (const e of document.querySelectorAll('body *')) {
    if (!visible(e) || e.disabled || e.closest('[disabled]')) continue;
    if (![...e.childNodes].some(n => n.nodeType === 3 && n.textContent.trim())) continue;
    const s = getComputedStyle(e), back = bg(e); if (!back) continue;
    const fg = over(rgba(s.color), back), a = lum(fg), b = lum(back);
    const ratio = (Math.max(a,b)+.05)/(Math.min(a,b)+.05), size = parseFloat(s.fontSize);
    const need = (size >= 24 || (size >= 18.66 && +s.fontWeight >= 700)) ? 3 : 4.5;
    const key = label(e) + s.color;
    if (ratio < need - 0.05 && !seen.has(key)) { seen.add(key); out.contrast.push(label(e) + ' ' + ratio.toFixed(2) + ' (' + Math.round(size) + 'px) "' + e.textContent.trim().slice(0,30) + '"'); }
  }
  return out;
}
"""

FOCUS_JS = """() => { const e = document.activeElement; if (!e || e === document.body) return null;
  const s = getComputedStyle(e); return {name: e.getAttribute('data-testid') || e.tagName,
  look: [s.outlineStyle, s.outlineWidth, s.outlineColor, s.boxShadow, s.borderColor, s.backgroundColor, s.textDecorationLine].join('|')}; }"""

BLUR_LOOK_JS = """n => { const e = document.activeElement; e.blur(); const s = getComputedStyle(e);
  const look = [s.outlineStyle, s.outlineWidth, s.outlineColor, s.boxShadow, s.borderColor, s.backgroundColor, s.textDecorationLine].join('|');
  e.focus({focusVisible: true}); return look; }"""


class Review:
    def __init__(self, a, out):
        self.a, self.out = a, out
        self.svc, self.mock = Service(a.service, timeout=15), Mock(a.mock, a.token)
        self.lines, self.failures = [], 0

    def note(self, line, bad=False):
        self.failures += bad
        self.lines.append(("FAIL " if bad else "     ") + line)
        print(self.lines[-1], flush=True)

    def api_state(self):
        """Seed through the API: contested, unknown, failed, building and a long domain."""
        self.mock.reset()
        self.svc.reset(fixture())
        token = self.svc.login()
        for d in [CONTESTED, UNKNOWN] + OTHERS:
            self.svc.create(token, d)
            self.svc.settle(token, d)
        for p in ("nimble", "tavily"):
            self.mock.fault(p, ["search", "extract", "research"], "error")
        self.svc.create(token, "down-company.test")
        self.svc.settle(token, "down-company.test")
        self.mock.reset()
        self.svc.create(token, LONG)
        self.svc.settle(token, LONG)
        return token

    def shot(self, page, width, name, expect_ids=()):
        for testid in expect_ids:
            try:
                page.get_by_test_id(testid).first.wait_for(state="attached", timeout=4000)
            except Exception:  # noqa: BLE001
                self.note(f"{width} {name}: data-testid '{testid}' never appeared", True)
        page.wait_for_timeout(250)
        page.screenshot(path=str(self.out / f"{width}-{name}.png"), full_page=True)
        found = page.evaluate(CHECKS_JS)
        if found["overflow"] > 0:
            self.note(f"{width} {name}: horizontal scroll by {found['overflow']}px {found['offenders']}", True)
        for key, what in (("unnamed", "control without a name"), ("unlabelled", "input without a visible label"),
                          ("contrast", "low contrast")):
            if found[key]:
                self.note(f"{width} {name}: {what}: {found[key][:5]}", True)

    def focus_walk(self, page, width, name, steps=14):
        weak = []
        for _ in range(steps):
            page.keyboard.press("Tab")
            got = page.evaluate(FOCUS_JS)
            if got and page.evaluate(BLUR_LOOK_JS, got["name"]) == got["look"]:
                weak.append(got["name"])
        if weak:
            self.note(f"{width} {name}: keyboard focus looks no different on {sorted(set(weak))}", True)
        page.screenshot(path=str(self.out / f"{width}-{name}-focus.png"))

    def run(self, browser, width):
        size = {"width": WIDTHS[width][0], "height": WIDTHS[width][1]}
        base = self.a.service
        if self.a.insecure_host:
            base = base.replace("127.0.0.1", self.a.insecure_host)
        context = browser.new_context(base_url=base, viewport=size)
        context.set_default_timeout(8000)
        page = context.new_page()
        errors, foreign = [], []
        page.on("console", lambda m: errors.append(m.text) if m.type == "error" else None)
        page.on("pageerror", lambda e: errors.append(f"uncaught: {e}"))
        page.on("request", lambda r: foreign.append(r.url) if not r.url.startswith((base, "data:")) else None)

        def step(name, fn):
            try:
                fn()
            except Exception as exc:  # noqa: BLE001
                self.note(f"{width} {name}: {type(exc).__name__}: {str(exc).splitlines()[0][:200]}", True)
                try:
                    page.screenshot(path=str(self.out / f"{width}-{name}-broken.png"), full_page=True)
                except Exception:  # noqa: BLE001
                    pass
            page.unroute_all(behavior="ignoreErrors")

        def go(path):
            page.goto(path)
            page.wait_for_load_state("networkidle")

        token = self.api_state()
        self.mock.reset()

        def signed_out():
            go("/signup")
            self.shot(page, width, "01-signup", ["signup-email", "signup-password", "signup-display-name", "signup-submit"])
            go("/login")
            self.shot(page, width, "02-login", ["login-email", "login-password", "login-submit"])
            self.focus_walk(page, width, "02-login", 6)
            page.get_by_test_id("login-email").fill("ada@example.com")
            page.get_by_test_id("login-password").fill("not the password")
            page.get_by_test_id("login-submit").click()
            self.shot(page, width, "03-login-error", ["auth-error"])
            go("/")
            self.shot(page, width, "04-list-signed-out")
            go(f"/dossiers/{CONTESTED}")
            self.shot(page, width, "05-dossier-signed-out")

        def sign_in():
            go("/login")
            page.get_by_test_id("login-email").fill("ada@example.com")
            page.get_by_test_id("login-password").fill(PASSWORD)
            page.get_by_test_id("login-submit").click()
            page.get_by_test_id("current-user").wait_for()

        def lists():
            go("/")
            self.shot(page, width, "10-list", ["dossier-list", "current-user", "logout-button", f"dossier-item-{CONTESTED}"])
            self.focus_walk(page, width, "10-list")
            page.get_by_test_id("dossier-search").fill("zzz-nothing")
            self.shot(page, width, "11-list-search-empty", ["empty-dossiers"])
            go("/")
            page.get_by_test_id("research-domain").fill("https://not a domain/")
            page.get_by_test_id("research-submit").click()
            self.shot(page, width, "12-list-refused", ["research-error"])

        def lose(route):
            if route.request.method == "POST":
                route.fetch()
                route.abort()
            else:
                route.continue_()

        def research_uncertain():
            go("/")
            page.route("**/dossiers", lose)
            page.get_by_test_id("research-domain").fill("brightwater-labs.test")
            page.get_by_test_id("research-submit").click()
            self.shot(page, width, f"13-list-uncertain", ["research-uncertain"])

        def loading():
            held = []
            page.route("**/dossiers**", lambda r: held.append(r) if r.request.resource_type in ("fetch", "xhr") else r.continue_())
            for path, name in (("/", "14-list-loading"), (f"/dossiers/{CONTESTED}", "15-dossier-loading"),
                               (f"/dossiers/{CONTESTED}/evidence", "16-evidence-loading"), ("/contested", "17-contested-loading")):
                page.goto(path, wait_until="domcontentloaded")
                page.wait_for_timeout(700)
                page.screenshot(path=str(self.out / f"{width}-{name}.png"), full_page=True)

        def dossiers():
            go(f"/dossiers/{CONTESTED}")
            self.shot(page, width, "20-dossier-contested", ["dossier-domain", "dossier-state", "dossier-spent", "dossier-refresh", "dossier-reload", "dossier-evidence-link"])
            self.focus_walk(page, width, "20-dossier-contested")
            go(f"/dossiers/{UNKNOWN}")
            self.shot(page, width, "21-dossier-unknown", ["field-hq_city"])
            go("/dossiers/down-company.test")
            self.shot(page, width, "22-dossier-failed", ["dossier-state"])
            go("/dossiers/never-asked.test")
            self.shot(page, width, "23-dossier-not-found", ["dossier-not-found"])
            go(f"/dossiers/{LONG}")
            self.shot(page, width, "24-dossier-long-domain", ["dossier-domain"])
            go(f"/dossiers/{CONTESTED}")
            page.route("**/refresh", lose)
            page.get_by_test_id("dossier-refresh").click()
            self.shot(page, width, "25-dossier-refresh-uncertain", ["refresh-uncertain"])
            page.unroute_all()
            page.route("**/refresh", lambda r: r.fulfill(status=404, content_type="application/json",
                                                         body='{"error":{"code":"not_found","message":"no such dossier"}}'))
            go(f"/dossiers/{UNKNOWN}")
            page.get_by_test_id("dossier-refresh").click()
            self.shot(page, width, "26-dossier-refresh-refused", ["refresh-error"])

        def building():
            for p in ("nimble", "tavily"):
                self.mock.fault(p, ["search"], "delay", 6)
            self.svc.create(token, "quillmate.test")
            go("/dossiers/quillmate.test")
            self.shot(page, width, "27-dossier-building", ["dossier-state"])
            go("/")
            self.shot(page, width, "28-list-with-building", ["dossier-item-quillmate.test"])
            self.svc.settle(token, "quillmate.test", 60)
            self.mock.reset()

        def evidence():
            go(f"/dossiers/{CONTESTED}/evidence")
            self.shot(page, width, "30-evidence", ["evidence-legal_name", "evidence-funding_total"])
            go(f"/dossiers/{UNKNOWN}/evidence")
            self.shot(page, width, "31-evidence-unknown", ["evidence-empty-hq_city"])
            go(f"/dossiers/{LONG}/evidence")
            self.shot(page, width, "32-evidence-all-empty", ["evidence-empty-ceo"])
            go("/contested")
            self.shot(page, width, "40-contested", ["contested-list"])
            self.focus_walk(page, width, "40-contested", 8)

        def empty():
            self.svc.reset(fixture())
            page.evaluate("() => localStorage.clear()")
            sign_in()
            go("/")
            self.shot(page, width, "50-list-empty", ["empty-dossiers", "research-domain"])
            go("/contested")
            self.shot(page, width, "51-contested-empty", ["empty-contested"])
            page.get_by_test_id("logout-button").click()
            page.wait_for_timeout(600)
            self.shot(page, width, "52-after-logout")

        step("signed-out", signed_out)
        step("sign-in", sign_in)
        before = len(errors)
        for name, fn in (("lists", lists), ("research-uncertain", research_uncertain), ("loading", loading),
                         ("dossiers", dossiers), ("building", building), ("evidence", evidence), ("empty", empty)):
            step(name, fn)
        unexpected = [e for e in errors if "Failed to load resource" not in e]
        if unexpected:
            self.note(f"{width}: console errors: {list(dict.fromkeys(unexpected))[:6]}", True)
        self.note(f"{width}: console resource errors (expected for refused/lost requests): {len(errors) - len(unexpected)}")
        if foreign:
            self.note(f"{width}: requests to another origin: {list(dict.fromkeys(foreign))[:6]}", True)
        del before
        context.close()


def main():
    p = args_parser(__doc__)
    p.add_argument("out")
    p.add_argument("--insecure-host", help="reach the service by this name over plain HTTP (not a secure context)")
    a = p.parse_args()
    out = Path(a.out)
    out.mkdir(parents=True, exist_ok=False)
    review = Review(a, out)
    started = time.monotonic()
    with sync_playwright() as driver:
        args = []
        if a.insecure_host:
            args.append(f"--host-resolver-rules=MAP {a.insecure_host} 127.0.0.1")
        browser = driver.chromium.launch(channel="chromium", args=args)
        for width in WIDTHS:
            review.run(browser, width)
        browser.close()
    review.mock.reset()
    review.note(f"{len(list(out.glob('*.png')))} screenshots in {out} ({time.monotonic() - started:.0f}s); "
                f"automated failures: {review.failures}. The screenshots still have to be looked at.")
    (out / "report.txt").write_text("\n".join(review.lines) + "\n", encoding="utf-8")
    sys.exit(1 if review.failures else 0)


if __name__ == "__main__":
    main()
