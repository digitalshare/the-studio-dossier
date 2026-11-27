"""Page texts as providers serve them: header and prose (spec §4 Pages), and which of
their sentences are whole enough to cite.

A full text (an extract, a deep search result) is split into header and prose. A
truncated text (a lite snippet: the start of the prose) may have been cut, so only the
sentences it shows ending inside it are candidates (ruling A-02).
"""
from __future__ import annotations

import json
import re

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


def _looks_like_header(line: str) -> bool:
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


def full_text_sentences(text: str) -> list[str]:
    """Citable sentences of a full page text (header stripped)."""
    return _citable(split_prose(prose_of(text)))


_LEADING_ELLIPSIS = re.compile(r"^\s*(\.\.\.|…)")


def snippet_sentences(snippet: str) -> list[str]:
    """Citable sentences of a snippet that shows the start of a page's prose, cut at an
    unknown point: every sentence that ends inside the snippet (a line break, or a
    terminator followed by whitespace) is whole; the text after the last such end may
    have been cut and is not used."""
    if _LEADING_ELLIPSIS.match(snippet):
        return []  # not the start of the prose: its first sentence may be cut too
    lines = snippet.split("\n")
    whole: list[str] = []
    for index, line in enumerate(lines):
        if index == 0 and _looks_like_header(line):
            continue
        if index < len(lines) - 1:
            whole.extend(split_line(line))
        else:
            whole.extend(_ended_sentences(line))
    return _citable(whole)


def _ended_sentences(line: str) -> list[str]:
    """The sentences of a possibly cut line, without the last one unless the line visibly
    ends in a sentence break (a terminator followed by whitespace)."""
    sentences = split_line(line)
    if not sentences:
        return []
    trailing_break = line != line.rstrip() and split_line(line.rstrip() + " x")[-1] == "x"
    return sentences if trailing_break else sentences[:-1]
