"""Page texts as providers serve them: header and prose (spec §4 Pages), and which of
their sentences are whole enough to cite.

A full text (an extract, a deep search result) is split into header and prose. A
truncated text (a lite snippet: the start of the prose) may have been cut, so only the
sentences it shows ending inside it are candidates (ruling A-02).
"""
from __future__ import annotations

import json
import re
from typing import NamedTuple

from dossier.clock import parse_date, parse_rfc3339, utc_date
from dossier.research import KINDS
from dossier.research.lineage import Lineage, valid_canonical, valid_domain
from dossier.research.support import collapse, split_line, split_prose

# Header names this service knows; a leading line naming one is never cited, even in a
# text served without its header (ruling A-05).
KNOWN_HEADERS = ("Kind", "Published", "Effective", "Registrant", "Canonical",
                 "First-Published-By", "Facts")
MAX_EXCERPT = 500


def _is_capitalised_word(word: str) -> bool:
    return len(word) >= 2 and word[0].isupper() and all(c.islower() for c in word[1:])


def is_header_line(line: str) -> bool:
    """``Name: value``, the name a capitalised word or several joined by ``-``."""
    name, colon, _ = line.partition(":")
    return bool(colon) and all(_is_capitalised_word(part) for part in name.split("-"))


def prose_of(text: str) -> str:
    """The prose of a full page text: everything after the header, which runs from a
    leading header line to the first empty line. A text whose first line is not a header
    line has no header."""
    lines = text.splitlines()
    if not lines or not is_header_line(lines[0]):
        return text
    for index, line in enumerate(lines):
        if not line.strip():
            return "\n".join(lines[index + 1:])
    return ""  # header only


def header_lines(text: str) -> list[tuple[str, str]]:
    """The (name, value) pairs of a full page text's header, in order."""
    lines = text.splitlines()
    if not lines or not is_header_line(lines[0]):
        return []
    pairs = []
    for line in lines:
        if not line.strip():
            break
        name, _, value = line.partition(":")
        pairs.append((name.strip(), value.strip()))
    return pairs


class PageMeta(NamedTuple):
    """What a page's header says: its kind, publication time and true_from (stage 3), and
    its lineage values (stage 4). Each is None when absent or invalid."""
    kind: str | None = None
    published: str | None = None
    true_from: str | None = None
    registrant: str | None = None
    canonical: str | None = None
    first_published_by: str | None = None

    @property
    def lineage(self) -> Lineage:
        return Lineage(self.kind, self.registrant, self.canonical, self.first_published_by)


def page_meta(text: str) -> PageMeta:
    """The page's header values; the first line of each name counts, and a missing or
    invalid value is None (rulings B-11, H-01): ``Kind`` (one of the four kinds, exactly),
    ``Published`` (an RFC 3339 timestamp, as written), ``true_from`` (stage 3: the
    ``Effective`` date when it is a valid YYYY-MM-DD date, else the UTC date of the valid
    ``Published`` time), and the lineage lines (``lineage.py``)."""
    values: dict[str, str | None] = {}
    seen: set[str] = set()
    for name, value in header_lines(text):
        if name in seen:
            continue
        seen.add(name)
        if name == "Kind":
            values["kind"] = value if value in KINDS else None
        elif name == "Published":
            values["published"] = value if parse_rfc3339(value) is not None else None
        elif name == "Effective":
            values["effective"] = value if parse_date(value) is not None else None
        elif name == "Registrant":
            values["registrant"] = valid_domain(value)
        elif name == "Canonical":
            values["canonical"] = valid_canonical(value)
        elif name == "First-Published-By":
            values["first_published_by"] = valid_domain(value)
    published = values.get("published")
    return PageMeta(values.get("kind"), published, values.get("effective") or utc_date(published),
                    values.get("registrant"), values.get("canonical"),
                    values.get("first_published_by"))


def looks_like_header(line: str) -> bool:
    name, colon, value = line.partition(":")
    if colon and name.strip() in KNOWN_HEADERS:
        return True
    stripped = value.strip()
    if stripped.startswith("{"):
        try:
            return isinstance(json.loads(stripped), dict)
        except ValueError:
            return False
    return False


def _citable(sentences: list[str]) -> list[str]:
    return [collapse(s) for s in sentences if 0 < len(collapse(s)) <= MAX_EXCERPT]


def all_sentences(text: str) -> list[str]:
    """Every sentence of a full page text's prose, whitespace collapsed, whatever its length."""
    return [collapse(s) for s in split_prose(prose_of(text)) if collapse(s)]


# Markdown syntax a browser does not show. Nimble serves a rendered page as markdown (or
# HTML; it has no plain-text format), so the page's text as the browser shows it is the
# markdown without its link targets, images, emphasis marks, heading marks and escapes.
# Web text is untrusted: every repeat is bounded and none is nested, so each pattern is
# linear in the text's length whatever the input (no catastrophic backtracking).
_MD_IMAGE = re.compile(r"!\[[^\]\n]{0,300}\]\([^()\s]{0,500}\)")
_MD_LINK = re.compile(r"\[([^\]\n]{1,300})\]\([^()\s]{0,500}(?:\([^()\s]{0,100}\)[^()\s]{0,500})?"
                      r"(?:[ \t]{1,10}\"[^\"\n]{0,200}\")?\)")
_MD_STRONG = re.compile(r"(\*\*|__)(?=\S)([^\n]{1,300}?)(?<=\S)\1")
_MD_EMPHASIS = re.compile(r"(?<![\w*])\*(?=[^\s*])([^*\n]{1,300}?)(?<=[^\s*])\*(?![\w*])")
_MD_HEADING = re.compile(r"^[ \t]{0,3}#{1,6}[ \t]+", re.MULTILINE)
_MD_ESCAPE = re.compile(r"\\([\\`*_{}\[\]()#+\-.!|>])")


def visible_text(markdown: str) -> str:
    """The text a browser shows for a page served as markdown (it may also alter plain text
    that looks like markdown, which is why page_sentences keeps only sentences both texts
    share)."""
    text = _MD_IMAGE.sub("", markdown)
    text = _MD_LINK.sub(r"\1", text)
    text = _MD_STRONG.sub(r"\2", text)
    text = _MD_EMPHASIS.sub(r"\1", text)
    text = _MD_HEADING.sub("", text)
    return _MD_ESCAPE.sub(r"\1", text)


_HEADER_LABEL = re.compile(r"(?<![^\W_])(?:" + "|".join(KNOWN_HEADERS) + r"):")


def looks_like_page_text(text: str) -> bool:
    """Whether a browser's text of a page looks like one: not empty, broken into lines (a
    page's blocks are separate lines; a long text with no line break at all is a reader
    that lost them), and its header lines intact. A header label that is not at the start
    of its line, or a line holding two of them, means header lines were merged, and the
    page's kind and dates would be misread; so does a header with no blank line ending it
    (the reader lost the line between header and prose, and every line would count as
    header)."""
    stripped = text.strip()
    if not stripped or ("\n" not in stripped and len(stripped) > 300):
        return False
    block = header_block(stripped)
    if block and len(block) == len(stripped.splitlines()):
        return False
    for line in block:
        labels = list(_HEADER_LABEL.finditer(line))
        if len(labels) > 1 or (labels and labels[0].start() != 0):
            return False
    return True


def header_block(text: str) -> list[str]:
    """The lines up to the first empty line when the text starts like a header (a known
    header label anywhere in its first line); else none."""
    lines = text.splitlines()
    if not lines or not _HEADER_LABEL.search(lines[0]):
        return []
    block = []
    for line in lines:
        if not line.strip():
            break
        block.append(line)
    return block


def page_sentences(served: str) -> tuple[list[str], PageMeta]:
    """A served page's citable sentences and its header's kind and publication time
    (ruling R2-2): a sentence counts only when it is a whole sentence (Appendix A.1,
    whitespace collapsed) of both the served text and the text a browser shows, so every
    excerpt is copied from the served text and appears in the page's text. The header is
    read by ``header_meta``."""
    shown = visible_text(served)
    in_shown = set(full_text_sentences(shown))
    return [s for s in full_text_sentences(served) if s in in_shown], header_meta(served)


def header_meta(served: str) -> PageMeta:
    """The header values of a served page: its text with markdown escapes undone and
    nothing else, so a URL or domain keeps every character as written (an underscore pair
    is part of a URL, not emphasis; H-01)."""
    return page_meta(_MD_ESCAPE.sub(r"\1", served))


def full_text_sentences(text: str) -> list[str]:
    """Citable sentences of a full page text (header stripped)."""
    return _citable(split_prose(prose_of(text)))


_ELLIPSIS = re.compile(r"\.\.\.|…")


def snippet_sentences(snippet: str) -> list[str]:
    """Citable sentences of a snippet that shows part of a page's prose, cut at unknown
    points: a sentence counts only when the snippet shows both its start (the snippet's
    start, a line break or an earlier sentence end) and its end (a line break, or a
    terminator followed by whitespace). An ellipsis marks a cut; a first segment that does
    not start like a sentence is taken to be cut; header-like lines are never used
    (ruling A-05)."""
    pieces = _ELLIPSIS.split(snippet)
    whole: list[str] = []
    for index, piece in enumerate(pieces):
        lines = piece.split("\n")
        for number, line in enumerate(lines):
            if looks_like_header(line):
                continue
            sentences = _ended_sentences(line) if number == len(lines) - 1 else split_line(line)
            if number == 0 and (index > 0 or not _starts_sentence(line)):
                sentences = sentences[1:]  # its start was cut
            whole.extend(sentences)
    return _citable(whole)


def _starts_sentence(line: str) -> bool:
    """False for text that starts with a plain lowercase word, as text cut mid-sentence
    does (a sentence may start with a lowercase domain, which is not a plain word)."""
    words = line.split(maxsplit=1)
    return not words or not (words[0].isalpha() and words[0].islower())


def _ended_sentences(line: str) -> list[str]:
    """The sentences of a possibly cut line, without the last one unless the line visibly
    ends in a sentence break (a terminator followed by whitespace)."""
    sentences = split_line(line)
    if not sentences:
        return []
    trailing_break = line != line.rstrip() and split_line(line.rstrip() + " x")[-1] == "x"
    return sentences if trailing_break else sentences[:-1]
