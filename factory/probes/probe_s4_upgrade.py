"""Stage 4 upgrades from the frozen stage-1, stage-2 and stage-3 images.

    python probe_s4_upgrade.py --source1 U --source2 U --source3 U --service S4 --service2 S4B [--mock URL]

For each source: build history there, record every read answer, export, import into stage 4.
Every old answer must be unchanged once the stage-4 additions are removed (for stage 1 and 2,
whose reads are fewer, the plain dossier and list). Imported candidates take their URL's
host as origin; investors are unknown with no history; a stage-4 round trip is exact.
"""
import copy
import sys

import s3snapshot
from common import Mock, Service, args_parser, fixture, key
from stage4 import FIELDS4, host_of

DOMAINS = ["ashgrove-solar.test", "mosaic-freight.test", "quillmate.test", "tidemark-energy.test",
           "ferncliff-foods.test", "larkspur-health.test"]
T = ["2026-03-01T09:00:00+00:00", "2026-04-01T09:00:00+00:00", "2026-05-01T09:00:00+00:00"]
NEW = ("origins", "corroborated", "corroborated_since")


def without_stage4(body, old_fields):
    """A stage-4 answer cut down to what the older service answered."""
    body = copy.deepcopy(body)
    if isinstance(body, dict) and isinstance(body.get("fields"), dict):
        body["fields"] = {f: v for f, v in body["fields"].items() if f in old_fields}
        for v in body["fields"].values():
            if isinstance(v, dict):
                for k in NEW:
                    v.pop(k, None)
                for c in v.get("candidates", []):
                    c.pop("origin", None)
    return body


def main():
    p = args_parser(__doc__)
    for n in (1, 2, 3):
        p.add_argument(f"--source{n}", required=True)
    a = p.parse_args()
    mock = Mock(a.mock, a.token)
    new, other = Service(a.service, timeout=20), Service(a.service2, timeout=20)
    failed = []

    def check(name, bad):
        print(("FAIL " if bad else "PASS ") + name, flush=True)
        for line in list(dict.fromkeys(bad))[:10]:
            print(f"     {line[:420]}")
        if bad:
            failed.append(name)

    for stage, url in ((1, a.source1), (2, a.source2), (3, a.source3)):
        old = Service(url, timeout=20)
        mock.reset(0)
        old.reset(fixture())
        token = old.login()
        replays = {}
        for i, stamp in enumerate(T):
            old.clock(stamp)
            for d in DOMAINS:
                mock.reset(i % 2)
                idem = key()
                r = old.create(token, d, idem) if i == 0 else old.refresh(token, d, idem)
                assert r.status_code == 202, r.text
                old.settle(token, d, 120)
                replays[d, i] = (idem, r.json())
        if stage == 3:
            before = s3snapshot.take(old, token)
        else:
            before = {f"/dossiers/{d}": (200, old.dossier(token, d)) for d in DOMAINS}
            r = old.get("/dossiers", token, params={"limit": 200, "offset": 0})
            before["/dossiers?limit=200&offset=0"] = (r.status_code, r.json())
        export = old.get("/_test/export").json()
        new.reset(fixture())
        mock.reset(0)
        r = new.post("/_test/import", json=export)
        bad = [] if r.status_code == 204 else [f"import {r.status_code} {r.text[:300]}"]
        if mock.log():
            bad.append("import made provider calls")
        check(f"stage-{stage} export imports", bad)
        if bad:
            continue
        bad, compared = [], 0
        for name, (status, body) in before.items():
            path, _, query = name.partition("?")
            params = dict(x.split("=", 1) for x in query.split("&")) if query else None
            got = new.get(path, token, params=params)
            compared += 1
            old_fields = set(body.get("fields", {})) if isinstance(body, dict) else set()
            now = without_stage4(got.json(), old_fields) if got.status_code == 200 else got.json()
            if stage < 3 and path.startswith("/dossiers/"):
                # earlier services answer fewer keys: compare the ones they gave
                for f, v in body.get("fields", {}).items():
                    shown = now.get("fields", {}).get(f, {})
                    for k in ("value", "status", "citations"):
                        if k in v and shown.get(k) != v[k]:
                            bad.append(f"{name} {f}.{k}: {str(v[k])[:100]} -> {str(shown.get(k))[:100]}")
                for k in ("dossier_id", "domain", "state", "spent_units", "researched_at"):
                    if now.get(k) != body.get(k):
                        bad.append(f"{name} {k}: {body.get(k)} -> {now.get(k)}")
            elif (got.status_code, now) != (status, body):
                bad.append(f"{name}: {status} {str(body)[:140]} -> {got.status_code} {str(now)[:140]}")
        print(f"     {compared} old answers compared")
        check(f"stage-{stage}: old answers unchanged after the upgrade", bad)
        bad = []
        for d in DOMAINS:
            body = new.dossier(token, d)
            if list(body["fields"]) != list(FIELDS4):
                bad.append(f"{d}: fields {list(body['fields'])}")
                continue
            inv = body["fields"]["investors"]
            if (inv["value"], inv["status"], inv["candidates"], inv["citations"], inv["origins"],
                    inv["corroborated"], inv["corroborated_since"]) != (None, "unknown", [], [], [], False, None):
                bad.append(f"{d}: imported investors {inv}")
            for f, v in body["fields"].items():
                for c in v["candidates"]:
                    if c.get("origin") != host_of(c["url"]):
                        bad.append(f"{d} {f}: imported origin {c.get('origin')} != host of {c['url']}")
            history = new.get(f"/dossiers/{d}/history", token).json()["fields"]
            if history.get("investors") != []:
                bad.append(f"{d}: investors history {history.get('investors')}")
            idem, answer = replays[d, 0]
            r = new.create(token, d, idem)
            if (r.status_code, r.json()) != (200, answer):
                bad.append(f"{d}: replay {r.status_code} {r.text[:120]}")
        check(f"stage-{stage}: investors unknown, origins are URL hosts, replays", bad)
        bad = []
        new.clock("2026-07-01T09:00:00+00:00")
        feed_before = new.get("/changes?limit=200", token).json()["changes"]
        for d in DOMAINS:
            mock.reset(0)
            assert new.refresh(token, d).status_code == 202
            body = new.settle(token, d, 120)
            inv = body["fields"]["investors"]
            entries = new.get(f"/dossiers/{d}/history", token).json()["fields"]["investors"]
            if inv["value"] is not None and [e["type"] for e in entries] != ["change"]:
                bad.append(f"{d}: first build with investors gave history {[e['type'] for e in entries]}")
        added = new.get("/changes?limit=200", token).json()["changes"][len(feed_before):]
        order = {f: i for i, f in enumerate(FIELDS4)}
        for d in DOMAINS:
            seqs = [(e["seq"], order[e["field"]]) for e in added if e["domain"] == d]
            if [o for _, o in sorted(seqs)] != sorted(o for _, o in seqs):
                bad.append(f"{d}: feed entries of one build out of field order")
        check(f"stage-{stage}: first stage-4 build adds investors as a change", bad)

    mock.reset(0)
    state = s3snapshot.take(new, new.login())
    export = new.get("/_test/export").json()
    other.reset(fixture())
    r = other.post("/_test/import", json=export)
    bad = [] if r.status_code == 204 else [f"{r.status_code} {r.text[:300]}"]
    if not bad:
        bad = s3snapshot.differences(state, s3snapshot.take(other, other.login()))
    check("stage-4 export -> import: every read answer unchanged", bad)
    mock.reset()
    for line in new.server_errors + other.server_errors:
        check("no 5xx", [line])
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
