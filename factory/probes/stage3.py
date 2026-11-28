"""The editor's reading of stage-3.md, written from the spec text only (no code shared with the
service): executives, the two times, history, the change feed, ?as_of= and /values.

`Corpus3` says what one ready build of an epoch should gather (evidence and support are
appendixa.py's and stage2.py's). `Model` replays a sequence of builds of any dossiers and
says what every stage-3 read should then answer.

Readings, confirmed by rulings (R1 = G-05b, R2 = G-01 as far as the corpus can say):
 R1 `correction` compares the new true_from with the true_from the field had just before the
    build, not with the one recorded in its last history entry.
 R2 A build gathers every evidence page of its epoch that names the company, with or
    without candidates (a page that never names it can hold no candidate).
 R3 Evidence pages for executives are the same as for the six fields (research-cited
    pages count through their browser text); research claims themselves never do.
"""
from __future__ import annotations

import re
from datetime import date, datetime, timedelta, timezone

from appendixa import (FIELDS, NEGATING, PHRASES, collapse, company_name, sentences,
                       supported_value, words, _cap_runs)
from stage2 import Corpus2, browser_text, kind_of, parse_published, rank_key, trimmed

TITLES = ("cfo", "coo", "cto")
TITLE_PHRASES = {"cfo": ["chief financial officer", "CFO"],
                 "coo": ["chief operating officer", "COO"],
                 "cto": ["chief technology officer", "CTO"]}
FIELDS3 = FIELDS + ("executives",)


def title_value(excerpt: str, title: str, domain: str):
    """A.4/A.5 as for `ceo`, with the title's own statement phrases."""
    text = collapse(excerpt)
    if len(sentences(text)) != 1:
        return None
    if not (words(domain).search(text) or words(company_name(domain)).search(text)):
        return None
    if not any(words(p).search(text) for p in TITLE_PHRASES[title]):
        return None
    if any(words(p).search(text) for p in NEGATING):
        return None
    masked = text
    for phrase in [company_name(domain)] + TITLE_PHRASES[title]:
        masked = words(phrase).sub(" | ", masked)
    found = {masked[r[0][0]:r[-1][1]] for r in _cap_runs(masked, (" ",)) if len(r) in (2, 3)}
    return found.pop() if len(found) == 1 else None


def read_routes(calls: list) -> dict:
    """{url: "kernel" or "nimble"}: the route of the last successful browser-text read."""
    out = {}
    for c in calls:
        if c["status"] != 200:
            continue
        if c["provider"] == "kernel" and c["method"] == "load":
            for url in c["urls"]:
                out[url] = "kernel"
        elif c["provider"] == "nimble" and c["method"] == "extract" and c["cost"] == 3 * len(c["urls"]):
            for item in c["served"]:
                out[item["url"]] = "nimble"
    return out


def routed(versions: dict, calls: list) -> dict:
    """`versions` with each candidate's provider taken from the route that read its page. A
    rejected kernel text followed by a render counts as the render (one text per URL, G-01)."""
    routes = read_routes(calls)
    return {u: {"true_from": v["true_from"],
                "candidates": [dict(c, provider=routes.get(u, "nimble")) for c in v["candidates"]]}
            for u, v in versions.items()}


def parse_day(text):
    if not isinstance(text, str) or not re.fullmatch(r"\d{4}-\d{2}-\d{2}", text):
        return None
    try:
        return date.fromisoformat(text).isoformat()
    except ValueError:
        return None


def true_from_of(page: dict):
    """The Effective line if valid, else the UTC date of published_at, else None."""
    day = parse_day(page.get("true_from"))
    if day:
        return day
    published = parse_published(page.get("published_at"))
    return published.astimezone(timezone.utc).date().isoformat() if published else None


def instant(stamp: str) -> datetime:
    return datetime.fromisoformat(stamp.upper().replace("Z", "+00:00"))


class Corpus3(Corpus2):
    def ever_named(self, domain):
        """URLs whose page names the company in any epoch."""
        patterns = (words(domain), words(company_name(domain)))
        return {p["url"] for c in self.companies.values() for p in c["pages"]
                if any(w.search(f"{p.get('title', '')} {p['text']}") for w in patterns)}

    def versions(self, domain, epoch=0):
        """{url: {"true_from", "candidates": [...]}}: what one ready build gathers (R2)."""
        out = {}
        for url, page in self.evidence_pages(domain, epoch).items():
            found = {}
            for sentence in sentences(browser_text(page)):
                if len(collapse(sentence)) > 500:
                    continue
                pairs = [(f, None, supported_value(sentence, f, domain)) for f in FIELDS]
                pairs += [("executives", t, title_value(sentence, t, domain)) for t in TITLES]
                for field, title, value in pairs:
                    if value is None:
                        continue
                    row = found.setdefault((field, title, value), {
                        "field": field, "title": title, "value": value, "url": url,
                        "kind": kind_of(page, domain), "published_at": page.get("published_at"),
                        "true_from": true_from_of(page), "sentences": []})
                    row["sentences"].append(collapse(sentence))
            if found or url in self.ever_named(domain):
                out[url] = {"true_from": true_from_of(page), "candidates": list(found.values())}
        return out


# ---- choosing a field from candidates --------------------------------------------------

def choose(field: str, candidates: list) -> dict:
    """{value, status, true_from, candidates (listing order, `selected` set), citing}"""
    empty = {"value": None, "status": "unknown", "true_from": None, "candidates": [], "citing": []}
    if not candidates:
        return empty
    if field != "executives":
        ranked = sorted(candidates, key=rank_key)
        top = ranked[0]
        status = "known" if len({trimmed(c["value"]) for c in ranked}) == 1 else "contested"
        return {"value": top["value"], "status": status, "true_from": top["true_from"],
                "candidates": [dict(c, selected=c is top) for c in ranked],
                "citing": [c for c in ranked if trimmed(c["value"]) == trimmed(top["value"])]}
    listed, value, citing, times, contested = [], [], [], [], False
    for title in TITLES:
        ranked = sorted((c for c in candidates if c["title"] == title), key=rank_key)
        if not ranked:
            continue
        top = ranked[0]
        listed += [dict(c, selected=c is top) for c in ranked]
        value.append({"title": title, "name": top["value"]})
        citing += [c for c in ranked if trimmed(c["value"]) == trimmed(top["value"])]
        times.append(top["true_from"])
        contested |= len({trimmed(c["value"]) for c in ranked}) > 1
    return {"value": value, "status": "contested" if contested else "known",
            "true_from": None if None in times else max(times),
            "candidates": listed, "citing": citing}


def entry_type(field: str, old: dict, new: dict) -> str:
    """`old` and `new` are the field's choose() results before and after the build (R1)."""
    def corrects(old_tf, new_tf):
        return old_tf is not None and new_tf is not None and new_tf <= old_tf

    if old["value"] is None or new["value"] is None:
        return "change"
    if field != "executives":
        return "correction" if corrects(old["true_from"], new["true_from"]) else "change"
    before = {m["title"]: m["name"] for m in old["value"]}
    after = {m["title"]: m["name"] for m in new["value"]}
    member_time = lambda side, title: next(c["true_from"] for c in side["candidates"]  # noqa: E731
                                           if c["title"] == title and c["selected"])
    for title in TITLES:
        if before.get(title) == after.get(title):
            continue
        if title not in before or title not in after:
            return "change"
        if not corrects(member_time(old, title), member_time(new, title)):
            return "change"
    return "correction"


def same_value(one, other) -> bool:
    return type(one) is type(other) and trimmed(one) == trimmed(other)


# ---- replaying builds -------------------------------------------------------------------

class Model:
    FIELDS = FIELDS3                       # stage4.Model4 overrides these four
    choose = staticmethod(choose)

    @staticmethod
    def entry_type(field, old, new):
        return entry_type(field, old, new)

    def after_build(self, dossier, build, fields):
        """Hook: derived keys that depend on the builds so far (stage 4)."""

    def __init__(self):
        self.dossiers = {}   # domain -> {"builds": [], "history": {field: []}, "first": {}}
        self.feed = []       # every change/correction entry of every dossier, in order

    def _dossier(self, domain):
        return self.dossiers.setdefault(domain, {
            "builds": [], "history": {f: [] for f in self.FIELDS}, "first": {}, "had_ready": False})

    def add(self, domain: str, at: str, spent: int, versions: dict | None):
        """One completed build: `versions` is Corpus3.versions(), or None for a failed one."""
        d = self._dossier(domain)
        build = {"at": at, "spent": spent, "ok": versions is not None}
        d["builds"].append(build)
        if versions is None:
            return
        candidates = [dict(c) for v in versions.values() for c in v["candidates"]]
        for c in candidates:
            c.setdefault("provider", "nimble")
            identity = (c["field"], c["title"], trimmed(c["value"]), c["url"], c["provider"])
            c["learned_at"] = d["first"].setdefault(identity, at)
            c["retrieved_at"] = at
        fields = {f: self.choose(f, [c for c in candidates if c["field"] == f]) for f in self.FIELDS}
        previous = next((b["fields"] for b in reversed(d["builds"][:-1]) if b["ok"]), None)
        for f in self.FIELDS:
            new = fields[f]
            old = previous[f] if previous else None
            if old is None:
                kind = "initial" if new["value"] is not None else None
            elif same_value_field(old["value"], new["value"]):
                kind = None
            else:
                kind = self.entry_type(f, old, new)
            if kind:
                d["history"][f].append({"type": kind, "value": new["value"],
                                        "true_from": new["true_from"], "learned_at": at,
                                        "citing": new["citing"], "build": len(d["builds"]) - 1})
                if kind != "initial":
                    self.feed.append({"domain": domain, "field": f, "type": kind,
                                      "from": old["value"], "to": new["value"],
                                      "true_from": new["true_from"], "learned_at": at})
        for f in self.FIELDS:  # the selected value's learned_at: the build that selected it
            entries = [e for e in d["history"][f] if e["build"] < len(d["builds"])]
            fields[f]["learned_at"] = (entries[-1]["learned_at"]
                                       if fields[f]["value"] is not None else None)
        build["fields"] = fields
        self.after_build(d, build, fields)
        build["versions"] = {u: {"true_from": v["true_from"],
                                 "candidates": [dict(c) for c in candidates if c["url"] == u]}
                             for u, v in versions.items()}

    # ---- reads ------------------------------------------------------------------------

    def current(self, domain):
        """The last ready build, or None."""
        return next((b for b in reversed(self.dossiers[domain]["builds"]) if b["ok"]), None)

    def as_of(self, domain: str, stamp: str):
        """(ready build, spent_units) or None for 404."""
        when = instant(stamp)
        builds = self.dossiers.get(domain, {"builds": []})["builds"]
        ready = [(instant(b["at"]), i, b) for i, b in enumerate(builds)
                 if b["ok"] and instant(b["at"]) <= when]
        if not ready:
            return None
        spent = sum(b["spent"] for b in builds if instant(b["at"]) <= when)
        return max(ready, key=lambda row: row[:2])[2], spent

    def holding(self, domain: str, as_of: str):
        """{url: [{"from", "until", "candidates"}]} after replaying the versions known."""
        when = instant(as_of)
        pages = {}
        for build in self.dossiers[domain]["builds"]:
            if not build["ok"] or instant(build["at"]) > when:
                continue
            for url, version in build["versions"].items():
                new = {"from": version["true_from"], "until": None,
                       "candidates": version["candidates"]}
                kept = pages.get(url, [])
                if new["from"] is None:
                    kept = []
                else:
                    kept = [v for v in kept if v["from"] is None or v["from"] < new["from"]]
                    dated = [v for v in kept if v["from"] is not None]
                    if dated:                       # the latest earlier one stops holding
                        dated[-1]["until"] = new["from"]
                pages[url] = kept + [new]
        return pages

    def values(self, domain: str, true_at: str, as_of: str):
        """{field: choose() result} over the versions holding on `true_at`, or None for 404."""
        if self.as_of(domain, as_of) is None:
            return None
        held = [c for versions in self.holding(domain, as_of).values() for v in versions
                if v["from"] is not None and v["from"] <= true_at
                and (v["until"] is None or true_at < v["until"])
                for c in v["candidates"]]
        return {f: self.choose(f, [c for c in held if c["field"] == f]) for f in self.FIELDS}

    def true_at_dates(self, domain: str) -> list:
        """Every true_from this dossier ever saw, with the days around it, and two extremes."""
        days = {"1900-01-01", "2999-12-31"}
        for build in self.dossiers[domain]["builds"]:
            for version in build.get("versions", {}).values():
                if version["true_from"]:
                    day = date.fromisoformat(version["true_from"])
                    days |= {(day + timedelta(n)).isoformat() for n in (-1, 0, 1)}
        return sorted(days)


def same_value_field(old, new) -> bool:
    """Is a field's selected value unchanged (executives: the same titles and names)?"""
    if isinstance(old, list) and isinstance(new, list) and all(isinstance(m, str) for m in old + new):
        return old == new                                   # stage 4: investors, a list of names
    if isinstance(old, list) and isinstance(new, list):
        return ([(m["title"], trimmed(m["name"])) for m in old]
                == [(m["title"], trimmed(m["name"])) for m in new])
    return same_value(old, new)


# ---- comparing the service's answers with the model --------------------------------------

def when(stamp):
    return None if stamp is None else instant(stamp)


def _cites(rows):
    return [(c["url"], collapse(c["excerpt"])) for c in rows]


def citation_check(got: list, expected: list, field: str) -> list:
    """Citations must be those of the expected candidates, in order, each excerpt one of the
    sentences that support it, from the provider whose text it is."""
    if [c.get("url") for c in got] != [c["url"] for c in expected]:
        return [f"{field}: citation urls {[c.get('url') for c in got]} != {[c['url'] for c in expected]}"]
    bad = []
    for c, e in zip(got, expected):
        if collapse(c.get("excerpt", "")) not in e["sentences"]:
            bad.append(f"{field}: citation excerpt {c.get('excerpt')!r} does not support {e['value']!r}")
        if c.get("provider") != e.get("provider", "nimble"):
            bad.append(f"{field}: citation provider {c.get('provider')} != {e.get('provider', 'nimble')} "
                       f"(route in the mock log) for {c.get('url')}")
    return bad


def dossier_problems(body: dict, build: dict, spent: int, label: str = "", names=FIELDS3) -> list:
    """A GET /dossiers/{domain} answer (current or as_of) against one ready model build."""
    bad = []
    if list(body["fields"]) != list(names):
        bad.append(f"fields {list(body['fields'])}")
    if body.get("spent_units") != spent:
        bad.append(f"spent_units {body.get('spent_units')} != {spent}")
    if when(body.get("researched_at")) != when(build["at"]):
        bad.append(f"researched_at {body.get('researched_at')} != {build['at']}")
    for f in names:
        got, want = body["fields"].get(f, {}), build["fields"][f]
        for member in ("value", "status", "true_from"):
            if got.get(member, "<absent>") != want[member]:
                bad.append(f"{f}.{member} {got.get(member, '<absent>')!r} != {want[member]!r}")
        if "learned_at" not in got or when(got.get("learned_at")) != when(want["learned_at"]):
            bad.append(f"{f}.learned_at {got.get('learned_at', '<absent>')} != {want['learned_at']}")
        shape = lambda c: (c.get("title"), c.get("value"), c.get("url"), c.get("provider"), c.get("selected"),  # noqa: E731
                           c.get("true_from", "<absent>"), when(c.get("learned_at")),
                           when(c.get("retrieved_at")), c.get("kind"), c.get("published_at"))
        theirs = [shape(c) for c in got.get("candidates", [])]
        mine = [shape(c) for c in want["candidates"]]
        if theirs != mine:
            bad.append(f"{f}.candidates differ: got {[t for t in theirs if t not in mine][:2]} "
                       f"want {[m for m in mine if m not in theirs][:2]} (counts {len(theirs)}/{len(mine)})")
        if f != "executives" and any("title" in c for c in got.get("candidates", [])):
            bad.append(f"{f}: a candidate carries a title")
        bad += citation_check(got.get("citations", []), want["citing"], f)
    return [f"{label}{p}" for p in bad]


def history_problems(body: dict, model: Model, domain: str) -> list:
    bad = []
    if body.get("domain") != domain or list(body.get("fields", {})) != list(model.FIELDS):
        return [f"history shape {body.get('domain')} {list(body.get('fields', {}))}"]
    for f in model.FIELDS:
        theirs, mine = body["fields"][f], model.dossiers[domain]["history"][f]
        short = lambda e: (e.get("type"), str(e.get("value")), e.get("true_from"),  # noqa: E731
                           when(e.get("learned_at")))
        if [short(e) for e in theirs] != [short(e) for e in mine]:
            bad.append(f"history {f}: got {[(e.get('type'), e.get('value'), e.get('true_from')) for e in theirs]} "
                       f"want {[(e['type'], e['value'], e['true_from']) for e in mine]}")
            continue
        for got, want in zip(theirs, mine):
            if want["value"] is None and (got.get("citations") != [] or got.get("true_from") is not None):
                bad.append(f"history {f}: null entry with citations or true_from")
            bad += citation_check(got.get("citations", []), want["citing"], f"history {f}")
    return bad


def feed_problems(entries: list, model: Model) -> list:
    bad = []
    seqs = [e.get("seq") for e in entries]
    if any(not isinstance(s, int) or isinstance(s, bool) or s < 1 for s in seqs) \
            or seqs != sorted(set(seqs)):
        bad.append(f"seq not positive, unique and ascending: {seqs}")
    short = lambda e: (e["domain"], e["field"], e["type"], str(e["from"]), str(e["to"]),  # noqa: E731
                       e["true_from"], when(e["learned_at"]))
    theirs, mine = [short(e) for e in entries], [short(e) for e in model.feed]
    if theirs != mine:
        at = next((i for i, (x, y) in enumerate(zip(theirs, mine)) if x != y), min(len(theirs), len(mine)))
        bad.append(f"feed differs ({len(theirs)} entries, want {len(mine)}); first at {at}: got "
                   f"{theirs[at:at + 1]} want {mine[at:at + 1]}")
    return bad


def values_problems(body: dict, expected: dict, domain: str, true_at: str, as_of: str | None) -> list:
    bad = []
    if body.get("domain") != domain or body.get("true_at") != true_at or "as_of" not in body \
            or (as_of and when(body["as_of"]) != when(as_of)):
        bad.append(f"values header {body.get('domain')} {body.get('true_at')} {body.get('as_of')}")
    if list(body.get("fields", {})) != list(expected):
        return bad + [f"values fields {list(body.get('fields', {}))}"]
    for f in expected:
        got, want = body["fields"][f], expected[f]
        if set(got) != {"value", "true_from", "citations"}:
            bad.append(f"values {f}: members {sorted(got)} (G-12)")
        if got.get("value", "<absent>") != want["value"] or got.get("true_from", "<absent>") != want["true_from"]:
            bad.append(f"values {f}: got {(got.get('value'), got.get('true_from'))} want "
                       f"{(want['value'], want['true_from'])}")
        else:
            bad += citation_check(got.get("citations", []), want["citing"], f"values {f}")
    return [f"true_at={true_at} as_of={as_of}: {p}" for p in bad]
