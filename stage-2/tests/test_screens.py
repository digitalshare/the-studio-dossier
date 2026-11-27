"""The browser routes: the HTML shell, its static files and Accept negotiation (B-13)."""
from __future__ import annotations

import pytest

from tests.test_api import ACME, run

HTML = "text/html,application/xhtml+xml,application/xml;q=0.9,*/*;q=0.8"


@pytest.mark.parametrize("path", ["/", "/login", "/signup", "/contested",
                                  f"/dossiers/{ACME}/evidence", "/dossiers/nobody.test/evidence"])
def test_browser_routes_serve_the_shell_without_sign_in(path):
    async def t(api):
        r = await api.http.get(path, headers={"Accept": HTML})
        assert r.status_code == 200
        assert r.headers["content-type"].startswith("text/html")
        assert 'id="app"' in r.text and "/static/app.js" in r.text
    run(t)


def test_dossier_path_negotiates_on_accept():
    async def t(api):
        await api.create(ACME)
        await api.settle()
        for accept in (HTML, "text/html", "TEXT/HTML; q=0.5"):
            r = await api.http.get(f"/dossiers/{ACME}", headers={"Accept": accept})
            assert r.status_code == 200 and r.headers["content-type"].startswith("text/html")
        for accept in (None, "application/json", "*/*", "text/html;q=0", "text/plain"):
            headers = api.auth() if accept is None else {**api.auth(), "Accept": accept}
            r = await api.http.get(f"/dossiers/{ACME}", headers=headers)
            assert r.status_code == 200 and r.json()["domain"] == ACME
        r = await api.http.get(f"/dossiers/{ACME}", headers={"Accept": "application/json"})
        assert r.status_code == 401
    run(t)


def test_static_files_are_served():
    async def t(api):
        for name, kind in (("app.js", "javascript"), ("styles.css", "text/css"),
                           ("views/dossier.js", "javascript")):
            r = await api.http.get(f"/static/{name}")
            assert r.status_code == 200 and kind in r.headers["content-type"], name
        assert (await api.http.get("/static/missing.js")).status_code == 404
    run(t)
