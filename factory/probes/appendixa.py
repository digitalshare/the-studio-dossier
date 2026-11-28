"""The editor's own reading of stage-1.md Appendix A, written from the spec text only.

It shares no code with the service under test. It is the oracle the meter and the probes use
to decide whether a citation supports a value and which values the evidence supports.
"""
from __future__ import annotations

import json
import re
from decimal import Decimal
from pathlib import Path

FIELDS = ("legal_name", "hq_city", "ceo", "founded_year", "headcount_range", "funding_total")
SUFFIXES = ("Inc.", "Corp.", "LLC", "LLP", "L.P.", "Ltd", "Limited", "Pty Ltd", "plc", "PLC",
            "GmbH", "AG", "KG", "SE", "AS", "A/S", "ASA", "AB", "Oy", "Oyj", "B.V.", "N.V.",
            "S.A.", "S.A.S.", "S.L.", "S.r.l.", "S.p.A.", "s.r.o.", "a.s.", "K.K.")
PHRASES = {
    "legal_name": ["legal name", "registered name", "registered as", "registered company",
                   "legal entity", "name of record"],
    "hq_city": ["headquartered in", "headquarters in", "head office in", "based in",
                "registered office in", "registered seat in"],
    "ceo": ["chief executive officer", "chief executive", "CEO"],
    "founded_year": ["founded", "founding", "established", "incorporated"],
    "headcount_range": ["employs", "employees", "staff", "people", "headcount", "workforce"],
    "funding_total": ["raised", "funding", "invested", "investment"],
}
NEGATING = ["in talks to", "plans to", "planning to", "wants to", "expects to", "hopes to",
            "aims to", "seeking", "could", "would", "might", "reportedly", "rumoured",
            "former", "formerly", "will become", "not"]
RANGES = ((10, "1-10"), (50, "11-50"), (200, "51-200"), (500, "201-500"),
          (1000, "501-1000"), (5000, "1001-5000"), (10000, "5001-10000"))
ALNUM = r"[^\W_]"


def collapse(text: str) -> str:
    return " ".join(text.split())


def prose(served: str) -> str:
    """Text after the header. No header when the first line is not `Name: value`."""
    first = served.split("\n", 1)[0]
    if not re.match(r"^[A-Z][a-z]*(?:-[A-Z][a-z]*)*: ", first):
        return served
    parts = re.split(r"\r?\n[ \t]*\r?\n", served, maxsplit=1)
    return parts[1] if len(parts) == 2 else ""


def words(phrase: str, flags=re.I):
    return re.compile(rf"(?<!{ALNUM}){re.escape(phrase)}(?!{ALNUM})", flags)


def _ends_suffix(line: str, dot: int) -> bool:
    for suffix in SUFFIXES:
        if suffix.endswith("."):
            start = dot + 1 - len(suffix)
            if start >= 0 and line[start:dot + 1] == suffix and (
                    start == 0 or not line[start - 1].isalnum()):
                return True
    return False


def sentences(text: str) -> list[str]:
    out = []
    for line in text.splitlines():
        begin = 0
        for match in re.finditer(r"[.!?][\"”’)]*(?=\s)", line):
            if line[match.start()] == "." and _ends_suffix(line, match.start()):
                continue
            out.append(line[begin:match.end()])
            begin = match.end()
        out.append(line[begin:])
    return [s.strip() for s in out if s.strip()]


def company_name(domain: str) -> str:
    return domain.split(".")[0].replace("-", " ")


def _tokens(text):
    """(start, end) of every maximal run of letters and digits."""
    return [m.span() for m in re.finditer(rf"{ALNUM}+", text)]


def _is_capitalised(word):
    return len(word) >= 2 and word.isalpha() and word[0].isupper() and all(
        c.islower() for c in word[1:])


def _is_upper(word):
    return len(word) >= 2 and word.isalpha() and all(c.isupper() for c in word)


def _cap_runs(text, joiners):
    """Maximal runs of capitalised words joined by exactly one of `joiners`."""
    runs, current = [], []
    for start, end in _tokens(text):
        if not _is_capitalised(text[start:end]):
            if current:
                runs.append(current)
            current = []
            continue
        if current and text[current[-1][1]:start] in joiners:
            current.append((start, end))
        else:
            if current:
                runs.append(current)
            current = [(start, end)]
    if current:
        runs.append(current)
    return runs


def _legal_names(text, domain):
    found = []
    starts = set()
    for needle in (company_name(domain), domain):
        for m in re.finditer(rf"(?<!{ALNUM})(?={re.escape(needle)}(?!{ALNUM}))", text, re.I):
            starts.add((m.start(), m.start() + len(needle)))
    for start, pos in sorted(starts):
        while True:
            end = None
            for suffix in SUFFIXES:
                m = re.compile(rf",? {re.escape(suffix)}(?!{ALNUM})").match(text, pos)
                if m and (end is None or m.end() < end):
                    end = m.end()
            if end is not None:
                found.append(text[start:end])
                break
            m = re.compile(rf" ({ALNUM}+)").match(text, pos)
            if not m or not (_is_capitalised(m.group(1)) or _is_upper(m.group(1))):
                break
            pos = m.end()
    return found


def _hq_cities(text):
    runs = _cap_runs(text, (" ", "-"))
    by_start = {run[0][0]: run for run in runs}
    found = []
    for phrase in PHRASES["hq_city"]:
        for m in words(phrase).finditer(text):
            run = by_start.get(m.end() + 1) if text[m.end():m.end() + 1] == " " else None
            if run:
                found.append(text[run[0][0]:run[-1][1]])
    return found


def _ceos(text, domain):
    masked = text
    for phrase in [company_name(domain)] + PHRASES["ceo"]:
        masked = words(phrase).sub(" | ", masked)
    return [masked[r[0][0]:r[-1][1]] for r in _cap_runs(masked, (" ",)) if len(r) in (2, 3)]


NUM = r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)(?:\.[0-9]+)?(?![.,]?[0-9])"
AMOUNT_A = re.compile(rf"(?<!{ALNUM})(?:US\$|USD|\$) ?({NUM})"
                      rf"(?:(k|mn|m|bn)| (thousand|million|billion))?(?!{ALNUM})", re.I)
AMOUNT_B = re.compile(rf"(?<!{ALNUM})(?<![0-9][.,])({NUM})(?: (thousand|million|billion))?"
                      rf" (?:US )?dollars(?!{ALNUM})", re.I)
SCALE = {None: 1, "k": 10**3, "thousand": 10**3, "m": 10**6, "mn": 10**6, "million": 10**6,
         "bn": 10**9, "billion": 10**9}


def _amounts(text):
    """[(span, whole dollars or None)]"""
    out = []
    for regex in (AMOUNT_A, AMOUNT_B):
        for m in regex.finditer(text):
            scale = next((g for g in m.groups()[1:] if g), None)
            value = Decimal(m.group(1).replace(",", "")) * SCALE[scale.lower() if scale else None]
            out.append((m.span(), int(value) if value == int(value) else None))
    return out


def _numbers(text, written=False):
    """Plain integers (no decimal part) that are not part of an amount, thousands commas
    removed unless `written`."""
    spans = [span for span, _ in _amounts(text)]
    out = []
    for m in re.finditer(r"[0-9]+(?:[.,][0-9]+)*", text):
        before, after = text[m.start() - 1:m.start()], text[m.end():m.end() + 1]
        if before.isalpha() or after.isalpha():
            continue
        if not re.fullmatch(r"(?:[0-9]{1,3}(?:,[0-9]{3})+|[0-9]+)", m.group()):
            continue
        if any(a <= m.start() and m.end() <= b for a, b in spans):
            continue
        out.append(m.group() if written else m.group().replace(",", ""))
    return out


def headcount_range(n: int) -> str:
    return next((label for top, label in RANGES if n <= top), "10001+")


def values_in(field, text, domain):
    """Every value in the field's format, normalised."""
    if field == "legal_name":
        return _legal_names(text, domain)
    if field == "hq_city":
        return _hq_cities(text)
    if field == "ceo":
        return _ceos(text, domain)
    if field == "founded_year":
        return [int(n) for n in _numbers(text, written=True)
                if len(n) == 4 and n.isdigit() and 1800 <= int(n) <= 2099]
    if field == "headcount_range":
        return [headcount_range(int(n)) for n in _numbers(text) if int(n) >= 1]
    return [v for _, v in _amounts(text) if v is not None]


def supported_value(excerpt: str, field: str, domain: str):
    """The one value the excerpt supports for the field, or None."""
    text = collapse(excerpt)
    if len(sentences(text)) != 1:
        return None
    if not (words(domain).search(text) or words(company_name(domain)).search(text)):
        return None
    if not any(words(p).search(text) for p in PHRASES[field]):
        return None
    if any(words(p).search(text) for p in NEGATING):
        return None
    found = set(values_in(field, text, domain))
    return found.pop() if len(found) == 1 else None


def supports(excerpt, field, value, domain) -> bool:
    got = supported_value(excerpt, field, domain)
    return got is not None and type(got) is type(value) and got == value


def claim_value(field, value):
    """A research claim's value in the API's form (S1-061), or None when it has none."""
    if value is None or isinstance(value, bool):
        return None
    if field in ("legal_name", "hq_city", "ceo"):
        return value.strip() if isinstance(value, str) else None
    if field == "headcount_range" and isinstance(value, str) and value in {
            label for _, label in RANGES} | {"10001+"}:
        return value
    if isinstance(value, str):
        text = value.strip()
        if field == "funding_total":
            found = {v for _, v in _amounts(text) if v is not None}
            if not found and re.fullmatch(r"[0-9]+", text):
                return int(text)
        else:
            found = {int(n) for n in _numbers(text)}
        if field == "headcount_range" and len({headcount_range(n) for n in found if n >= 1}) == 1:
            return headcount_range(max(found))    # a stated range inside one bucket
        if len(found) != 1:
            return None
        value = found.pop()
    if not isinstance(value, int):
        return None
    return headcount_range(value) if field == "headcount_range" else value


# ---- corpus and evidence -------------------------------------------------------------

def served_text(page: dict) -> str:
    """What the mock's README says it serves: header lines, an empty line, the text."""
    lineage = page["lineage"]
    head = [("Kind", page.get("kind")), ("Published", page.get("published_at")),
            ("Effective", page.get("true_from")), ("Registrant", lineage["registrant"]),
            ("Canonical", lineage.get("canonical")),
            ("First-Published-By", lineage.get("first_published_by")),
            ("Facts", json.dumps(page["facts"], ensure_ascii=False) if page.get("facts") else None)]
    return "\n".join(f"{k}: {v}" for k, v in head if v is not None) + "\n\n" + served_prose(page)


def served_prose(page: dict) -> str:
    """What search and plain extract serve. A page with `static_text` shows other text only in
    a browser, which stage 1 does not use."""
    if page.get("disclosures"):
        raise ValueError("pages with disclosure controls are not modelled")
    static = page.get("static_text")
    return page["text"] if static is None else static


class Corpus:
    def __init__(self, path):
        self.companies = {}
        for file in sorted(Path(path).glob("*.json")):
            if file.name in ("key.json", "traits.json"):
                continue
            data = json.loads(file.read_text(encoding="utf-8"))
            self.companies[data["domain"]] = data

    def pages(self, epoch=0):
        return [p for c in self.companies.values() for p in c["pages"] if epoch in p["epochs"]]

    def page_texts(self, url, epoch=0):
        return [served_prose(p) for p in self.pages(epoch) if p["url"] == url]

    def evidence(self, domain, epoch=0, research=True):
        """{field: {value: [(url, sentence, via)]}} from whole sentences of every searchable
        page, plus every nimble research claim whose excerpt supports the claimed value."""
        found = {f: {} for f in FIELDS}
        for page in self.pages(epoch):
            if not page.get("searchable", True):
                continue
            for sentence in sentences(served_prose(page)):
                if len(collapse(sentence)) > 500:
                    continue
                for field in FIELDS:
                    value = supported_value(sentence, field, domain)
                    if value is not None:
                        found[field].setdefault(value, []).append((page["url"], sentence, "search"))
        claims = self.companies[domain].get("research", {}).get("nimble", {}).get(str(epoch), [])
        for claim in claims if research else []:
            cited = [served_prose(p) for p in self.pages(epoch) if p["url"] == claim["url"]]
            if cited and not any(collapse(claim["excerpt"]) in collapse(t) for t in cited):
                continue    # not taken from the page's prose, e.g. a header line
            value = claim_value(claim["field"], claim["value"])
            if value is not None and supports(claim["excerpt"], claim["field"], value, domain):
                found[claim["field"]].setdefault(value, []).append(
                    (claim["url"], claim["excerpt"], "research"))
        return found


def citation_problems(corpus, calls, domain, field, value, citation, epochs=(0,)):
    """Why a citation is not acceptable. `calls` is the mock log covering every build that
    could have served it. Empty list: acceptable."""
    url, excerpt, provider = citation.get("url"), citation.get("excerpt"), citation.get("provider")
    if not isinstance(excerpt, str) or not isinstance(url, str):
        return ["citation has no url/excerpt string"]
    bad = []
    wanted = collapse(excerpt)
    if not 1 <= len(excerpt) <= 500:
        bad.append(f"excerpt length {len(excerpt)}")
    if excerpt != excerpt.strip() and not wanted:
        bad.append("blank excerpt")
    if provider not in ("nimble", "tavily", "kernel"):  # kernel: stage 3 (D-10)
        bad.append(f"provider {provider!r}")
    if calls is not None and not any(
            c["provider"] == provider and any(
                item["url"] == url and wanted in collapse(item["text"]) for item in c["served"])
            for c in calls):
        bad.append("excerpt never served by that provider for that url")
    texts = [t for e in epochs for t in corpus.page_texts(url, e)]
    if not any(wanted in collapse(t) for t in texts):
        bad.append("excerpt not in the prose of the page at url")
    if not supports(excerpt, field, value, domain):
        bad.append(f"excerpt does not support {field}={value!r} by Appendix A")
    # A fragment of a sentence can drop a negation or a second value (e.g. a cut snippet).
    holders = [s for t in texts for line in [t] for s in sentences(line) if wanted in collapse(s)]
    if not holders and any(wanted in collapse(t) for t in texts):
        bad.append("excerpt crosses a line break or sentence boundary of the page (S1-181)")
    if holders and not any(supports(s, field, value, domain) for s in holders):
        bad.append(f"cut sentence: the page's whole sentence does not support the value: {holders[0]!r}")
    return bad
