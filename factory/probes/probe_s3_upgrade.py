"""Stage 3 upgrades: a stage-1 export, a stage-2 export, and the stage-3 round trip.

    python probe_s3_upgrade.py --source1 URL --source2 URL --service S3 --service2 S3B [--mock URL]

READING R4: for a stage-2 import, history is one `initial` per field with a value, learned_at
the researched_at; its true_from comes from the last imported ready build's dates.
"""
import sys

import s3snapshot
from common import Mock, Service, args_parser, fixture, key
from stage3 import FIELDS3, Corpus3, Model, dossier_problems, instant, values_problems

T0, T1, TF, T2 = ("2026-03-01T09:00:00+00:00", "2026-04-01T09:00:00+00:00",
                  "2026-04-15T09:00:00+00:00", "2026-06-01T09:00:00+00:00")
DOMAINS = ["ashgrove-solar.test", "mosaic-freight.test", "quillmate.test", "ostrava-mobility.test",
           "ferncliff-foods.test", "pemberton-analytics.test"]
METHODS = ["search", "extract", "research"]


def main():
    p = args_parser(__doc__)
    p.add_argument("--source1", required=True, help="a running stage-1 service")
    p.add_argument("--source2", required=True, help="a running stage-2 service")
    a = p.parse_args()
    corpus = Corpus3(a.corpus)
    mock = Mock(a.mock, a.token)
    new, other = Service(a.service, timeout=20), Service(a.service2, timeout=20)
    failed = []

    def check(name, bad):
        print(("FAIL " if bad else "PASS ") + name, flush=True)
        for line in list(dict.fromkeys(bad))[:10]:
            print(f"     {line[:420]}")
        if bad:
            failed.append(name)

    def run(source, token, domain, first, fail=False, epoch=0):
        mock.reset(epoch)
        if fail:
            for provider in ("nimble", "tavily"):
                mock.fault(provider, METHODS, "error")
        before = 0 if first else source.dossier(token, domain)["spent_units"]
        idem = key()
        r = source.create(token, domain, idem) if first else source.refresh(token, domain, idem)
        assert r.status_code == 202, f"{domain} {r.status_code} {r.text[:200]}"
        body = source.settle(token, domain, 120)
        return body, body["spent_units"] - before, (idem, r.json())

    def importing(export, token):
        mock.reset()
        r = new.post("/_test/import", json=export)
        bad = [] if r.status_code == 204 else [f"import {r.status_code} {r.text[:300]}"]
        if mock.log():
            bad.append("import made provider calls")
        if not bad and new.get("/dossiers", token).status_code != 200:
            bad.append("token did not survive")
        return bad

    # ---- from stage 1 -----------------------------------------------------------------
    old = Service(a.source1, timeout=20)
    old.reset(fixture())
    token = old.login()
    old.clock(T0)
    exported, replays = {}, {}
    for d in DOMAINS:
        exported[d], _, replays[d] = run(old, token, d, True)
    run(old, token, "never-built.test", True, fail=True)
    export = old.get("/_test/export").json()
    new.reset(fixture())
    bad = importing(export, token)
    check("stage-1 export imports", bad)
    if not bad:
        bad = []
        for d in DOMAINS:
            body = new.dossier(token, d)
            was = exported[d]
            if list(body["fields"]) != list(FIELDS3) or body["spent_units"] != was["spent_units"] \
                    or body["dossier_id"] != was["dossier_id"] or body["researched_at"] != was["researched_at"]:
                bad.append(f"{d}: shape or identity")
                continue
            exec_ = body["fields"]["executives"]
            if (exec_["value"], exec_["status"], exec_["candidates"], exec_["citations"],
                    exec_["true_from"], exec_["learned_at"]) != (None, "unknown", [], [], None, None):
                bad.append(f"{d}: executives not unknown {exec_}")
            history = new.get(f"/dossiers/{d}/history", token).json()["fields"]
            for f in FIELDS3:
                field, entries = body["fields"][f], history[f]
                known = field["value"] is not None
                if f != "executives" and field["value"] != was["fields"][f]["value"]:
                    bad.append(f"{d} {f}: value changed on import")
                for c in field["candidates"]:
                    if c["true_from"] is not None or instant(c["learned_at"]) != instant(c["retrieved_at"]):
                        bad.append(f"{d} {f}: imported candidate times {c['true_from']} {c['learned_at']}")
                if field["true_from"] is not None or (field["learned_at"] is None) == known \
                        or (known and instant(field["learned_at"]) != instant(was["researched_at"])):
                    bad.append(f"{d} {f}: field times {field['true_from']} {field['learned_at']}")
                want = [("initial", str(field["value"]), None, instant(was["researched_at"]))] if known else []
                got = [(e["type"], str(e["value"]), e["true_from"], instant(e["learned_at"])) for e in entries]
                if got != want:
                    bad.append(f"{d} {f}: history {got} want {want}")
            at = new.get(f"/dossiers/{d}", token, params={"as_of": was["researched_at"]})
            if at.status_code != 200 or {f: v["value"] for f, v in at.json()["fields"].items()} != \
                    {f: v["value"] for f, v in body["fields"].items()}:
                bad.append(f"{d}: as_of at researched_at {at.status_code}")
            if new.get(f"/dossiers/{d}", token, params={"as_of": "2026-03-01T08:59:59+00:00"}).status_code != 404:
                bad.append(f"{d}: as_of before the import's build is not 404")
            vals = new.get(f"/dossiers/{d}/values", token, params={"true_at": "2026-03-01"})
            if vals.status_code != 200 or any(v["value"] is not None for v in vals.json()["fields"].values()):
                bad.append(f"{d}: undated imported versions must hold on no date: {vals.status_code}")
            idem, answer = replays[d]
            r = new.create(token, d, idem)
            if (r.status_code, r.json()) != (202, answer):
                bad.append(f"{d}: replay {r.status_code}")
        if new.get("/changes", token).json() != {"changes": [], "has_more": False}:
            bad.append("feed not empty after import")
        r = new.get("/dossiers/never-built.test", token, params={"as_of": "2099-01-01T00:00:00Z"})
        if r.status_code != 404:
            bad.append(f"dossier with null researched_at: as_of {r.status_code}")
        check("stage-1 import: history, times, as_of, /values, executives, feed, replays", bad)
        bad = []
        new.clock(T2)
        feed_want = []
        for d in DOMAINS:
            was = new.dossier(token, d)
            body, _, _ = run(new, token, d, False, epoch=1)
            for f in FIELDS3:
                if body["fields"][f]["value"] != was["fields"][f]["value"]:
                    feed_want.append((d, f, "change", str(was["fields"][f]["value"]),
                                      str(body["fields"][f]["value"])))
            at = new.get(f"/dossiers/{d}", token, params={"as_of": T1}).json()
            if {f: v["value"] for f, v in at.get("fields", {}).items()} != \
                    {f: v["value"] for f, v in was["fields"].items()}:
                bad.append(f"{d}: as_of between import and the next build")
        feed = [(e["domain"], e["field"], e["type"], str(e["from"]), str(e["to"]))
                for e in new.get("/changes?limit=200", token).json()["changes"]]
        if feed != feed_want:
            bad.append(f"feed after the first build: {feed[:4]} want {feed_want[:4]} ({len(feed)}/{len(feed_want)})")
        check(f"first build after a stage-1 import compares with imported values ({len(feed_want)} changes)", bad)

    # ---- from stage 2 -----------------------------------------------------------------
    old = Service(a.source2, timeout=20)
    old.reset(fixture())
    token = old.login()
    model = Model()
    steps = [(T0, 0, False, True), (T1, 1, False, False), (TF, 1, True, False), (T2, 0, False, False)]
    for at, epoch, fail, first in steps:
        old.clock(at)
        for d in DOMAINS:
            _, spent, _ = run(old, token, d, first, fail=fail, epoch=epoch)
            model.add(d, at, spent, None if fail else corpus.versions(d, epoch))
    export = old.get("/_test/export").json()
    new.reset(fixture())
    bad = importing(export, token)
    check("stage-2 export imports", bad)
    if not bad:
        bad, held = [], []
        for d in DOMAINS:
            for stamp in ("2026-02-01T00:00:00Z", T0, "2026-03-15T00:00:00Z", T1, TF, T2):
                want = model.as_of(d, stamp)
                r = new.get(f"/dossiers/{d}", token, params={"as_of": stamp})
                if want is None or r.status_code != 200:
                    if (want is None) != (r.status_code == 404):
                        bad.append(f"{d} as_of={stamp}: {r.status_code}")
                    continue
                build, spent = want
                body = r.json()
                # executives did not exist in stage 2: unknown in every kept build
                if body["fields"]["executives"]["value"] is not None:
                    bad.append(f"{d} as_of={stamp}: executives known in a stage-2 build")
                blank = {"value": None, "status": "unknown", "true_from": None, "learned_at": None,
                         "candidates": [], "citing": []}
                for problem in dossier_problems(body, dict(build, fields=dict(build["fields"], executives=blank)),
                                                spent, f"{d} as_of={stamp}: "):
                    # field-level learned_at/true_from "from that history" is open to ruling
                    (held if any(f".{m} " in problem for m in ("learned_at",)) else bad).append(problem)
            history = new.get(f"/dossiers/{d}/history", token).json()["fields"]
            current = model.current(d)["fields"]
            for f in FIELDS3[:-1]:
                want = [("initial", str(current[f]["value"]), instant(T2))] if current[f]["value"] is not None else []
                got = [(e["type"], str(e["value"]), instant(e["learned_at"])) for e in history[f]]
                if got != want:
                    bad.append(f"{d} {f}: history {got} want {want}")
            if history["executives"]:
                bad.append(f"{d}: executives history after a stage-2 import")
            for as_of in (T0, T1, T2):
                for day in model.true_at_dates(d):
                    expected = model.values(d, day, as_of)
                    expected["executives"] = {"value": None, "true_from": None, "citing": []}
                    r = new.get(f"/dossiers/{d}/values", token, params={"true_at": day, "as_of": as_of})
                    bad += (values_problems(r.json(), expected, d, day, as_of) if r.status_code == 200
                            else [f"{d} values {day} {as_of}: {r.status_code}"])
        if new.get("/changes", token).json() != {"changes": [], "has_more": False}:
            bad.append("feed not empty after import")
        check("stage-2 import: every kept build answers as_of and /values", bad)
        if held:
            print(f"     held for a ruling (field learned_at in as_of): {len(held)}; e.g. {held[0][:300]}")

    # ---- stage-3 round trip -------------------------------------------------------------
    mock.reset(0)
    new.reset(fixture())
    token = new.login()
    for at, epoch, fail, first in steps:
        new.clock(at)
        for d in DOMAINS:
            run(new, token, d, first, fail=fail, epoch=epoch)
    run(new, token, "never-built.test", True, fail=True)
    before = s3snapshot.take(new, token)
    export = new.get("/_test/export").json()
    other.reset(fixture())
    r = other.post("/_test/import", json=export)
    bad = [] if r.status_code == 204 else [f"import {r.status_code} {r.text[:300]}"]
    if not bad:
        bad = s3snapshot.differences(before, s3snapshot.take(other, token))
        if other.get("/_test/export").json() != export:
            bad.append("re-export differs from the export")
    print(f"     {len(before)} read answers compared")
    check("stage-3 export -> import: history, feed, as_of and /values unchanged", bad)
    broken = [dict(export, track="other"), dict(export, state={"users": "x"}), {"track": "dossier"}]
    bad = []
    snapshot = s3snapshot.take(other, token)
    for body in broken:
        r = other.post("/_test/import", json=body)
        if r.status_code != 422:
            bad.append(f"invalid import {r.status_code}")
    bad += s3snapshot.differences(snapshot, s3snapshot.take(other, token))
    check("invalid imports change nothing", bad)
    mock.reset()
    for line in new.server_errors + other.server_errors:
        check("no 5xx", [line])
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
