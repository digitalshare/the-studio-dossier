"""C-14 at the API (S4-096, S4-089): lone surrogates in an import.

    python probe_s4_c14.py [--service URL] [--mock URL]

A surrogate in a string the journal keys on (token, token's user_id, user id, batch id) is
422 validation_failed and changes nothing; the service's own export holding one in a display
name or email (reached through signup) imports with 204. No answer is a 5xx and a later
write still works.
"""
import json
import sys
import time

from common import PASSWORD, Mock, Service, args_parser, fixture, key


def main():
    a = args_parser(__doc__).parse_args()
    svc, mock = Service(a.service, timeout=15), Mock(a.mock, a.token)
    mock.reset()
    svc.reset(fixture())
    token = svc.login()
    r = svc.post("/batches", token, idem=key(),
                 json={"domains": ["quillmate.test"], "budget_units": 600})
    assert r.status_code == 202, r.text
    bid = r.json()["batch_id"]
    while svc.get(f"/batches/{bid}", token).json()["state"] == "running":
        time.sleep(0.1)
    failed = []

    def check(name, ok, detail=""):
        print(("PASS " if ok else "FAIL ") + name + (f"  [{detail}]" if detail else ""))
        if not ok:
            failed.append(name)

    def send(body):
        return svc.post("/_test/import", content=json.dumps(body),
                        headers={"Content-Type": "application/json"})

    export = svc.get("/_test/export").json()

    def damaged(where, value):
        b = json.loads(json.dumps(export))
        node = b["state"]
        for part in where[:-1]:
            node = node[part]
        node[where[-1]] = value
        return b

    for name, where in (("tokens[0].token", ["tokens", 0, "token"]),
                        ("tokens[0].user_id", ["tokens", 0, "user_id"]),
                        ("users[0].id", ["users", 0, "id"]),
                        ("batches[0].id", ["batches", 0, "id"])):
        for value in ("\ud800", "x\udfff"):
            r = send(damaged(where, value))
            after = svc.get("/_test/export").json()
            code = r.json().get("error", {}) if r.content else {}
            code = code.get("code") if isinstance(code, dict) else code
            check(f"{name}={value!r} is 422 and changes nothing",
                  r.status_code == 422 and after == export,
                  f"{r.status_code} {code} unchanged={after == export}")
    check("old token still works", svc.get("/dossiers", token).status_code == 200)
    r = svc.post("/auth/signup", content=json.dumps(
        {"email": "s\ud800@example.com", "password": PASSWORD, "display_name": "Sur \ud800"}),
        headers={"Content-Type": "application/json"})
    print(f"signup with surrogates: {r.status_code} {r.text[:120]}")
    r = svc.post("/auth/signup", content=json.dumps(
        {"email": "plain@example.com", "password": PASSWORD, "display_name": "Sur \ud800"}),
        headers={"Content-Type": "application/json"})
    print(f"signup with surrogate display_name only: {r.status_code}")
    own = svc.get("/_test/export")
    check("own export holds the surrogate", "\\ud800" in own.text.lower())
    r = svc.post("/_test/import", content=own.content, headers={"Content-Type": "application/json"})
    check("own export with a surrogate display_name imports 204", r.status_code == 204,
          f"{r.status_code} {r.text[:150]}")
    check("re-export equals it", svc.get("/_test/export").json() == own.json())
    b = own.json()
    b["state"]["users"][0]["email"] = "ada\ud800@example.com"
    r = send(b)
    check("surrogate in an email imports 204", r.status_code == 204, f"{r.status_code} {r.text[:150]}")
    r = send(export)
    check("a later write works", r.status_code == 204 and svc.create(token, "mosaic-freight.test").status_code == 202)
    check("no 5xx", not svc.server_errors, str(svc.server_errors[:3]))
    sys.exit(1 if failed else 0)


if __name__ == "__main__":
    main()
