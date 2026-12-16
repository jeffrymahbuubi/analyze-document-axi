"""Term search over stored blocks: literal, case-insensitive substring matching (rules S1-S8).

Imports `contracts` and the standard library only. A unit is a block, or one row of a table block;
every term must occur in the unit. Nothing here reads the job store or prints.
"""

import re
from collections.abc import Collection, Sequence
from dataclasses import dataclass

from analyze_document_axi.contracts import Block, CliError

SNIPPET_MAX = 160
SEARCH_KINDS: tuple[str, ...] = (
    "text",
    "heading",
    "code",
    "table",
    "caption",
    "footnote",
    "reference",
)
_LEAD = 40  # characters of context a snippet window keeps before the first occurrence
_HYPHEN_BREAK = re.compile(r"(?<=[^\W\d_])-\n(?=[^\W\d_])")


def fold(text: str) -> str:
    """Lower-case each character whose lower case is one character; the length never changes."""
    if text.isascii():
        return text.lower()
    return "".join(c.lower() if len(c.lower()) == 1 else c for c in text)


@dataclass(frozen=True)
class Term:
    text: str  # white space collapsed to single spaces, ends stripped, case kept
    folded: str


def parse_terms(args: Sequence[str]) -> list[Term]:
    """S1: one term per argument; blank ones and repeats (after folding) are dropped."""
    terms: list[Term] = []
    seen: set[str] = set()
    for arg in args:
        text = " ".join(arg.split())
        if not text:
            continue
        folded = fold(text)
        if folded in seen:
            continue
        seen.add(folded)
        terms.append(Term(text, folded))
    if not terms:
        raise CliError("no search term given", code=2)
    return terms


@dataclass(frozen=True)
class Hit:
    index: int  # global block index
    block: Block
    row: int | None  # 0-based table row; None for a block hit
    col: int | None  # 0-based column of the leftmost cell that holds a term
    bbox: list[float]
    whole: int  # terms with a whole-token occurrence
    occurrences: int
    snippet: str


@dataclass(frozen=True)
class Found:
    hits: list[Hit]  # document order
    hidden_furniture: int


# --- haystacks and occurrences (S2, S3) ----------


@dataclass(frozen=True)
class _Hay:
    flat: str
    folded: str
    joined: str | None = None  # flat form with line-end hyphens removed, when that differs
    joined_folded: str | None = None


def _flat(text: str) -> str:
    return " ".join(text.split())


def _join_hyphens(text: str) -> str:
    def drop(match: re.Match[str]) -> str:
        return "" if match.string[match.end()].islower() else match.group(0)

    return _HYPHEN_BREAK.sub(drop, text)


def _block_hay(block: Block) -> _Hay:
    text = block["text"]
    flat = _flat(text)
    joined = None
    if block["kind"] in ("text", "heading", "caption", "footnote", "reference") and "-\n" in text:
        candidate = _flat(_join_hyphens(text))
        joined = candidate if candidate != flat else None
    return _Hay(flat, fold(flat), joined, fold(joined) if joined is not None else None)


def _is_word(char: str) -> bool:
    return char.isalnum() or char == "_"


def _is_whole(hay: str, start: int, end: int, term: str) -> bool:
    before = hay[start - 1] if start > 0 else ""
    after = hay[end] if end < len(hay) else ""
    if (before and _is_word(before)) or (after and _is_word(after)):
        return False
    if term[0].isdigit() and before and before in ".," and start >= 2 and hay[start - 2].isdigit():
        return False
    return not (
        term[-1].isdigit()
        and after
        and after in ".,"
        and end + 1 < len(hay)
        and hay[end + 1].isdigit()
    )


@dataclass(frozen=True)
class _Scan:
    count: int = 0
    whole: bool = False
    same_whole: bool = False  # a whole occurrence in the case as typed


def _scan(text: str, folded: str, term: Term) -> _Scan:
    count, whole, same_whole = 0, False, False
    size = len(term.folded)
    pos = folded.find(term.folded)
    while pos >= 0:
        count += 1
        if _is_whole(folded, pos, pos + size, term.folded):
            whole = True
            same_whole = same_whole or text[pos : pos + size] == term.text
        pos = folded.find(term.folded, pos + size)
    return _Scan(count, whole, same_whole)


@dataclass(frozen=True)
class _Eval:
    whole: int
    occurrences: int
    first_group: int  # index of the first group in which any term occurs


def _evaluate(groups: Sequence[_Hay], terms: Sequence[Term], exact: bool) -> _Eval | None:
    """S4: the unit's numbers when every term occurs in it (with `exact`: whole, same case)."""
    whole_terms, occurrences = 0, 0
    first_group = len(groups)
    for term in terms:
        found, whole, same = False, False, False
        for number, hay in enumerate(groups):
            flat = _scan(hay.flat, hay.folded, term)
            joined = _Scan()
            if hay.joined is not None and hay.joined_folded is not None:
                joined = _scan(hay.joined, hay.joined_folded, term)
            count = flat.count or joined.count
            if count:
                found = True
                occurrences += count
                first_group = min(first_group, number)
            whole = whole or flat.whole or joined.whole
            same = same or flat.same_whole or joined.same_whole
        if not found or (exact and not same):
            return None
        whole_terms += whole
    return _Eval(whole_terms, occurrences, first_group)


# --- snippet (S7) ----------


def _snippet(source: str, terms: Sequence[Term]) -> str:
    if len(source) <= SNIPPET_MAX:
        return source
    folded = fold(source)
    positions = [p for p in (folded.find(t.folded) for t in terms) if p >= 0]
    first = min(positions) if positions else 0
    start = source.rfind(" ", 0, max(0, first - _LEAD)) + 1
    limit = start + SNIPPET_MAX
    if limit >= len(source):
        end = len(source)
    elif source[limit] == " ":
        end = limit
    else:
        end = source.rfind(" ", start, limit)
        if end < 0:  # one token longer than the window: show it whole
            end = source.find(" ", limit)
            end = len(source) if end < 0 else end
    return ("..." if start > 0 else "") + source[start:end] + ("..." if end < len(source) else "")


# --- search (S4-S6, S8) ----------


def _row_groups(block: Block) -> list[tuple[int, list[tuple[int, list[float], _Hay]]]]:
    """The non-empty cells of each row of a table block, by row then column."""
    table = block["table"]
    if table is None:
        return []
    rows: dict[int, list[tuple[int, list[float], _Hay]]] = {}
    for cell in table["cells"]:
        flat = _flat(cell["text"])
        if flat:
            rows.setdefault(cell["row"], []).append(
                (cell["col"], cell["bbox"], _Hay(flat, fold(flat)))
            )
    return [(row, sorted(cells, key=lambda c: c[0])) for row, cells in sorted(rows.items())]


def search_blocks(
    blocks: Sequence[Block],
    terms: Sequence[Term],
    *,
    exact: bool = False,
    kinds: Collection[str] = SEARCH_KINDS,
    span: tuple[int, int] | None = None,
) -> Found:
    """Hits in document order. `span` is a block-index range `[start, end)`."""
    start, end = (0, len(blocks)) if span is None else (max(0, span[0]), min(len(blocks), span[1]))
    hits: list[Hit] = []
    hidden = 0
    for index in range(start, end):
        block = blocks[index]
        if block["kind"] not in kinds or block["kind"] == "figure":  # a figure holds no text
            continue
        if block["kind"] == "table":
            for row, cells in _row_groups(block):
                result = _evaluate([hay for _, _, hay in cells], terms, exact)
                if result is None:
                    continue
                col, bbox, _ = cells[result.first_group]
                source = " | ".join(hay.flat for _, _, hay in cells)
                hits.append(
                    Hit(
                        index,
                        block,
                        row,
                        col,
                        list(bbox),
                        result.whole,
                        result.occurrences,
                        _snippet(source, terms),
                    )
                )
            continue
        hay = _block_hay(block)
        result = _evaluate([hay], terms, exact)
        if result is None:
            continue
        if block["furniture"]:
            hidden += 1
            continue
        hits.append(
            Hit(
                index,
                block,
                None,
                None,
                list(block["bbox"]),
                result.whole,
                result.occurrences,
                _snippet(hay.flat, terms),
            )
        )
    return Found(hits, hidden)


def ranked(hits: Sequence[Hit]) -> list[Hit]:
    """S8: most whole terms, headings first, most occurrences, then document order."""
    return sorted(
        hits,
        key=lambda h: (
            -h.whole,
            0 if h.block["kind"] == "heading" else 1,
            -h.occurrences,
            h.index,
            h.row or 0,
        ),
    )
