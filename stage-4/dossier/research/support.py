"""When an excerpt supports a value: spec Appendix A, and nothing else.

``supported_value(sentence, field, company)`` returns the one value the sentence supports
for the field, or None. Everything is judged on the sentence with each whitespace run
written as one space (ruling A-23). "Letter or digit" means any Unicode letter or digit
(A-24); numbers are written in ASCII digits.
"""
from __future__ import annotations

import re
from dataclasses import dataclass
from decimal import Decimal
from functools import cached_property

from dossier.research import FieldValue

# A.3

STATEMENT_PHRASES: dict[str, tuple[str, ...]] = {
    "legal_name": ("legal name", "registered name", "registered as", "registered company",
                   "legal entity", "name of record"),
    "hq_city": ("headquartered in", "headquarters in", "head office in", "based in",
                "registered office in", "registered seat in"),
    "ceo": ("chief executive officer", "chief executive", "CEO"),
    "founded_year": ("founded", "founding", "established", "incorporated"),
    "headcount_range": ("employs", "employees", "staff", "people", "headcount", "workforce"),
    "funding_total": ("raised", "funding", "invested", "investment"),
    # Stage 3, executives: each title is a field with the ceo format (A.4, A.5) and its
    # own phrases in place of ceo's.
    "cfo": ("chief financial officer", "CFO"),
    "coo": ("chief operating officer", "COO"),
    "cto": ("chief technology officer", "CTO"),
}
PERSON_FIELDS = ("ceo", "cfo", "coo", "cto")
# Stage 4, investors: its own phrases, and the last words that make a run an investor name.
INVESTOR_PHRASES = ("investor", "investors", "led by", "backed by", "participated")
INVESTOR_ENDINGS = ("Ventures", "Capital", "Partners", "Fund", "Investments", "Holdings",
                    "Equity")

NEGATING_PHRASES = ("in talks to", "plans to", "planning to", "wants to", "expects to",
                    "hopes to", "aims to", "seeking", "could", "would", "might", "reportedly",
                    "rumoured", "former", "formerly", "will become", "not")

# A.4 legal-form suffixes, matched exactly as written.
LEGAL_SUFFIXES = ("Inc.", "Corp.", "LLC", "LLP", "L.P.", "Ltd", "Limited", "Pty Ltd", "plc",
                  "PLC", "GmbH", "AG", "KG", "SE", "AS", "A/S", "ASA", "AB", "Oy", "Oyj",
                  "B.V.", "N.V.", "S.A.", "S.A.S.", "S.L.", "S.r.l.", "S.p.A.", "s.r.o.",
                  "a.s.", "K.K.")
_SUFFIXES_SHORTEST_FIRST = sorted(LEGAL_SUFFIXES, key=len)
_DOTTED_SUFFIXES = tuple(s for s in LEGAL_SUFFIXES if s.endswith("."))

HEADCOUNT_RANGES = ((1, 10, "1-10"), (11, 50, "11-50"), (51, 200, "51-200"),
                    (201, 500, "201-500"), (501, 1000, "501-1000"), (1001, 5000, "1001-5000"),
                    (5001, 10000, "5001-10000"))

_SCALES = {"k": 10**3, "thousand": 10**3, "m": 10**6, "mn": 10**6, "million": 10**6,
           "bn": 10**9, "billion": 10**9}

# A letter or digit of any alphabet: \w without the underscore.
_ALNUM = r"[^\W_]"
_NOT_BEFORE = rf"(?<!{_ALNUM})"
_NOT_AFTER = rf"(?!{_ALNUM})"
_WHITESPACE = re.compile(r"\s+")
_CLOSERS = "\"”’)"


def is_alnum(char: str) -> bool:
    return char.isalnum()


def collapse(text: str) -> str:
    """``text`` with every whitespace run written as one space, trimmed."""
    return _WHITESPACE.sub(" ", text).strip()


def _phrase_pattern(phrases: tuple[str, ...]) -> re.Pattern[str]:
    alternatives = "|".join(re.escape(p) for p in sorted(phrases, key=len, reverse=True))
    return re.compile(rf"{_NOT_BEFORE}(?:{alternatives}){_NOT_AFTER}", re.IGNORECASE)


_STATEMENT = {name: _phrase_pattern(phrases) for name, phrases in STATEMENT_PHRASES.items()}
_NEGATING = _phrase_pattern(NEGATING_PHRASES)
_INVESTOR_STATEMENT = _phrase_pattern(INVESTOR_PHRASES)
_LED_OR_BACKED_BY = _phrase_pattern(("led by", "backed by"))


# A.1 Sentences

def _ends_legal_suffix(line: str, dot: int) -> bool:
    """Whether the ``.`` at ``dot`` ends a whole-word legal-form suffix."""
    for suffix in _DOTTED_SUFFIXES:
        start = dot + 1 - len(suffix)
        if start >= 0 and line[start:dot + 1] == suffix and (
                start == 0 or not is_alnum(line[start - 1])):
            return True
    return False


def split_line(line: str) -> list[str]:
    """The sentences of one line: each ends after ``.``, ``!`` or ``?`` plus any closing
    quotes or parentheses directly after it, when whitespace follows."""
    sentences: list[str] = []
    start = 0
    i = 0
    n = len(line)
    while i < n:
        char = line[i]
        if char in ".!?" and not (char == "." and _ends_legal_suffix(line, i)):
            end = i + 1
            while end < n and line[end] in _CLOSERS:
                end += 1
            if end < n and line[end].isspace():
                sentences.append(line[start:end])
                start = end
                i = end
                continue
        i += 1
    sentences.append(line[start:])
    return [s.strip() for s in sentences if s.strip()]


def split_prose(prose: str) -> list[str]:
    """Every sentence of a page's prose: split at line breaks, then into sentences."""
    return [s for line in prose.splitlines() for s in split_line(line)]


def is_single_sentence(excerpt: str) -> bool:
    return len(split_line(collapse(excerpt))) == 1


# A.4 Numbers and amounts

_NUMBER_RUN = re.compile(r"[0-9]+(?:[.,][0-9]+)*")
_NUMBER_FORM = re.compile(r"[0-9]{1,3}(?:,[0-9]{3})+(?:\.[0-9]+)?|[0-9]+(?:\.[0-9]+)?")
_CURRENCY_BEFORE = re.compile(rf"{_NOT_BEFORE}(?:US\$|USD|\$) ?$", re.IGNORECASE)
_SCALE_AFTER = re.compile(r"(?:(mn|bn|k|m)| (thousand|million|billion))", re.IGNORECASE)
_DOLLARS_AFTER = re.compile(r"(?: (thousand|million|billion))? (?:US dollars|dollars)",
                            re.IGNORECASE)


@dataclass(frozen=True)
class Number:
    start: int
    end: int
    text: str

    @property
    def value(self) -> Decimal:
        return Decimal(self.text.replace(",", ""))

    @property
    def is_integer(self) -> bool:
        return "." not in self.text


def _number_runs(text: str) -> list[tuple[int, int]]:
    """Spans of the numbers written in ``text`` (digits, optional comma groups of three,
    an optional decimal part), not joined to other digits. Letters may touch them: an
    amount such as ``$12M`` allows that, a bare number does not."""
    spans = []
    for match in _NUMBER_RUN.finditer(text):
        start, end = match.span()
        if not _NUMBER_FORM.fullmatch(match.group()):
            continue
        # Joined to other digits by "," or "." in another way, e.g. "1..5".
        if start >= 2 and text[start - 1] in ",." and text[start - 2].isdigit():
            continue
        if end + 1 < len(text) and text[end] in ",." and text[end + 1].isdigit():
            continue
        spans.append((start, end))
    return spans


def numbers(text: str) -> list[Number]:
    """Every number written in ``text`` (A.4), not touching a letter or digit."""
    return [Number(start, end, text[start:end]) for start, end in _number_runs(text)
            if not (start and is_alnum(text[start - 1])) and _bounded_after(text, end)]


@dataclass(frozen=True)
class Amount:
    start: int
    end: int
    dollars: Decimal

    @property
    def whole_dollars(self) -> int | None:
        return int(self.dollars) if self.dollars == self.dollars.to_integral_value() else None


def _bounded_after(text: str, end: int) -> bool:
    return end >= len(text) or not is_alnum(text[end])


def amounts(text: str) -> list[Amount]:
    """Every amount in US dollars written in ``text`` (A.4, both forms)."""
    found = []
    for start, end in _number_runs(text):
        value = Decimal(text[start:end].replace(",", ""))
        currency = _CURRENCY_BEFORE.search(text[:start])
        if currency:
            amount_start = currency.start()
            scale = _SCALE_AFTER.match(text, end)
            if scale and _bounded_after(text, scale.end()):
                word = (scale.group(1) or scale.group(2)).lower()
                found.append(Amount(amount_start, scale.end(), value * _SCALES[word]))
            elif _bounded_after(text, end):
                found.append(Amount(amount_start, end, value))
            continue
        if start and is_alnum(text[start - 1]):
            continue
        dollars = _DOLLARS_AFTER.match(text, end)
        if dollars and _bounded_after(text, dollars.end()):
            word = dollars.group(1)
            factor = _SCALES[word.lower()] if word else 1
            found.append(Amount(start, dollars.end(), value * factor))
    return found


def headcount_range(count: int) -> str:
    for low, high, label in HEADCOUNT_RANGES:
        if low <= count <= high:
            return label
    return "10001+"


# A.4 Words

def _capitalised_at(text: str, i: int) -> int | None:
    """End of a capitalised word starting at ``i`` (no letter or digit around it)."""
    n = len(text)
    if i >= n or not text[i].isupper() or (i and is_alnum(text[i - 1])):
        return None
    j = i + 1
    while j < n and text[j].islower():
        j += 1
    if j == i + 1 or (j < n and is_alnum(text[j])):
        return None
    return j


def _uppercase_at(text: str, i: int) -> int | None:
    """End of an uppercase word (two or more uppercase letters) starting at ``i``."""
    n = len(text)
    if i and is_alnum(text[i - 1]):
        return None
    j = i
    while j < n and text[j].isupper():
        j += 1
    if j - i < 2 or (j < n and is_alnum(text[j])):
        return None
    return j


# The company

@dataclass(frozen=True)
class Company:
    domain: str  # normalised

    @property
    def name(self) -> str:
        return self.domain.split(".")[0].replace("-", " ")

    @cached_property
    def name_or_domain(self) -> re.Pattern[str]:
        names = sorted({self.domain, self.name}, key=len, reverse=True)
        alternatives = "|".join(re.escape(n) for n in names)
        return re.compile(rf"{_NOT_BEFORE}(?:{alternatives}){_NOT_AFTER}", re.IGNORECASE)

    @cached_property
    def _separators(self) -> dict[str, re.Pattern[str]]:
        return {f: _phrase_pattern((self.name, *STATEMENT_PHRASES[f])) for f in PERSON_FIELDS}

    def separators(self, field: str) -> re.Pattern[str]:
        """The company's name and the field's statement phrases, which separate the words
        of a person's name (A.4)."""
        return self._separators[field]

    @cached_property
    def investor_separators(self) -> re.Pattern[str]:
        """The company's name and the investor phrases, which separate the words of an
        investor name (stage 4)."""
        return _phrase_pattern((self.name, *INVESTOR_PHRASES))


# Values per field (A.4, A.5)

def _legal_names(sentence: str, company: Company) -> list[str]:
    values = []
    for match in company.name_or_domain.finditer(sentence):
        position = match.end()
        while True:
            suffix_end = _suffix_after(sentence, position)
            if suffix_end is not None:
                values.append(sentence[match.start():suffix_end])
                break
            if not sentence.startswith(" ", position):
                break
            word_end = (_capitalised_at(sentence, position + 1)
                        or _uppercase_at(sentence, position + 1))
            if word_end is None:
                break
            position = word_end
    return values


def _suffix_after(sentence: str, position: int) -> int | None:
    """End of an optional ``,``, one space and a legal-form suffix at ``position``."""
    start = position + 1 if sentence.startswith(",", position) else position
    if not sentence.startswith(" ", start):
        return None
    for suffix in _SUFFIXES_SHORTEST_FIRST:
        end = start + 1 + len(suffix)
        if sentence.startswith(suffix, start + 1) and _bounded_after(sentence, end):
            return end
    return None


def _place_run(sentence: str, start: int) -> int | None:
    """End of the longest run of capitalised words joined by single spaces or ``-``."""
    end = _capitalised_at(sentence, start)
    if end is None:
        return None
    while end < len(sentence) and sentence[end] in " -":
        nxt = _capitalised_at(sentence, end + 1)
        if nxt is None:
            break
        end = nxt
    return end


def _ends_capitalised_word(text: str, end: int) -> bool:
    start = end
    while start > 0 and text[start - 1].isalpha():
        start -= 1
    return start < end and _capitalised_at(text, start) == end


def _hq_cities(sentence: str) -> list[str]:
    values = []
    for match in _STATEMENT["hq_city"].finditer(sentence):
        # A place written right after a capitalised phrase word ("Based In Lisbon") is
        # part of a longer run of capitalised words, so no place name starts there.
        if sentence.startswith(" ", match.end()) and not _ends_capitalised_word(
                sentence, match.end()):
            end = _place_run(sentence, match.end() + 1)
            if end is not None:
                values.append(sentence[match.end() + 1:end])
    return values


def _person_names(sentence: str, company: Company, field: str) -> list[str]:
    # The company's name and the field's phrases are taken out and separate the words.
    text = company.separators(field).sub(lambda m: "\x00" * len(m.group()), sentence)
    values = []
    i = 0
    n = len(text)
    while i < n:
        end = _capitalised_at(text, i)
        if end is None:
            i += 1
            continue
        words = 1
        run_end = end
        while run_end < n and text[run_end] == " ":
            nxt = _capitalised_at(text, run_end + 1)
            if nxt is None:
                break
            run_end = nxt
            words += 1
        if 2 <= words <= 3:
            values.append(sentence[i:run_end])
        i = run_end
    return values


def _founded_years(sentence: str, in_amounts: list[Amount]) -> list[int]:
    return [int(num.text) for num in numbers(sentence)
            if len(num.text) == 4 and num.text.isdigit() and 1800 <= int(num.text) <= 2099
            and not _inside(num, in_amounts)]


def _headcounts(sentence: str, in_amounts: list[Amount]) -> list[str]:
    return [headcount_range(int(num.value)) for num in numbers(sentence)
            if num.is_integer and num.value >= 1 and not _inside(num, in_amounts)]


def _inside(num: Number, in_amounts: list[Amount]) -> bool:
    return any(a.start <= num.start and num.end <= a.end for a in in_amounts)


def values_in(sentence: str, field: str, company: Company) -> list[FieldValue]:
    """Every value in the field's format that the (collapsed) sentence contains, normalised."""
    if field == "legal_name":
        return list(_legal_names(sentence, company))
    if field == "hq_city":
        return list(_hq_cities(sentence))
    if field in PERSON_FIELDS:
        return list(_person_names(sentence, company, field))
    found_amounts = amounts(sentence)
    if field == "founded_year":
        return list(_founded_years(sentence, found_amounts))
    if field == "headcount_range":
        return list(_headcounts(sentence, found_amounts))
    if field == "funding_total":
        return [a.whole_dollars for a in found_amounts if a.whole_dollars is not None]
    raise ValueError(field)


def _capitalised_runs(text: str) -> list[tuple[int, int, list[str]]]:
    """Every maximal run of capitalised words joined by single spaces: (start, end, words)."""
    runs = []
    i, n = 0, len(text)
    while i < n:
        end = _capitalised_at(text, i)
        if end is None:
            i += 1
            continue
        words, run_end = [text[i:end]], end
        while run_end < n and text[run_end] == " ":
            nxt = _capitalised_at(text, run_end + 1)
            if nxt is None:
                break
            words.append(text[run_end + 1:nxt])
            run_end = nxt
        runs.append((i, run_end, words))
        i = run_end
    return runs


def _investor_names(sentence: str, company: Company) -> list[str]:
    """Stage 4: with the company's name and the investor phrases taken out (separating the
    words around them), each run of two or more capitalised words ending in one of
    ``INVESTOR_ENDINGS``; and, in a sentence with an amount (A.4), the run that starts
    directly after "led by " or "backed by ", whatever its length and last word. As the
    excerpt writes them, each once, in order."""
    hidden = company.investor_separators.sub(lambda m: "\x00" * len(m.group()), sentence)
    runs = _capitalised_runs(hidden)
    names = [sentence[start:end] for start, end, words in runs
             if len(words) >= 2 and words[-1] in INVESTOR_ENDINGS]
    if amounts(sentence):
        run_at = {start: end for start, end, _ in runs}
        for match in _LED_OR_BACKED_BY.finditer(sentence):
            start = match.end() + 1
            if sentence.startswith(" ", match.end()) and start in run_at:
                names.append(sentence[start:run_at[start]])
    return list(dict.fromkeys(names))


# A.2 The rule

def supported_value(excerpt: str, field: str, company: Company) -> FieldValue | None:
    """The value ``excerpt`` supports for ``field`` of ``company``, or None."""
    return supported_values(excerpt, company, (field,)).get(field)


def investor_names(excerpt: str, company: Company) -> tuple[str, ...]:
    """Every investor name ``excerpt`` supports (stage 4): rules 1 to 4 of A.2 with the
    investor phrases; in place of rule 5, each investor name it contains."""
    sentence = collapse(excerpt)
    if (not sentence or not company.name_or_domain.search(sentence)
            or not _INVESTOR_STATEMENT.search(sentence) or _NEGATING.search(sentence)
            or len(split_line(sentence)) != 1):
        return ()
    return tuple(_investor_names(sentence, company))


def supported_values(excerpt: str, company: Company,
                     fields: tuple[str, ...]) -> dict[str, FieldValue]:
    """The value ``excerpt`` supports for each of ``fields`` that it supports (A.2): the
    checks shared by every field are made once."""
    sentence = collapse(excerpt)
    if not sentence or not company.name_or_domain.search(sentence) \
            or _NEGATING.search(sentence) or len(split_line(sentence)) != 1:
        return {}
    found = {}
    for field in fields:
        if _STATEMENT[field].search(sentence):
            values = set(values_in(sentence, field, company))
            if len(values) == 1:
                found[field] = values.pop()
    return found
