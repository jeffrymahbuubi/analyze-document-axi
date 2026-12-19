"""Labels beside, above or below their values on a page (rule R1).

In a form the label (`Nama / Name`) and its value stand in separate columns or on separate lines.
`beside_of` gives, for every text block that holds a value line, the label line of each of its
lines. A label line is a line that is nothing but a label; its value is the other line of its own
block when the whole block is one printed row (in any stored order), else the line of another block
on the same row to its right, or else the next line of its own block, or else the first line of the
block directly below it (`under`), which must be close, at the same left edge, no more than three
lines and of the shape of the label's type (`fits_under`); after an address label the further
address lines of that block follow.
A block without a box (a block of an EPUB job) has no position and gives no line.
Standard library, `contracts` and `redact` modules up to `field_rules` only.
"""

import re
from collections.abc import Sequence
from dataclasses import dataclass

from analyze_document_axi.contracts import Block
from analyze_document_axi.redact.field_rules import whole_name
from analyze_document_axi.redact.fields import phrase_kind
from analyze_document_axi.redact.labels import cell_fits, column_kind, label_only
from analyze_document_axi.redact.patterns import is_amount_or_date
from analyze_document_axi.redact.types import EntityType

_SPLIT = " / "
_ONE_ROW = 1.5  # a block of several lines is one printed row below this many font sizes
MAX_GAP = 1.0  # font sizes between a label's box and the box of its value below
MAX_SHIFT = 1.0  # font sizes between their left edges
MAX_SIZE = 1.15  # a label this much larger than the text below it is a heading
MAX_LINES = 3  # a block below with more lines is a paragraph
MAX_CHARS = 64  # a longer line is running text
MAX_LOWER = 1  # words in lower case (3 or more letters) that an address line may hold
OVERLAP = 0.2  # font sizes by which two boxes may overlap and still stand one below the other
MIN_ID = 5
MIN_ACCOUNT = 6
MAX_BIRTH = 40
_FIELDISH = re.compile(r":|\t")
_WORD = re.compile(r"[^\W\d_]{2,}")
_LOWER = re.compile(r"(?<![^\W\d_])[a-z][^\W\d_]{2,}")
_DATEISH = re.compile(r"(?<!\d)(?:19|20)\d\d(?!\d)|\d{1,2}[/.\-]\d{1,2}[/.\-]\d{2,4}")
_SENTENCE_END = (".", "?", "!")


@dataclass(frozen=True)
class Box:
    """A text block with its place on the page."""

    index: int
    page: int
    x0: float
    y0: float
    x1: float
    y1: float
    size: float  # font size
    lines: tuple[str, ...]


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
    alone: list[_Line] = []  # label lines without a value beside them or in their block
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
                alone.append(label)
                continue
            entry = found.setdefault(value.block, [""] * value.count)
            if not entry[value.number]:  # the first label to reach a line keeps it
                entry[value.number] = label.text.strip()
    placed = boxes(blocks)
    for label in alone:
        _mark_under(label, placed, found)
    return {index: tuple(entry) for index, entry in found.items()}


def boxes(blocks: Sequence[Block]) -> dict[int, Box]:
    """Block index to its box, for every text block that has text and a position."""
    found: dict[int, Box] = {}
    for index, block in enumerate(blocks):
        if block["table"] is None and block["text"] and block["bbox"]:
            x0, y0, x1, y1 = (float(v) for v in block["bbox"])
            lines = tuple(block["text"].split("\n"))
            size = float(block["font"]["size"]) or (y1 - y0) / len(lines)
            found[index] = Box(index, block["page"], x0, y0, x1, y1, size, lines)
    return found


def under(box: Box, placed: dict[int, Box]) -> Box | None:
    """The nearest block below `box` that overlaps it horizontally, when it is close and starts
    at about the same left edge."""
    below = [
        other
        for other in placed.values()
        if other.page == box.page
        and other.index != box.index
        and other.y0 >= box.y1 - OVERLAP * box.size
        and other.x0 < box.x1
        and box.x0 < other.x1
    ]
    if not below:
        return None
    best = min(below, key=lambda other: (other.y0, other.x0))
    if best.y0 - box.y1 > MAX_GAP * box.size or abs(best.x0 - box.x0) > MAX_SHIFT * box.size:
        return None
    return best


def fits_under(kind: EntityType, text: str) -> bool:
    """Whether the first line of the block below a label has the shape of the label's type."""
    body = text.strip()
    if not body or len(body) > MAX_CHARS or _FIELDISH.search(body) or label_kind(body) is not None:
        return False
    if kind == "PERSON":
        return whole_name(body)
    if kind == "ADDRESS":
        return any(c.isdigit() for c in body) and len(_WORD.findall(body)) >= 2 and _address(body)
    if kind == "BIRTH":
        return _DATEISH.search(body) is not None and len(body) <= MAX_BIRTH
    if not cell_fits(kind, body) or is_amount_or_date(body):
        return False
    if kind == "ID":
        return sum(c.isalnum() for c in body) >= MIN_ID
    if kind == "ACCOUNT":
        return sum(c.isdigit() for c in body) >= MIN_ACCOUNT
    return True


def _address(body: str) -> bool:
    """A line that reads like a line of an address, not like a sentence, an amount or a date."""
    return (
        len(_LOWER.findall(body)) <= MAX_LOWER
        and not is_amount_or_date(body)
        and not body.endswith(_SENTENCE_END)
    )


def _mark_under(label: _Line, placed: dict[int, Box], found: dict[int, list[str]]) -> None:
    """Give the label's line to the first line of the block directly below it (and, after an
    address label, to the address lines that follow in that block)."""
    kind = label_kind(label.text)
    box = placed.get(label.block)
    if kind is None or box is None or label.number != label.count - 1 or _bare_role(label.text):
        return
    low = under(box, placed)
    if low is None or box.size > MAX_SIZE * low.size or len(low.lines) > MAX_LINES:
        return
    if not fits_under(kind, low.lines[0]):
        return
    entry = found.setdefault(low.index, [""] * len(low.lines))
    if entry[0]:
        return
    entry[0] = label.text.strip()
    if kind != "ADDRESS":
        return
    for number in range(1, len(low.lines)):
        line = low.lines[number].strip()
        if entry[number] or not line or len(line) > MAX_CHARS or _FIELDISH.search(line):
            break
        if label_kind(line) is not None or not _address(line):
            break
        entry[number] = label.text.strip()


def _bare_role(label: str) -> bool:
    """A party or role label of one word without a colon (`From`, `Customer`): too weak to
    reach into another block."""
    text = label.strip()
    if text.endswith(":") or len(text.split()) != 1:
        return False
    kind = phrase_kind(text)
    return kind is not None and kind[1] == "role"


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
