"""Step 14: odd hosts through build, export, import into a second service and restart.
(Supervisor's WI-4.3 B1 and R1; S4-083..S4-097 for what must survive.)

    python probe_s4_oddhosts.py gen NEW_CORPUS_DIR
    python probe_s4_oddhosts.py run NEW_CORPUS_DIR CONTAINER --service S --service2 S2 --mock M
        # the mock serves NEW_CORPUS_DIR; CONTAINER is the docker name of service S

One company per host string, which is put in three places: the Canonical of a supporting
news page (unserved), the First-Published-By of another, the Registrant of a third. A
second set puts it in a page's own URL (hosts a URL can carry). What must hold whatever
the origin rule makes of the string: the build ends ready and supports the value; the
export imports into a second service (204); every read answers the same there, after a
re-import into the first, and after a restart; the re-export equals the export; a refresh
after import ends ready; no 5xx; no traceback in the container log. The origins are
printed to be read against the ledger.
"""
import json
import subprocess
import sys
import time
from pathlib import Path

import s3snapshot
from common import Mock, Service, args_parser, fixture, key

HOSTS = [
    ("underscore", "my_blog.test"), ("trailing-space", "my_blog.test "),
    ("leading-space", " my_blog.test"), ("no-break-space", "my_blog.test "),
    ("ideographic-space", "　my_blog.test"), ("file-separator", "my_blog.test\x1c"),
    ("inner-space", "my blog.test"), ("ipv6", "[2001:db8::1]"), ("non-ascii", "bücher.test"),
    ("double-dot", "a..b"), ("upper-www-dot", "WWW.Upper.TEST."), ("ipv4", "192.0.2.7"),
    ("hyphen-edges", "-bad-.test"), ("port-and-user", "user@blog.test:8443"),
    ("bad-port", "blog.test:99999"), ("open-bracket", "[2001:db8::1"),
    ("empty-host", ""),                    # Canonical "https:///p"
    ("long-3000", "a" * 2990 + ".test"),
]
IN_URL = ["my_blog.test", "WWW.Upper.TEST.", "[2001:db8::1]", "bücher.test", "a..b",
          "192.0.2.7",
          # whitespace in a page URL's host (supervisor's WI-4.3 B1)
          "my_blog.test ", " my_blog.test", "my_blog.test ", "　my_blog.test",
          "my_blog.test\x1c", "a" * 2990 + ".test"]


def companies():
    def page(url, text, kind="news", canonical=None, first=None, registrant=None):
        return {"url": url, "kind": kind, "epochs": [0, 1], "searchable": True,
                "published_at": "2026-01-05T00:00:00Z" if kind == "news" else None,
                "true_from": None, "title": "Page", "text": text, "facts": {},
                "lineage": {"canonical": canonical, "first_published_by": first,
                            "registrant": registrant}}

    rows = [(f"odd-{label}.test", label, host, False) for label, host in HOSTS] \
        + [(f"url-{n}.test", f"url host {host!r}", host, True) for n, host in enumerate(IN_URL)]
    for domain, label, host, in_url in rows:
        name = " ".join(w.title() for w in domain[:-5].split("-"))
        fact = f"{name} was founded in 2014."
        pages = [page(f"https://{domain}/about", f"{name} is based in Porto.", kind="own",
                      registrant=domain)]
        if in_url:
            pages.append(page(f"https://{host}/p/{domain}", fact))
        else:
            pages += [page(f"https://copyone.test/{domain}", fact, canonical=f"https://{host}/p"),
                      page(f"https://copytwo.test/{domain}", fact, first=host),
                      page(f"https://copythree.test/{domain}", fact, registrant=host)]
        yield domain, name, label, pages


def main():
    p = args_parser(__doc__)
    p.add_argument("command", choices=("gen", "run"))
    p.add_argument("corpus_dir")
    p.add_argument("container", nargs="?")
    a = p.parse_args()
    if a.command == "gen":
        out = Path(a.corpus_dir)
        out.mkdir(parents=True, exist_ok=False)
        for domain, name, _, pages in companies():
            (out / f"{domain}.json").write_text(
                json.dumps({"domain": domain, "names": [name], "pages": pages}, indent=1))
        print(f"wrote {out}")
        return

    mock = Mock(a.mock, a.token)
    one, two = Service(a.service, timeout=30), Service(a.service2, timeout=30)
    failed = []

    def check(name, bad):
        print(("FAIL " if bad else "PASS ") + name, flush=True)
        for line in list(dict.fromkeys(map(str, bad)))[:12]:
            print(f"     {line[:400]}")
        if bad:
            failed.append(name)

    mock.reset(0)
    one.reset(fixture())
    two.reset(fixture())
    token = one.login()
    rows = list(companies())
    bad = []
    for domain, _, label, _ in rows:
        r = one.create(token, domain, key())
        if r.status_code != 202:
            bad.append(f"{label}: create {r.status_code} {r.text[:150]}")
            continue
        try:
            body = one.settle(token, domain, 60)
        except Exception as exc:  # noqa: BLE001
            bad.append(f"{label}: never settled: {exc!r}")
            continue
        got = body["fields"]["founded_year"]
        if body["state"] != "ready" or got["value"] != 2014:
            bad.append(f"{label}: {body['state']}, founded_year {got['status']} {got['value']}")
        print(f"     {label:28} origins {got.get('origins')} candidates "
              f"{[(c['url'][:40], c.get('origin')) for c in got.get('candidates', [])]}"[:600])
    check(f"every build of {len(rows)} ends ready and supports the value", bad)

    def reads(service):
        try:
            return s3snapshot.take(service, token), []
        except Exception as exc:  # noqa: BLE001
            return None, [f"reading failed: {exc!r}"[:300]]

    before, bad = reads(one)
    check("every read answers before the export", bad)
    r = one.get("/_test/export")
    export = r.json() if r.status_code == 200 else None
    check("export answers 200", [] if export else [f"{r.status_code} {r.text[:200]}"])
    if before is None or export is None:
        sys.exit(1)

    def same(service, label, state):
        after, bad = reads(service)
        bad = bad or s3snapshot.differences(before, after)
        again = service.get("/_test/export")
        if again.status_code != 200:
            bad.append(f"re-export {again.status_code}")
        else:
            again = again.json()
            again["state"]["clock"] = state["state"].get("clock")  # S1-176
            if again != state:
                bad.append("re-export differs from the export")
        check(label, bad)

    for service, label in ((two, "import into a second service"), (one, "re-import into the first")):
        mock.reset(0)
        r = service.post("/_test/import", json=export)
        check(f"{label} answers 204", [] if r.status_code == 204 else [f"{r.status_code} {r.text[:300]}"])
        if r.status_code == 204:
            same(service, f"{label}: {len(before)} reads and the export unchanged", export)
    subprocess.run(["docker", "restart", "-t", "0", a.container], check=True, capture_output=True)
    for _ in range(150):
        try:
            if one.get("/health").status_code == 200:
                break
        except Exception:  # noqa: BLE001
            pass
        time.sleep(0.2)
    else:
        check("healthy after restart", ["no health within 30 s"])
        sys.exit(1)
    same(one, "after a restart: reads and export unchanged", export)
    bad = []
    mock.reset(1)
    for domain, _, label, _ in rows:
        r = two.refresh(token, domain, key())
        if r.status_code != 202:
            bad.append(f"{label}: refresh {r.status_code}")
            continue
        if two.settle(token, domain, 60)["state"] != "ready":
            bad.append(f"{label}: refresh after import not ready")
    check("a refresh after import ends ready for every company", bad)
    log = subprocess.run(["docker", "logs", a.container], capture_output=True, text=True)
    text = log.stdout + log.stderr
    check("no traceback in the container log",
          [text[text.find("Traceback"):][:600]] if "Traceback" in text else [])
    for line in one.server_errors + two.server_errors:
        check("no 5xx", [line])
    mock.reset()
    print(f"odd-host probes: {len(failed)} failed")
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
