"""The editor's reading of stage-4.md, written from the spec text only (no code shared with the
service): lineage, the lookalike rule for kind `own`, origins, corroboration and standing
origins, and the eighth field `investors`. Builds on stage3.py's oracle and model.

Readings, since confirmed by rulings (Q1 = H-04, Q2 = S4-014, Q3 = H-05, Q4 = H-06):
 Q1 An original obtained only to find an origin is not evidence by that alone: candidates
    still come from searchable and research-cited pages (as in stage 3).
 Q2 "Where it would follow a fourth": three Canonical URLs are followed; if the third's page
    names yet another original, that URL's host stands in.
 Q3 corroborated_since for a field with members is the latest of the members' own first
    times with two standing origins (a member's count starts when it last became one).
 Q4 A removed investor name never counts as a correction, so an entry that drops a name is
    a `change` ("every name in exactly one of the two values counts as a correction", and
    only added names are given a way to count).
"""
from __future__ import annotations

from urllib.parse import urlsplit

from appendixa import (ALNUM, NEGATING, collapse, company_name, sentences, words, _amounts,
                       _cap_runs)
from stage2 import KINDS, browser_text, normalise_host, rank_key, trimmed
from stage3 import (FIELDS3, TITLES, Corpus3, Model, choose, citation_check, dossier_problems,
                    instant, when)

FIELDS4 = FIELDS3 + ("investors",)
INVESTOR_PHRASES = ["investor", "investors", "led by", "backed by", "participated"]
INVESTOR_SUFFIXES = ("Ventures", "Capital", "Partners", "Fund", "Investments", "Holdings", "Equity")


def _has_amount(text: str) -> bool:
    return bool(list(_amounts(text)))


def investor_names(excerpt: str, domain: str) -> set:
    """Every investor name a single sentence supports (A.2 rules 1-4, then stage-4's names)."""
    text = collapse(excerpt)
    if len(sentences(text)) != 1:
        return set()
    if not (words(domain).search(text) or words(company_name(domain)).search(text)):
        return set()
    if not any(words(p).search(text) for p in INVESTOR_PHRASES):
        return set()
    if any(words(p).search(text) for p in NEGATING):
        return set()
    masked = text
    for phrase in [company_name(domain)] + sorted(INVESTOR_PHRASES, key=len, reverse=True):
        # keep offsets: a phrase becomes separators of the same length
        masked = words(phrase).sub(lambda m: "|" * len(m.group(0)), masked)
    runs = {run[0][0]: masked[run[0][0]:run[-1][1]] for run in _cap_runs(masked, (" ",))}
    names = {name for name in runs.values()
             if len(name.split(" ")) >= 2 and name.split(" ")[-1] in INVESTOR_SUFFIXES}
    if _has_amount(text):
        for phrase in ("led by", "backed by"):
            for m in words(phrase).finditer(text):
                if text[m.end():m.end() + 1] == " " and m.end() + 1 in runs:
                    names.add(runs[m.end() + 1])
    return names


def valid_domain(text):
    if not isinstance(text, str) or not text.strip():
        return None
    host = normalise_host(text)
    return host if "." in host and all(c.isalnum() or c in "-." for c in host) else None


def host_of(url: str) -> str:
    return normalise_host(urlsplit(url).hostname or "")


def registrant_of(page: dict) -> str:
    return valid_domain((page.get("lineage") or {}).get("registrant")) or host_of(page["url"])


def stated_own(page: dict) -> bool:
    return page.get("kind") == "own"


def is_lookalike(page: dict) -> bool:
    return stated_own(page) and registrant_of(page) != host_of(page["url"])


def kind4(page: dict, domain: str) -> str:
    kind = page.get("kind") if page.get("kind") in KINDS else (
        "own" if host_of(page["url"]) == domain else "aggregator")
    return "aggregator" if kind == "own" and registrant_of(page) != domain else kind


class Corpus4(Corpus3):
    def page_at(self, url, epoch):
        return next((p for p in self.pages(epoch) if p["url"] == url), None)

    def origin(self, url: str, domain: str, epoch: int = 0) -> str:
        return self._origin(self.page_at(url, epoch), domain, epoch, 0)

    def _origin(self, page, domain, epoch, followed):
        lineage = page.get("lineage") or {}
        first = valid_domain(lineage.get("first_published_by"))
        if first:
            return first
        canonical = lineage.get("canonical")
        if canonical and canonical != page["url"] and urlsplit(canonical).scheme in ("http", "https") \
                and valid_domain(urlsplit(canonical).hostname):
            if followed == 3:                                       # READING Q2
                return host_of(canonical)
            original = self.page_at(canonical, epoch)
            if original is None:
                return host_of(canonical)
            return self._origin(original, domain, epoch, followed + 1)
        if is_lookalike(page):
            return domain
        return registrant_of(page)

    def originals(self, url, epoch=0) -> list:
        """The Canonical URLs a build has to obtain to find this page's origin."""
        page, out = self.page_at(url, epoch), []
        while page is not None and len(out) < 3:
            lineage = page.get("lineage") or {}
            canonical = lineage.get("canonical")
            if valid_domain(lineage.get("first_published_by")) or not canonical or canonical == page["url"]:
                break
            out.append(canonical)
            page = self.page_at(canonical, epoch)
        return out

    def versions(self, domain, epoch=0):
        """stage3's versions with stage-4 kinds, origins and investor candidates."""
        out = super().versions(domain, epoch)
        for url, version in out.items():
            page = self.page_at(url, epoch)
            kind, origin = kind4(page, domain), self.origin(url, domain, epoch)
            for c in version["candidates"]:
                c["kind"], c["origin"] = kind, origin
            found = {}
            for sentence in sentences(browser_text(page)):
                if len(collapse(sentence)) > 500:
                    continue
                for name in investor_names(sentence, domain):
                    found.setdefault(name, {
                        "field": "investors", "title": None, "value": name, "url": url, "kind": kind,
                        "origin": origin, "published_at": page.get("published_at"),
                        "true_from": version["true_from"], "sentences": []})["sentences"].append(
                        collapse(sentence))
            version["candidates"] += list(found.values())
        return out


# ---- choosing a field -------------------------------------------------------------------

def choose4(field: str, candidates: list) -> dict:
    if field != "investors":
        return choose(field, candidates)
    ranked = sorted(candidates, key=rank_key)
    by_name = {}
    for c in ranked:
        by_name.setdefault(c["value"], []).append(c)
    members = sorted(name for name, rows in by_name.items()
                     if any(r["kind"] in ("own", "filing") for r in rows)
                     or len({r["origin"] for r in rows}) >= 2)
    listed = [dict(c, selected=c["value"] in members) for c in ranked]
    if not members:
        return {"value": None, "status": "unknown", "true_from": None, "candidates": listed, "citing": []}
    times = []
    for name in members:
        known = [c["true_from"] for c in by_name[name] if c["true_from"] is not None]
        times.append(min(known) if known else None)
    return {"value": members, "status": "known",
            "true_from": None if None in times else max(times), "candidates": listed,
            "citing": [c for name in members for c in by_name[name]],
            "member_times": dict(zip(members, times))}


def entry_type4(field: str, old: dict, new: dict) -> str:
    from stage3 import entry_type
    if field != "investors":
        return entry_type(field, old, new)
    if old["value"] is None or new["value"] is None:
        return "change"
    added, removed = set(new["value"]) - set(old["value"]), set(old["value"]) - set(new["value"])
    if removed:                                                     # READING Q4
        return "change"
    for name in added:
        tf = new["member_times"][name]
        if tf is None or old["true_from"] is None or tf > old["true_from"]:
            return "change"
    return "correction"


def member_keys(field: str, view: dict) -> list:
    """The members of a field's value: [(key, candidates of that member)]."""
    value = view["value"]
    if value is None:
        return []
    if field == "executives":
        return [((m["title"], m["name"]), [c for c in view["candidates"]
                                           if (c["title"], c["value"]) == (m["title"], m["name"])])
                for m in value]
    if field == "investors":
        return [(name, [c for c in view["candidates"] if c["value"] == name]) for name in value]
    return [(trimmed(value), [c for c in view["candidates"] if trimmed(c["value"]) == trimmed(value)])]


class Model4(Model):
    FIELDS = FIELDS4
    choose = staticmethod(choose4)

    @staticmethod
    def entry_type(field, old, new):
        return entry_type4(field, old, new)

    def after_build(self, dossier, build, fields):
        standing = dossier.setdefault("standing", {})   # field -> {member: [origins, first time]}
        for name in self.FIELDS:
            view = fields[name]
            groups = member_keys(name, view)
            kept = standing.get(name, {})
            if view["value"] is None:
                standing[name] = {}
            else:
                standing[name] = {}
                for key, candidates in groups:
                    origins, since = kept.get(key, (set(), None))
                    # a member's standing origins: every candidate of it that this or an earlier
                    # build gathered since it became a member
                    gathered = [c for c in build_candidates(build, fields, name) if member_of(name, c) == key]
                    origins = set(origins) | {c["origin"] for c in gathered}
                    if since is None and len(origins) >= 2:
                        since = (len(dossier["builds"]), build["at"])        # (build order, time)
                    standing[name][key] = (origins, since)
            shown = sorted({c["origin"] for _, rows in groups for c in rows})
            view["origins"] = shown
            view["corroborated"] = bool(groups) and all(len({c["origin"] for c in rows}) >= 2
                                                        for _, rows in groups)
            times = [since for _, since in standing[name].values()]
            view["corroborated_since"] = (max(times)[1]                    # H-05: build order
                                          if times and None not in times else None)


def build_candidates(build, fields, name):
    return fields[name]["candidates"]


def member_of(field, candidate):
    if field == "executives":
        return (candidate["title"], candidate["value"])
    if field == "investors":
        return candidate["value"]
    return trimmed(candidate["value"])


# ---- comparisons --------------------------------------------------------------------------

def dossier_problems4(body: dict, build: dict, spent: int, label: str = "") -> list:
    bad = dossier_problems(body, build, spent, label, names=FIELDS4)
    for f in FIELDS4:
        got, want = body["fields"].get(f, {}), build["fields"][f]
        for key in ("origins", "corroborated"):
            if got.get(key, "<absent>") != want[key]:
                bad.append(f"{label}{f}.{key} {got.get(key, '<absent>')!r} != {want[key]!r}")
        if "corroborated_since" not in got or when(got.get("corroborated_since")) != when(want["corroborated_since"]):
            bad.append(f"{label}{f}.corroborated_since {got.get('corroborated_since', '<absent>')} != "
                       f"{want['corroborated_since']}")
        theirs = [(c.get("url"), c.get("value"), c.get("origin"), c.get("kind")) for c in got.get("candidates", [])]
        mine = [(c["url"], c["value"], c["origin"], c["kind"]) for c in want["candidates"]]
        if theirs != mine:
            bad.append(f"{label}{f} candidate origin/kind: got {[t for t in theirs if t not in mine][:2]} "
                       f"want {[m for m in mine if m not in theirs][:2]}")
    return bad
