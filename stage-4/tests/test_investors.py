"""Stage 4: investors (extraction, membership, value, history) and corroboration of every
field across builds."""
from __future__ import annotations

import pytest

from dossier.research import Candidate
from dossier.research.selection import investors_view
from dossier.research.support import Company, investor_names

from test_api import ACME, NOW
from test_timeline import T1, T2, T3, build, get, run

COMPANY = Company(ACME)


@pytest.mark.parametrize("excerpt,names", [
    ("Acme Robotics raised $40M in a round led by General Atlantic.", ("General Atlantic",)),
    ("Acme Robotics is led by Dana Ruiz.", ()),                      # no amount, no ending
    ("Investors Northwind Ventures and Bluebird Capital backed Acme Robotics.",
     ("Northwind Ventures", "Bluebird Capital")),                     # every name, as written
    ("Acme Robotics is backed by The Northwind Fund.", ("The Northwind Fund",)),
    ("Acme Robotics investors include Ventures.", ()),                # one word is not a name
    ("Acme Robotics investors include Northwind Group.", ()),         # other ending
    ("Acme Robotics raised $40M from investors led by the Hale Group.", ()),  # not a run
    ("Acme Robotics plans to add investors such as Bluebird Capital.", ()),  # negating
    ("Northwind Ventures participated in the round.", ()),           # no company
    ("Acme Robotics Ventures is an investor in acme-robotics.test.", ()),  # name taken out
    ("Northwind Ventures is an investor in acme-robotics.test.", ("Northwind Ventures",)),
])
def test_investor_names(excerpt, names):
    assert investor_names(excerpt, COMPANY) == names


def inv(name, url, kind="news", origin=None, true_from=None):
    return Candidate(name, url, f"{name} is an investor in Acme Robotics.", "nimble", kind, None,
                     true_from, None, origin or url.split("/")[2])


def test_membership_value_and_citations():
    shown = investors_view([
        inv("Zeta Capital", "https://a.test/1"),                       # one news page: not
        inv("Bluebird Capital", "https://x.test/1"),
        inv("Bluebird Capital", "https://x.test/2"),                   # same origin: not
        inv("Northwind Ventures", "https://acme-robotics.test/a", kind="own", true_from="2024-05-02"),
        inv("Alder Partners", "https://n1.test/a", true_from="2023-01-01"),
        inv("Alder Partners", "https://n2.test/b", true_from="2022-06-01"),  # two origins
        inv("Look Equity", "https://getacme.test/a", kind="aggregator", origin=ACME),
    ])
    assert shown.status == "known" and shown.value == ["Alder Partners", "Northwind Ventures"]
    assert {c.value for c in shown.selected} == {"Alder Partners", "Northwind Ventures"}
    assert [c.value for c in shown.citations] == ["Alder Partners", "Alder Partners",
                                                  "Northwind Ventures"]
    assert shown.true_from == "2024-05-02"  # the latest member's (Alder's is its earliest)
    assert shown.origins == ["acme-robotics.test", "n1.test", "n2.test"]
    assert not shown.corroborated            # Northwind has one origin
    nothing = investors_view([inv("Zeta Capital", "https://a.test/1")])
    assert (nothing.status, nothing.value, nothing.citations, nothing.origins) == (
        "unknown", None, (), [])
    assert len(nothing.candidates) == 1 and not nothing.corroborated


def own(name, url="https://acme-robotics.test/about", true_from=None):
    return inv(name, url, kind="own", true_from=true_from)


def test_investors_history_is_typed_by_name_and_numbered_last_in_the_feed():
    async def t(api):
        await build(api, {"investors": (own("Bluebird Capital", true_from="2024-01-01"),)},
                    refresh=False)
        await build(api, {"ceo": (Candidate("Ann Lee", "https://acme-robotics.test/t",
                                            "Ann Lee is the CEO of Acme Robotics.", "nimble",
                                            "own", None, None, None, ACME),),
                          "investors": (own("Bluebird Capital", true_from="2024-01-01"),
                                        own("Alder Partners", "https://acme-robotics.test/i",
                                            true_from="2023-01-01"))}, at=T1)
        await build(api, {"investors": (own("Bluebird Capital", true_from="2024-01-01"),
                                        own("Alder Partners", "https://acme-robotics.test/i",
                                            true_from="2023-01-01"),
                                        own("Cedar Ventures", "https://acme-robotics.test/j",
                                            true_from="2025-01-01"))}, at=T2)
        await build(api, {"investors": (own("Bluebird Capital", true_from="2024-01-01"),)},
                    at=T3)
        h = (await get(api, f"/dossiers/{ACME}/history")).json()["fields"]
        assert list(h)[-1] == "investors"
        # added Alder dated before the earlier value: correction; Cedar later: change; a
        # removal never counts as a correction (H-06)
        assert [e["type"] for e in h["investors"]] == ["initial", "correction", "change", "change"]
        feed = (await get(api, "/changes")).json()["changes"]
        assert [e["field"] for e in feed if e["learned_at"] == T1] == ["ceo", "investors"]
    run(t)


def ceo(name, url, kind="own"):
    return Candidate(name, url, f"{name} is the CEO of Acme Robotics.", "nimble", kind, None,
                     None, None, url.split("/")[2])


async def field(api, name="ceo"):
    return (await get(api, f"/dossiers/{ACME}")).json()["fields"][name]


def test_standing_origins_outlast_the_build_that_gathered_them():
    async def t(api):
        await build(api, {"ceo": (ceo("Dana Ruiz", "https://acme-robotics.test/a"),)},
                    refresh=False)
        f = await field(api)
        assert (f["origins"], f["corroborated"], f["corroborated_since"]) == (
            ["acme-robotics.test"], False, None)
        await build(api, {"ceo": (ceo("Dana Ruiz", "https://wire.test/b", kind="news"),)}, at=T1)
        f = await field(api)  # A in the first build, only B now: two standing origins
        assert (f["origins"], f["corroborated"], f["corroborated_since"]) == (
            ["wire.test"], False, T1)
        await build(api, {"ceo": (ceo("Sam Ortiz", "https://acme-robotics.test/a"),
                                  ceo("Sam Ortiz", "https://wire.test/c", kind="news"))}, at=T2)
        f = await field(api)  # a new value starts with none of the old one's
        assert (f["corroborated"], f["corroborated_since"]) == (True, T2)
        await build(api, {"ceo": (ceo("Dana Ruiz", "https://acme-robotics.test/a"),)}, at=T3)
        f = await field(api)  # A again: only what it gathered since it returned counts
        assert (f["corroborated"], f["corroborated_since"]) == (False, None)
        old = (await get(api, f"/dossiers/{ACME}?as_of={T1.replace('+', '%2B')}")).json()
        assert old["fields"]["ceo"]["corroborated_since"] == T1  # as_of: no later build
        first = (await get(api, f"/dossiers/{ACME}?as_of={NOW.replace('+', '%2B')}")).json()
        assert first["fields"]["ceo"]["corroborated_since"] is None
    run(t)


def test_members_stand_on_their_own_and_the_latest_qualifier_counts():
    async def t(api):
        a1, a2 = own("Alder Partners"), inv("Alder Partners", "https://wire.test/a")
        b1, b2 = own("Bluebird Capital", "https://acme-robotics.test/i"), \
            inv("Bluebird Capital", "https://news.test/b")
        await build(api, {"investors": (a1, a2)}, refresh=False)
        f = await field(api, "investors")
        assert (f["value"], f["corroborated"], f["corroborated_since"]) == (
            ["Alder Partners"], True, NOW)
        await build(api, {"investors": (a1, b1)}, at=T1)  # Bluebird joins with one origin
        f = await field(api, "investors")
        assert (f["corroborated"], f["corroborated_since"]) == (False, None)
        await build(api, {"investors": (a1, b1, b2)}, at=T2)
        f = await field(api, "investors")  # Alder qualified at NOW, Bluebird at T2 (H-05);
        assert (f["corroborated"], f["corroborated_since"]) == (False, T2)  # Alder: 1 now
        await build(api, {"investors": (a1,)}, at=T3)  # Bluebird leaves: back to Alder's
        f = await field(api, "investors")
        assert (f["value"], f["corroborated"], f["corroborated_since"]) == (
            ["Alder Partners"], False, NOW)
    run(t)


def test_values_decide_membership_from_the_candidates_at_true_at():
    async def t(api):
        early = inv("Alder Partners", "https://n1.test/a", true_from="2023-01-01")
        late = inv("Alder Partners", "https://n2.test/b", true_from="2024-01-01")
        await build(api, {"investors": (early, late)}, refresh=False)
        v = lambda d: get(api, f"/dossiers/{ACME}/values?true_at={d}")  # noqa: E731
        before = (await v("2023-06-01")).json()["fields"]["investors"]
        after = (await v("2024-06-01")).json()["fields"]["investors"]
        assert before == {"value": None, "true_from": None, "citations": []}
        assert after["value"] == ["Alder Partners"] and after["true_from"] == "2023-01-01"
    run(t)


def stage3_shape(exported):
    """Our export as the stage-3 service wrote it: no stage-4 mark, batches, investors or
    origins."""
    state = exported["state"]
    for key in ("stage", "batches", "next_batch_seq"):
        state.pop(key, None)
    for d in state["dossiers"]:
        d["history"].pop("investors", None)
        for fields in [d["fields"], *(b["fields"] for b in d["builds"])]:
            fields.pop("investors", None)
            for f in fields.values():
                for c in f["candidates"]:
                    c.pop("origin", None)
    return exported


def test_a_stage3_export_upgrades_with_no_investors_and_host_origins():
    async def t(api):
        await build(api, {"ceo": (ceo("Dana Ruiz", "https://wire.test/b", kind="news"),)},
                    refresh=False)
        exported = stage3_shape((await get(api, "/_test/export")).json())
        assert (await api.http.post("/_test/import", json=exported)).status_code == 204
        g = (await get(api, f"/dossiers/{ACME}")).json()["fields"]
        assert g["investors"]["status"] == "unknown" and g["investors"]["candidates"] == []
        assert [c["origin"] for c in g["ceo"]["candidates"]] == ["wire.test"]  # URL host
        h = (await get(api, f"/dossiers/{ACME}/history")).json()["fields"]
        assert h["investors"] == []
        await build(api, {"investors": (own("Bluebird Capital"),)}, at=T1)
        h = (await get(api, f"/dossiers/{ACME}/history")).json()["fields"]
        assert [e["type"] for e in h["investors"]] == ["change"]  # it had been ready
    run(t)
