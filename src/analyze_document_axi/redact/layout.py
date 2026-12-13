"""Labels beside or above their values on a page (add-redaction, rule R1).

In a form the label (`Nama / Name`) and its value stand in separate columns or on separate lines.
`beside_of` gives, for every text block that holds a value line, the label line of each of its
lines. A label line is a line that is nothing but a label; its value is the other line of its own
block when the whole block is one printed row (in any stored order), else the line of another block
on the same row to its right, or else the next line of its own block.
A block without a box (a block of an EPUB job) has no position and gives no line.
Standard library, `contracts` and `redact.labels` only.
"""

from collections.abc import Sequence
from dataclasses import dataclass

from analyze_document_axi.contracts import Block
from analyze_document_axi.redact.labels import column_kind, label_only
from analyze_document_axi.redact.types import EntityType

_SPLIT = " / "
_ONE_ROW = 1.5  # a block of several lines is one printed row below this many font sizes


@dataclass(frozen=True)
class _Line:
    block: int
    number: int
    count: int  # lines of its block
    text: str
    centre: float
    height: float  # of one line of its block
    x0: float
    x1: float
    one_row: bool  # every line of the block stands on one printed row


def label_kind(line: str) -> EntityType | None:
    """The entity type a line names when it is only a label (a trailing colon is allowed).

    A bilingual line (`Nama / Name`) names a type when every part names the same one."""
    text = line.strip().rstrip(":").strip()
    if not text or not label_only(text):
        return None
    if _SPLIT not in text:
        return column_kind(text)
    kinds: set[EntityType | None] = {column_kind(part) for part in text.split(_SPLIT)}
    return kinds.pop() if len(kinds) == 1 else None


def beside_of(blocks: Sequence[Block]) -> dict[int, tuple[str, ...]]:
    """Block index to one label line per line of the block (`""` when a line has none); only
    blocks with at least one labelled line are listed."""
    pages: dict[int, list[_Line]] = {}
    for index, block in enumerate(blocks):
        if block["table"] is None and block["text"] and block["bbox"]:
            pages.setdefault(block["page"], []).extend(_lines(index, block))
    found: dict[int, list[str]] = {}
    for lines in pages.values():
        for label in lines:
            if label_kind(label.text) is None:
                continue
            value = (
                _value_in_row(label, lines)
                or _value_beside(label, lines)
                or _value_below(label, lines)
            )
            if value is None:
                continue
            entry = found.setdefault(value.block, [""] * value.count)
            if not entry[value.number]:  # the first label to reach a line keeps it
                entry[value.number] = label.text.strip()
    return {index: tuple(entry) for index, entry in found.items()}


def _lines(index: int, block: Block) -> list[_Line]:
    texts = block["text"].split("\n")
    x0, y0, x1, y1 = (float(v) for v in block["bbox"])
    height = (y1 - y0) / len(texts)
    one_row = len(texts) > 1 and 0 < y1 - y0 < _ONE_ROW * block["font"]["size"]
    return [
        _Line(
            index, number, len(texts), text, y0 + (number + 0.5) * height, height, x0, x1, one_row
        )
        for number, text in enumerate(texts)
    ]


def _value_in_row(label: _Line, lines: Sequence[_Line]) -> _Line | None:
    """The only other line of a block that is one printed row, when it is not a label itself."""
    if not label.one_row:
        return None
    others = [
        line
        for line in lines
        if line.block == label.block and line.number != label.number and line.text.strip()
    ]
    if len(others) != 1 or label_kind(others[0].text) is not None:
        return None
    return others[0]


def _value_beside(label: _Line, lines: Sequence[_Line]) -> _Line | None:
    """The line of another block on the label's row, to its right, nearest in x; none when that
    line is a label itself (a row of labels has its values elsewhere)."""
    near = [
        line
        for line in lines
        if line.block != label.block
        and line.x0 >= label.x1
        and abs(line.centre - label.centre) <= label.height / 2
        and line.text.strip()
    ]
    if not near:
        return None
    best = min(near, key=lambda line: line.x0)
    return None if label_kind(best.text) is not None else best


def _value_below(label: _Line, lines: Sequence[_Line]) -> _Line | None:
    """The next line of the label's own block, when it is not a label itself."""
    for line in lines:
        if (
            line.block == label.block
            and line.number == label.number + 1
            and line.text.strip()
            and label_kind(line.text) is None
        ):
            return line
    return None
