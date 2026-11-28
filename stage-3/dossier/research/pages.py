"""Page texts as providers serve them: header and prose (spec §4 Pages), and which of
their sentences are whole enough to cite.

A full text (an extract, a deep search result) is split into header and prose. A
truncated text (a lite snippet: the start of the prose) may have been cut, so only the
sentences it shows ending inside it are candidates (ruling A-02).
"""
from __future__ import annotations

import json
import re

from dossier.clock import parse_rfc3339
from dossier.research import KINDS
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


def page_meta(text: str) -> tuple[str | None, str | None]:
    """The page's ``Kind`` (one of the four kinds, exactly) and ``Published`` (an RFC 3339
    timestamp, as written) from its header lines; the first such line counts, and a
    missing or invalid value is None."""
    kind = published = None
    seen: set[str] = set()
    for name, value in header_lines(text):
        if name in seen:
            continue
        seen.add(name)
        if name == "Kind" and value in KINDS:
            kind = value
        elif name == "Published" and parse_rfc3339(value) is not None:
            published = value
    return kind, published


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


def looks_like_page_text(text: str) -> bool:
    """Whether a browser's text of a page looks like one: not empty, and broken into lines
    (a page's blocks and header lines are separate lines; a long text with no line break
    at all is a reader that lost them)."""
    stripped = text.strip()
    return bool(stripped) and ("\n" in stripped or len(stripped) <= 300)


def page_sentences(served: str) -> tuple[list[str], tuple[str | None, str | None]]:
    """A served page's citable sentences and its header's kind and publication time
    (ruling R2-2): a sentence counts only when it is a whole sentence (Appendix A.1,
    whitespace collapsed) of both the served text and the text a browser shows, so every
    excerpt is copied from the served text and appears in the page's text. The header is
    read from the shown text."""
    shown = visible_text(served)
    in_shown = set(full_text_sentences(shown))
    return [s for s in full_text_sentences(served) if s in in_shown], page_meta(shown)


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
