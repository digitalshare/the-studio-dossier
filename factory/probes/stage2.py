"""The editor's reading of stage-2.md's candidates, selection rule and status. Evidence and
support are appendixa.py's; written from the spec text only, no code shared with the service.

* Page text is what a browser shows once loaded: the corpus `text`, not `static_text`.
  Pages with disclosure controls are not modelled (the graded corpus needs no click).
* Evidence pages: every searchable page, plus every page a nimble research claim cites,
  whether or not the claim's citation supports its claim.
* A candidate is one (field, value, page URL), for every value a page's whole sentence supports.
"""
from __future__ import annotations

from datetime import datetime
from urllib.parse import urlsplit

from appendixa import FIELDS, Corpus, collapse, sentences, supported_value

AUTHORITY = {"own": 0, "filing": 0, "news": 1, "aggregator": 2, None: 2}
KINDS = ("own", "filing", "news", "aggregator")
PROVIDER_ORDER = {"nimble": 0, "tavily": 1, "kernel": 2, "browserbase": 3}


def browser_text(page: dict) -> str:
    if page.get("disclosures"):
        raise ValueError("pages with disclosure controls are not modelled")
    return page["text"]


def normalise_host(host: str) -> str:
    host = host.strip().lower()
    host = host[:-1] if host.endswith(".") else host
    return host[4:] if host.startswith("www.") else host


def parse_published(text):
    if not isinstance(text, str):
        return None
    try:
        value = datetime.fromisoformat(text.upper().replace("Z", "+00:00"))
    except ValueError:
        return None
    return value if value.tzinfo else None


def kind_of(page: dict, domain: str) -> str:
    if page.get("kind") in KINDS:
        return page["kind"]
    return "own" if normalise_host(urlsplit(page["url"]).hostname or "") == domain else "aggregator"


def trimmed(value):
    """Two values are the same, and are ordered, after removing surrounding whitespace."""
    return value.strip() if isinstance(value, str) else value


def rank_key(candidate: dict):
    """Smaller sorts first = ranked higher."""
    published = parse_published(candidate["published_at"])
    return (AUTHORITY[candidate["kind"]], published is None,
            -published.timestamp() if published else 0.0, candidate["url"],
            PROVIDER_ORDER.get(candidate.get("provider"), 0), trimmed(candidate["value"]))


class Corpus2(Corpus):
    """appendixa.Corpus with stage-2 page text (citation checks read browser text)."""

    def page_texts(self, url, epoch=0):
        return [browser_text(p) for p in self.pages(epoch) if p["url"] == url]

    def evidence_pages(self, domain, epoch=0):
        pages = {p["url"]: p for p in self.pages(epoch) if p.get("searchable", True)}
        claims = self.companies[domain].get("research", {}).get("nimble", {}).get(str(epoch), [])
        answered = {}
        for claim in claims:        # the mock answers one claim per field: the first entry
            answered.setdefault(claim["field"], claim)
        for claim in answered.values():
            for p in self.pages(epoch):
                if p["url"] == claim["url"]:
                    pages[p["url"]] = p
        return pages

    def candidates(self, domain, epoch=0):
        """{field: [candidate, ...] in rank order, the selected one first}"""
        found = {f: {} for f in FIELDS}
        for url, page in self.evidence_pages(domain, epoch).items():
            for sentence in sentences(browser_text(page)):
                if len(collapse(sentence)) > 500:
                    continue
                for field in FIELDS:
                    value = supported_value(sentence, field, domain)
                    if value is not None:
                        found[field].setdefault((value, url), {
                            "value": value, "url": url, "kind": kind_of(page, domain),
                            "published_at": page.get("published_at"), "sentences": []})[
                            "sentences"].append(collapse(sentence))
        return {f: sorted(rows.values(), key=rank_key) for f, rows in found.items()}

    def evidence(self, domain, epoch=0, research=True):
        """appendixa's shape, over stage-2 evidence: {field: {value: [(url, sentence, via)]}}"""
        out = {f: {} for f in FIELDS}
        for f, rows in self.candidates(domain, epoch).items():
            for row in rows:
                out[f].setdefault(row["value"], []).extend((row["url"], s, "page") for s in row["sentences"])
        return out

    def expected(self, domain, epoch=0):
        """{field: (selected value or None, status)}"""
        out = {}
        for f, rows in self.candidates(domain, epoch).items():
            values = {trimmed(r["value"]) for r in rows}
            status = "unknown" if not values else "known" if len(values) == 1 else "contested"
            out[f] = (rows[0]["value"] if rows else None, status)
        return out
