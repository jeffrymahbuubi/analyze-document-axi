"""Reference entries read from stored `reference` blocks, and the lookup of a citation (rule Q).

A reference block records the entries that start in it (rule R, `pdf/references.py`). This module
turns those records into one `Entry` per entry and finds the entries a citation such as `[12]` or
`(Lewis et al., 2019)` names. It works on stored text only: no parsed author, title or year is
kept, so the matching rule can change without a new extraction schema. It imports `contracts` only.
"""

import re
import unicodedata
from collections.abc import Sequence
from dataclasses import dataclass

from analyze_document_axi.contracts import Block, CliError

BY_LABEL = "label"
BY_AUTHOR_YEAR = "author-year"

_YEAR = re.compile(r"(?<!\d)((?:1[5-9]|20)\d\d)([a-z]?)(?!\d)")
_NAME = re.compile(r"[^\W\d_][\w\u2019'\-]+")
_WORD = re.compile(r"[^\W\d_][\w\u2019'\-]*")
_LEAD_END = re.compile(r",\s| and | & |\.\s")
_BROKEN_WORD = re.compile(r"(?<=[^\W\d_])- (?=[a-z])")
_EDGES = re.compile(r"^[\s()\[\]]+|[\s()\[\]]+$")
_DIGITS = re.compile(r"\d{1,3}")
_GROUP = re.compile(r"\[?\d{1,3}\]?(?:\s*(?:,|and|[-\u2013\u2014])\s*\[?\d{1,3}\]?)+")
_GROUP_PART = re.compile(r"\d{1,3}|[-\u2013\u2014]")
_RANGE_MAX = 100
_NOT_A_NAME = frozenset({"et", "al", "and", "the", "in", "see", "eg", "ie", "cf"})
_NOT_A_CITATION = "Give a label such as `[12]` or an author with a year such as `(Author, 2020)`"


@dataclass(frozen=True)
class Entry:
    """One reference entry: its text over all its blocks, and where it starts."""

    number: int  # 1-based number of the entry in the document
    label: str | None  # "12" from "[12]" or "12.", without the brackets
    text: str  # its lines joined by one space, white space collapsed
    joined: str  # `text` without the hyphens of line ends (for matching only)
    page: int  # page of the block in which the entry starts
    block: str  # id of that block


@dataclass(frozen=True)
class Citation:
    """What a citation asks for: a label, or names with an optional year."""

    by: str  # `BY_LABEL` or `BY_AUTHOR_YEAR`
    q: str  # the query without white space and brackets at both ends
    labels: tuple[
        str, ...
    ]  # by label: the labels asked for in order (several for a group), else ()
    names: tuple[str, ...]  # author-year: the names as typed, in order
    year: str | None  # author-year: four digits
    letter: str  # author-year: the letter after the year, "" without


class _Part:
    """An entry while its lines are collected."""

    def __init__(self, number: int, label: str | None, block: Block) -> None:
        self.number = number
        self.label = label
        self.page = block["page"]
        self.block = block["id"]
        self.lines: list[str] = []


def entries(blocks: Sequence[Block]) -> list[Entry]:
    """The reference entries of a document in order (rule Q1).

    The lines of a block before its first start continue the entry `reference.entry`; each start
    owns the lines up to the next start or the end of the block.
    """
    parts: dict[int, _Part] = {}

    def add(number: int, label: str | None, block: Block, lines: list[str]) -> None:
        if not lines:
            return
        part = parts.get(number)
        if part is None:
            part = parts[number] = _Part(number, label, block)
        part.lines.extend(lines)

    for block in blocks:
        info = block.get("reference")
        if block["kind"] != "reference" or info is None:
            continue
        lines = block["text"].split("\n")
        starts = info["starts"]
        add(info["entry"], None, block, lines[: starts[0]["line"] if starts else len(lines)])
        for i, start in enumerate(starts):
            end = starts[i + 1]["line"] if i + 1 < len(starts) else len(lines)
            add(start["entry"], start["label"], block, lines[start["line"] : end])
    result: list[Entry] = []
    for part in parts.values():
        text = " ".join(" ".join(part.lines).split())
        joined = _BROKEN_WORD.sub("", text)
        result.append(Entry(part.number, part.label, text, joined, part.page, part.block))
    return result


def fold(text: str) -> str:
    """`text` without accents and capitals, for comparing names and labels."""
    decomposed = unicodedata.normalize("NFKD", text)
    return "".join(c for c in decomposed if not unicodedata.combining(c)).casefold()


def _whole_word(name: str, text: str) -> bool:
    """True when the folded `name` stands in the folded `text` between two non-letters."""
    pattern = r"(?<![^\W\d_])" + re.escape(fold(name)) + r"(?![^\W\d_])"
    return re.search(pattern, fold(text)) is not None


def parse_citation(citation: str) -> Citation:
    """Read a citation (rules Q2, Q3, Q7); a `CliError` of code 2 when it holds no label or name."""
    query = " ".join(citation.split())
    q = _EDGES.sub("", query)
    if _GROUP.fullmatch(q):
        return Citation(BY_LABEL, q, _group_labels(q), (), None, "")
    bracketed = query.startswith("[") and query.endswith("]")
    if _DIGITS.fullmatch(q) or (bracketed and q and not _spaced(q)):
        return Citation(BY_LABEL, q, (q,), (), None, "")
    years = list(_YEAR.finditer(q))
    names = tuple(
        m.group()
        for m in _NAME.finditer(q)
        if m.group()[0].isupper() and fold(m.group()) not in _NOT_A_NAME
    )
    if not names:
        raise CliError(f"cannot read a citation from {citation!r}", help=[_NOT_A_CITATION], code=2)
    year, letter = (years[-1].group(1), years[-1].group(2)) if years else (None, "")
    return Citation(BY_AUTHOR_YEAR, q, (), names, year, letter)


def _group_labels(q: str) -> tuple[str, ...]:
    """The distinct labels of a group such as `3, 5-7` (rule Q7), in order.

    A dash before number `n` after number `m` stands for `m+1..n` when `0 < n - m <= 100`, else
    for `n` alone.
    """
    labels: list[str] = []
    previous: int | None = None
    dash = False
    for part in _GROUP_PART.findall(q):
        if not part[0].isdigit():
            dash = True
            continue
        n = int(part)
        if dash and previous is not None and 0 < n - previous <= _RANGE_MAX:
            wanted = [str(i) for i in range(previous + 1, n + 1)]
        else:
            wanted = [part]
        labels.extend(label for label in wanted if label not in labels)
        previous, dash = n, False
    return tuple(labels)


def _spaced(text: str) -> bool:
    return any(c.isspace() for c in text)


def _has_year(entry: Entry, year: str, letter: str) -> bool:
    ending = re.escape(letter) if letter else "[a-z]?"
    return re.search(rf"(?<!\d){year}{ending}(?![\da-z])", entry.text) is not None


def _lead(text: str) -> str:
    """The text before the first `, `, ` and `, ` & ` or `. `, else all of it."""
    cut = _LEAD_END.search(text)
    return text if cut is None else text[: cut.start()]


def find_entries(found: Sequence[Entry], citation: str) -> tuple[str, list[Entry]]:
    """`(by, entries)` for a citation (rules Q2 to Q6), in document order.

    `by` is `label` or `author-year`. A citation without a label or a name is a `CliError` (2).
    """
    asked = parse_citation(citation)
    if asked.by == BY_LABEL:
        wanted = {fold(label) for label in asked.labels}
        return BY_LABEL, [e for e in found if e.label is not None and fold(e.label) in wanted]
    first = asked.names[0]
    matches: list[tuple[int, Entry]] = []
    for entry in found:
        leads = (_lead(entry.text), _lead(entry.joined))
        if asked.year is not None and not _has_year(entry, asked.year, asked.letter):
            continue
        if not any(_whole_word(first, lead) for lead in leads):
            continue
        if not all(
            _whole_word(name, entry.text) or _whole_word(name, entry.joined)
            for name in asked.names[1:]
        ):
            continue
        last = [words[-1] for words in map(_WORD.findall, leads) if words]
        tier = 0 if fold(first) in map(fold, last) else 1
        matches.append((tier, entry))
    best = min((tier for tier, _ in matches), default=0)
    return BY_AUTHOR_YEAR, [entry for tier, entry in matches if tier == best]
