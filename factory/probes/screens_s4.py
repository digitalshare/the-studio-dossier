"""Stage-4 screens (S4-054): a crafted corpus, then screenshots with automated checks.

    python screens_s4.py gen NEW_CORPUS_DIR
    python screens_s4.py shoot NEW_OUT_DIR --service S --mock M     # mock serves that corpus
    python screens_s4.py compare OUT_DIR --service S4 --old S3 --mock M   # sample corpus

shoot: dossier, evidence, contested and list at 375x812 and 1440x900 in each investor
state (many with long names and hosts, members beside single-source names, single-source
names only, none found, building, failed first build). Checks: no horizontal scroll, no
console error, no other origin, accessible names, labels, visible focus, AA contrast, no
test id beyond the stage-2 set, none naming investors or executives, and the origin and
corroboration lines against the API. Looking at the PNGs is the review.
compare: the same sample data in a stage-3 and a stage-4 service; test ids must be the
same set on every screen. Stage-3 text lines that are gone are printed for reading, not
failed: stage 4 changes answers (lookalike pages lose kind own) and X1/X3 changed wording.
"""
import json
import re
import sys
from pathlib import Path

from playwright.sync_api import sync_playwright

from common import PASSWORD, Mock, Service, args_parser, fixture
from screens_review import CHECKS_JS

METHODS = ["search", "extract", "research"]
SIZES = (("phone", 375, 812), ("desktop", 1440, 900))
LONG_HOST = ("the-extremely-long-regional-business-wire-service-for-startups."
             "newsroom-syndication-network-example.test")
LONG_NAME = "Northern Provincial Teachers Retirement Infrastructure Opportunity Capital"
MANY = ["Alder Ridge Ventures", "Birchwater Capital", "Cobalt Harbor Partners", "Drumlin Fund",
        "Eastgate Investments", "Foxglove Holdings", "Granite Pass Equity", "Hollowmere Ventures",
        "Ironbark Capital", LONG_NAME, "Juniper Vale Partners", "Kittiwake Fund"]


def page(url, text, kind="own", registrant=None, published=None, first=None, title="Page"):
    return {"url": url, "kind": kind, "epochs": [0, 1], "searchable": True,
            "published_at": published, "true_from": None, "title": title, "text": text,
            "facts": {}, "lineage": {"canonical": None, "first_published_by": first,
                                     "registrant": registrant or url.split("/")[2]}}


def companies():
    def own(d, path, text, **kw):
        return page(f"https://{d}/{path}", text, registrant=d, **kw)

    def news(host, path, text, **kw):
        return page(f"https://{host}/{path}", text, kind="news",
                    published="2026-01-05T00:00:00Z", **kw)

    d = "lantern-works.test"
    yield d, "Lantern Works", [
        own(d, "about", "Lantern Works was founded in 2014.\nLantern Works is based in Porto.\n"
            "Mira Okafor serves as CEO of Lantern Works.\n"
            "Lantern Works CTO Jonas Feld leads engineering."),
        own(d, "team", "Lantern Works CTO Petra Lindqvist runs the platform."),
        own(d, "investors", "\n".join(f"Lantern Works investors include {n}." for n in MANY)),
        news("citywire.test", "2026/lantern", "Lantern Works was founded in 2014.\n"
             "Lantern Works is backed by Tern Island Ventures.\n"
             "Lantern Works counts Solitary Signal Partners among its investors."),
        news("harbourpost.test", "2026/very/long/path/segment/that/keeps/going/lantern-works-raises-again",
             "Lantern Works was founded in 2014.\n"
             "Lantern Works is backed by Tern Island Ventures.", first=LONG_HOST),
        news("plainherald.test", "lantern", "Lantern Works is backed by Lone Meadow Capital.\n"
             "Lantern Works is based in Lisbon."),
    ]
    d = "solo-only.test"
    yield d, "Solo Only", [
        own(d, "about", "Solo Only was founded in 2019."),
        news("citywire.test", "2026/solo", "Solo Only is backed by Solitary Signal Partners."),
        news("plainherald.test", "solo", "Solo Only investors include Lone Meadow Capital."),
    ]
    d = "quiet-harbor.test"
    yield d, "Quiet Harbor", [own(d, "about", "Quiet Harbor was founded in 2011.")]


def gen(out):
    out.mkdir(parents=True, exist_ok=False)
    for domain, name, pages in companies():
        (out / f"{domain}.json").write_text(
            json.dumps({"domain": domain, "names": [name], "pages": pages}, indent=1))
    print(f"wrote {out}")


class Screens:
    def __init__(self, a):
        self.a = a
        self.mock = Mock(a.mock, a.token)
        self.bad = []

    def sign_in(self, browser, base, width, height):
        context = browser.new_context(base_url=base, viewport={"width": width, "height": height})
        context.set_default_timeout(20000)
        p = context.new_page()
        self.errors, self.foreign = [], []
        p.on("pageerror", lambda e: self.errors.append(str(e)))
        p.on("console", lambda m: m.type == "error" and self.errors.append(m.text))
        p.on("request", lambda r: not r.url.startswith(base) and self.foreign.append(r.url))
        p.goto("/login")
        p.get_by_test_id("login-email").fill("ada@example.com")
        p.get_by_test_id("login-password").fill(PASSWORD)
        p.get_by_test_id("login-submit").click()
        p.get_by_test_id("current-user").wait_for()
        return context, p

    def open(self, p, path, marker):
        p.goto(path)
        p.get_by_test_id(marker).wait_for()
        p.wait_for_timeout(400)

    @staticmethod
    def ids(p):
        return sorted(p.eval_on_selector_all("[data-testid]", "els => els.map(e => e.dataset.testid)"))


def shoot(x, out):
    a = x.a
    out.mkdir(parents=True, exist_ok=False)
    svc = Service(a.service, timeout=30)
    x.mock.reset(0)
    svc.reset(fixture())
    token = svc.login()
    domains = [d for d, _, _ in companies()]
    for d in domains:
        svc.create(token, d)
        svc.settle(token, d, 60)
    for provider in ("nimble", "tavily"):
        x.mock.fault(provider, METHODS, "error")
    svc.create(token, "down-company.test")
    svc.settle(token, "down-company.test", 60)
    x.mock.reset(0)
    bodies = {d: svc.dossier(token, d) for d in domains + ["down-company.test"]}
    for d, body in bodies.items():
        f = body["fields"]["investors"]
        print(f"     {d}: {body['state']} investors {f['status']} members {len(f['value'] or [])} "
              f"candidates {len(f['candidates'])} origins {len(f['origins'])}; executives "
              f"{body['fields']['executives']['status']}")
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        for label, width, height in SIZES:
            context, p = x.sign_in(browser, a.service, width, height)

            def shot(name, path, marker, domain=None, screen=None):
                x.open(p, path, marker)
                p.screenshot(path=out / f"{label}-{name}.png", full_page=True)
                found = p.evaluate(CHECKS_JS)
                where = f"{label} {name}"
                if found["overflow"] > 0:
                    x.bad.append(f"{where}: horizontal scroll {found['overflow']}px {found['offenders'][:3]}")
                for key in ("unnamed", "unlabelled", "contrast"):
                    if found[key]:
                        x.bad.append(f"{where}: {key} {found[key][:4]}")
                named = [i for i in x.ids(p) if re.search("invest|exec|origin|corrob", i)]
                if named:
                    x.bad.append(f"{where}: test ids {named[:5]}")
                text = p.locator("#app").inner_text()
                if re.search(r"\[object |undefined|\bnull\b|NaN", text):
                    x.bad.append(f"{where}: raw value in text")
                if domain:
                    lines(p, bodies[domain], screen, where)

            def lines(p, body, screen, where):
                """One independence line per field with origins, naming exactly those."""
                shown = p.locator(".independence").all_inner_texts()
                want = [f for f in body["fields"].values() if f.get("origins")]
                if len(shown) != len(want):
                    x.bad.append(f"{where}: {len(shown)} independence lines for {len(want)} fields")
                    return
                for line, f in zip(shown, want):
                    names = line.split(": ", 1)[1].split(". Corroborated since")[0].rstrip(".")
                    if sorted(names.split(", ")) != sorted(f["origins"]) \
                            or ("Corroborated since" in line) != bool(f["corroborated_since"]) \
                            or not line.startswith(f"{len(f['origins'])} independent source"):
                        x.bad.append(f"{where}: line {line[:150]!r} vs {f['origins']} "
                                     f"{f['corroborated_since']}")

            for n, d in enumerate(domains + ["down-company.test"], 1):
                shot(f"{n}a-dossier-{d.split('.')[0]}", f"/dossiers/{d}", "field-ceo", d, "dossier")
                shot(f"{n}b-evidence-{d.split('.')[0]}", f"/dossiers/{d}/evidence", "evidence-ceo", d, "evidence")
            shot("5-contested", "/contested", "contested-list")
            shot("6-list", "/", "current-user")
            for provider in ("nimble", "tavily"):
                x.mock.fault(provider, METHODS, "delay", 8)
            svc.create(token, f"slow-{label}.test")
            shot("7a-dossier-building", f"/dossiers/slow-{label}.test", "field-ceo")
            shot("7b-evidence-building", f"/dossiers/slow-{label}.test/evidence", "evidence-ceo")
            svc.settle(token, f"slow-{label}.test", 90)
            x.mock.reset(0)
            # keyboard: every link and button of the longest dossier is reached by Tab, in
            # document order, each with a visible change on focus
            x.open(p, "/dossiers/lantern-works.test", "field-ceo")
            total = p.evaluate("""() => [...document.querySelectorAll('a[href], button:not([disabled]), input')]
                .filter(e => e.offsetParent !== null).length""")
            seen, invisible = [], []
            p.evaluate("document.activeElement && document.activeElement.blur()")
            for _ in range(total + 3):
                p.keyboard.press("Tab")
                info = p.evaluate("""() => { const e = document.activeElement;
                    if (!e || e === document.body) return null;
                    const s = getComputedStyle(e);
                    return {key: [...document.querySelectorAll('*')].indexOf(e),
                            ring: (s.outlineStyle !== 'none' && parseFloat(s.outlineWidth) > 0) || s.boxShadow !== 'none',
                            text: (e.innerText || e.getAttribute('aria-label') || '').slice(0, 60)}; }""")
                if info is None or info["key"] in [s["key"] for s in seen]:
                    continue
                seen.append(info)
                if not info["ring"]:
                    invisible.append(info["text"])
            order = [s["key"] for s in seen]
            if len(seen) != total or order != sorted(order) or invisible:
                x.bad.append(f"{label} keyboard: reached {len(seen)} of {total}, in order "
                             f"{order == sorted(order)}, no focus ring on {invisible[:4]}")
            print(f"     {label}: keyboard reached {len(seen)} of {total} controls")
            x.bad.extend(f"{label}: console/page error {e}" for e in x.errors)
            x.bad.extend(f"{label}: request elsewhere {u}" for u in x.foreign)
            context.close()
        browser.close()
    print(f"{len(list(out.glob('*.png')))} screenshots")


def compare(x, out):
    """The sample corpus in both stages: same test ids; stage-3 text only gains lines."""
    a = x.a
    out.mkdir(parents=True, exist_ok=False)
    new, old = Service(a.service, timeout=30), Service(a.old, timeout=30)
    domains = ["mosaic-freight.test", "ostrava-mobility.test", "ashgrove-solar.test"]
    for svc in (old, new):
        x.mock.reset(0)
        svc.reset(fixture())
        token = svc.login()
        svc.clock("2026-03-01T09:00:00+00:00")
        for d in domains:
            svc.create(token, d)
            svc.settle(token, d, 60)
    paths = [("/", "current-user"), ("/contested", "contested-list")]
    for d in domains:
        paths += [(f"/dossiers/{d}", "field-ceo"), (f"/dossiers/{d}/evidence", "evidence-ceo")]
    with sync_playwright() as pw:
        browser = pw.chromium.launch(channel="chromium")
        for label, width, height in SIZES:
            seen = {}
            for name, svc in (("s3", a.old), ("s4", a.service)):
                context, p = x.sign_in(browser, svc, width, height)
                for path, marker in paths:
                    x.open(p, path, marker)
                    seen[name, path] = (x.ids(p), p.locator("#app").inner_text())
                    slug = path.strip("/").replace("/", "-").replace(".test", "") or "list"
                    p.screenshot(path=out / f"{label}-{slug}-{name}.png", full_page=True)
                context.close()
            for path, _ in paths:
                (ids3, text3), (ids4, text4) = seen["s3", path], seen["s4", path]
                lost, added = sorted(set(ids3) - set(ids4)), sorted(set(ids4) - set(ids3))
                if lost or added:
                    x.bad.append(f"{label} {path}: test ids lost {lost[:5]} added {added[:5]}")
                # every stage-3 line, in order, is still there (units spent may differ)
                norm = lambda t: [re.sub(r"\b[\d,]+ units?\b", "N units", ln.strip())
                                  for ln in t.splitlines() if ln.strip()]
                rest = iter(norm(text4))
                missing = [ln for ln in norm(text3) if not any(ln == other for other in rest)]
                if missing:
                    print(f"     {label} {path}: stage-3 lines gone or moved (read these) {missing[:4]}")
                print(f"     {label} {path}: {len(set(ids3))} test ids in stage 3, {len(set(ids4))} in "
                      f"stage 4; lines {len(norm(text3))} -> {len(norm(text4))}")
        browser.close()


def main():
    p = args_parser(__doc__)
    p.add_argument("command", choices=("gen", "shoot", "compare"))
    p.add_argument("dir")
    p.add_argument("--old")
    a = p.parse_args()
    if a.command == "gen":
        gen(Path(a.dir))
        return
    x = Screens(a)
    (shoot if a.command == "shoot" else compare)(x, Path(a.dir))
    x.mock.reset()
    for line in dict.fromkeys(x.bad):
        print("FAIL", line[:500])
    print(f"stage-4 screen checks: {len(dict.fromkeys(x.bad))} automated failures")
    sys.exit(1 if x.bad else 0)


if __name__ == "__main__":
    main()
