"""Every read answer a stage-3 service gives, for before/after comparisons."""
from __future__ import annotations

from datetime import date, timedelta


def take(svc, token) -> dict:
    """{request: (status, body)} over the list, every dossier (plain, ?as_of= at every time
    its history names and around them, history, /values on every date) and the whole feed."""
    out = {}

    def get(path, **params):
        r = svc.get(path, token, params=params or None)
        name = path + ("?" + "&".join(f"{k}={v}" for k, v in params.items()) if params else "")
        out[name] = (r.status_code, r.json())
        return r

    domains, offset = [], 0
    while True:
        body = get("/dossiers", limit=200, offset=offset).json()
        domains += [d["domain"] for d in body.get("dossiers", [])]
        if not body.get("has_more"):
            break
        offset += 200
    since = 0
    while True:
        body = get("/changes", since=since, limit=200).json()
        if not body.get("has_more"):
            break
        since = body["changes"][-1]["seq"]
    stamps = {"2020-01-01T00:00:00+00:00", "2099-01-01T00:00:00+00:00"}
    for d in domains:
        current = get(f"/dossiers/{d}").json()
        history = get(f"/dossiers/{d}/history").json()
        for entries in history.get("fields", {}).values():
            stamps |= {e["learned_at"] for e in entries}
        if current.get("researched_at"):
            stamps.add(current["researched_at"])
    for d in domains:
        days = {"1900-01-01", "2999-12-31"}
        for stamp in sorted(stamps):
            body = get(f"/dossiers/{d}", as_of=stamp).json()
            for field in body.get("fields", {}).values():
                for c in field.get("candidates", []):
                    if c.get("true_from"):
                        day = date.fromisoformat(c["true_from"])
                        days |= {(day + timedelta(n)).isoformat() for n in (-1, 0)}
        for stamp in sorted(stamps):
            for day in sorted(days):
                get(f"/dossiers/{d}/values", true_at=day, as_of=stamp)
    return out


def differences(before: dict, after: dict) -> list:
    bad = [f"{k}: only before" for k in before if k not in after]
    bad += [f"{k}: only after" for k in after if k not in before]
    for k in before:
        if k in after and before[k] != after[k]:
            bad.append(f"{k}: {str(before[k])[:160]} -> {str(after[k])[:160]}")
    return bad
