"""Stage-1 export -> stage-2 import at the API (S2-113..125 with producer ruling B-01: a
stage-1 field imports as one candidate per cited URL, kind and published_at null), and the
stage-2 export/import round trip.

    python probe_upgrade_api.py --source STAGE1_URL --service STAGE2_URL --service2 STAGE2_URL_B
"""
import copy
import sys

from appendixa import FIELDS, Corpus
from common import PASSWORD, Mock, Service, args_parser, fixture, key
from stage2 import rank_key, trimmed

MEMBERS = {"value", "url", "excerpt", "provider", "kind", "published_at", "retrieved_at", "selected"}


def follow_rule(ok, label, field):
    cands = field.get("candidates")
    ok(isinstance(cands, list), f"{label}: no candidates list")
    cands = cands or []
    ok(all(set(c) == MEMBERS for c in cands), f"{label}: candidate members {[sorted(c) for c in cands][:1]}")
    if not cands:
        ok(field["status"] == "unknown" and field["value"] is None and field["citations"] == [], f"{label}: empty field {field}")
        return
    ok(cands == sorted(cands, key=rank_key), f"{label}: not in rank order")
    ok([c["selected"] for c in cands] == [True] + [False] * (len(cands) - 1), f"{label}: selected flags")
    ok(field["value"] == cands[0]["value"], f"{label}: value is not the selected candidate's")
    ok(field["status"] == ("contested" if len({trimmed(c['value']) for c in cands}) > 1 else "known"), f"{label}: status {field['status']}")
    ok(field["citations"] == [{k: c[k] for k in ("url", "excerpt", "provider")} for c in cands
                              if trimmed(c["value"]) == trimmed(field["value"])], f"{label}: citations")


def snapshot(svc, token):
    listing = svc.get("/dossiers?limit=200", token).json()
    return listing, {d["domain"]: svc.dossier(token, d["domain"]) for d in listing["dossiers"]}


def main():
    p = args_parser(__doc__)
    p.add_argument("--source", required=True)
    a = p.parse_args()
    old, new, other = Service(a.source, 15), Service(a.service, 15), Service(a.service2, 15)
    mock, corpus = Mock(a.mock, a.token), Corpus(a.corpus)
    bad = []

    def ok(cond, what):
        if not cond:
            bad.append(what)

    mock.reset()
    old.reset(fixture())
    token = old.login()
    zed = old.post("/auth/signup", json={"email": "zed@example.com", "password": "zed-secret-pw", "display_name": "Zed"}).json()
    k1, k2, kbad = key(), key(), key()
    r1 = old.create(token, "windrush-bakery.test", k1)
    old.settle(token, "windrush-bakery.test")
    r2 = old.refresh(token, "windrush-bakery.test", k2)
    old.settle(token, "windrush-bakery.test")
    for d in sorted(corpus.companies):
        old.create(token, d)
        old.settle(token, d)
    for prov in ("nimble", "tavily"):
        mock.fault(prov, ["search", "extract", "research"], "error")
    old.create(token, "all-failed.test")
    old.settle(token, "all-failed.test")
    old.create(token, "bad", kbad)
    mock.reset()
    for prov in ("nimble", "tavily"):
        mock.fault(prov, ["search"], "delay", 3)
    old.create(token, "mid-build.test")
    export = old.get("/_test/export")
    old_listing, old_bodies = snapshot(old, token)
    old.settle(token, "mid-build.test")
    mock.reset()

    new.reset({"now": "2027-01-01T00:00:00+00:00", "users": []})
    r = new.post("/_test/import", content=export.content, headers={"Content-Type": "application/json"})
    ok(r.status_code == 204, f"import of the stage-1 export: {r.status_code} {r.text[:300]}")
    if r.status_code != 204:
        print("FAIL", bad[-1])
        sys.exit(1)
    ok(mock.log() == [], "import made provider calls")
    listing, bodies = snapshot(new, token)
    ok([d["domain"] for d in listing["dossiers"]] == [d["domain"] for d in old_listing["dossiers"]], "list differs")
    candidates = 0
    for domain, before in old_bodies.items():
        after = bodies[domain]
        for name in ("dossier_id", "domain", "researched_at", "spent_units"):
            if domain != "mid-build.test":
                ok(after[name] == before[name], f"{domain} {name}: {before[name]} -> {after[name]}")
        want_state = "failed" if domain == "mid-build.test" else before["state"]
        ok(after["state"] == want_state, f"{domain} state {after['state']} expected {want_state}")
        for f in FIELDS:
            src, got = before["fields"][f], after["fields"][f]
            follow_rule(ok, f"{domain} {f}", got)
            cands = got.get("candidates") or []
            candidates += len(cands)
            want = {}
            for c in src["citations"]:
                want.setdefault(c["url"], c)
            ok(sorted(c["url"] for c in cands) == sorted(want), f"{domain} {f}: candidate urls {[c['url'] for c in cands]} vs cited {sorted(want)}")
            for c in cands:
                ref = want.get(c["url"], {})
                ok((c["value"], c["excerpt"], c["provider"]) == (src["value"], ref.get("excerpt"), ref.get("provider")), f"{domain} {f}: candidate differs from the export {c}")
                ok(c["kind"] is None and c["published_at"] is None, f"{domain} {f}: kind/published_at not null {c['kind']} {c['published_at']}")
                ok(c["retrieved_at"] == after["researched_at"], f"{domain} {f}: retrieved_at")
        rows = {d["domain"]: d for d in listing["dossiers"]}
        ok(rows[domain]["legal_name"] == after["fields"]["legal_name"]["value"], f"{domain} list legal_name")
    ok(new.get("/dossiers", zed["token"]).status_code == 200, "signup token lost")
    r = new.post("/auth/login", json={"email": "zed@example.com", "password": "zed-secret-pw"})
    ok(r.status_code == 200 and r.json()["user_id"] == zed["user_id"], "login after import")
    for path, k, original, body in (("/dossiers", k1, r1, {"domain": "windrush-bakery.test"}),
                                    ("/dossiers/windrush-bakery.test/refresh", k2, r2, None)):
        r = new.req("POST", path, token, idem=k, json=body)
        ok(r.status_code == 200 and r.json() == original.json(), f"replay {path}: {r.status_code} {r.text[:150]}")
    ok(mock.log() == [], "replays made provider calls")
    ok(new.create(token, "fresh-after-import.test", kbad).status_code == 202, "failed-request key not reusable")
    new.settle(token, "fresh-after-import.test")
    # stage-2 round trip of the imported state plus a new build
    new.refresh(token, "mosaic-freight.test")
    new.settle(token, "mosaic-freight.test")
    state = snapshot(new, token)
    doc = new.get("/_test/export").json()
    mock.reset()
    other.reset()
    for _ in range(2):
        r = other.post("/_test/import", json=doc)
        ok(r.status_code == 204, f"stage-2 round trip import {r.status_code} {r.text[:200]}")
    ok(snapshot(other, token) == state, "stage-2 export/import changed dossiers or candidates")
    ok(other.get("/_test/export").json() == doc, "re-export differs from the imported document")
    ok(mock.log() == [], "stage-2 import made provider calls")
    # synthetic stage-1 shapes
    base = export.json()
    index = next(i for i, d in enumerate(base["state"]["dossiers"]) if d["domain"] == "windrush-bakery.test")
    raw = base["state"]["dossiers"][index]["fields"]["legal_name"]
    one = raw["citations"][0]
    multi = copy.deepcopy(base)
    multi["state"]["dossiers"][index]["fields"]["legal_name"]["citations"] = [
        {**one, "url": "https://zz.test/b"}, {**one, "url": "https://aa.test/a"}, {**one, "url": "https://aa.test/a", "excerpt": "second"}]
    r = new.post("/_test/import", json=multi)
    ok(r.status_code == 204, f"multi-citation stage-1 shape {r.status_code} {r.text[:200]}")
    got = new.dossier(token, "windrush-bakery.test")["fields"]["legal_name"]
    ok([c["url"] for c in got["candidates"]] == ["https://aa.test/a", "https://zz.test/b"], f"one candidate per url, by url: {[c['url'] for c in got['candidates']]}")
    follow_rule(ok, "synthetic multi", got)
    good = snapshot(new, token)
    for label, change in (("no citations", {"citations": []}), ("value null", {"value": None}),
                          ("value wrong type", {"value": 5}), ("bad provider", {"citations": [{**one, "provider": "bing"}]}),
                          ("citations not a list", {"citations": "x"})):
        broken = copy.deepcopy(base)
        broken["state"]["dossiers"][index]["fields"]["legal_name"].update(change)
        r = new.post("/_test/import", json=broken)
        ok(r.status_code == 422, f"invalid stage-1 shape ({label}): {r.status_code}")
    ok(snapshot(new, token) == good, "an invalid import changed state")
    for svc in (new, other):
        bad.extend("5xx " + line for line in svc.server_errors)
    print(f"{'FAIL' if bad else 'PASS'} stage-1 -> stage-2 upgrade and stage-2 round trip: {len(old_bodies)} "
          f"dossiers imported, {candidates} imported candidates, problems {len(bad)}")
    for line in list(dict.fromkeys(bad))[:20]:
        print("    ", line[:400])
    sys.exit(1 if bad else 0)


if __name__ == "__main__":
    main()
