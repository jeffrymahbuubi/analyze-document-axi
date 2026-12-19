"""Rows of a page that the reader left as text lines: a table without a table block, and a
stack of field rows (fix-redaction-label-layout, rules R2 and R4).

`table_rows` finds a row of column headings with rows of cells below it and gives every row the
heading of each of its cells, so that the rules judge a cell like a body cell of a table.
`stacked_lines` marks the lines that stand directly above or below a field row, and `stack_span`
reads such a line when its name or address label is joined to the value by one space (the page
reader writes a narrow column gap as a space). A block without a box has no position and gives
nothing. Standard library, `contracts` and `redact` modules only.
"""

import re
from collections.abc import Sequence

from analyze_document_axi.contracts import Block
from analyze_document_axi.redact.field_rules import heading_cell, role_name, whole_name
from analyze_document_axi.redact.fields import phrase_kind
from analyze_document_axi.redact.labels import SCORE_LABEL, column_kind, line_value
from analyze_document_axi.redact.layout import MAX_CHARS, MAX_GAP, OVERLAP, Box, boxes, label_kind
from analyze_document_axi.redact.types import Span

MIN_ROWS = 2  # body rows a text table needs
ROW_GAP = 1.5  # font sizes between two rows of a text table
EDGE = 2.0  # points between the left edges of two rows
MAX_HEADING_WORDS = 4
CELL_GAP = "\t"  # the page reader's mark for a column gap

_AMOUNT = re.compile(
    r"[\d.,\s%$\u20ac\u00a3\-+()/:]*|(?:rp|idr|usd|eur|sgd|myr|aud|gbp)\.?[\d.,\s\-]*",
    re.IGNORECASE,
)
_FIELD_ROW = re.compile(r"[ \t]*(?P<label>[^\W\d_][^:\t\n]{0,47}?)(?:[ \t]*:|\t)")
_STREET_NO = re.compile(r"\d+[A-Za-z]?(?:[/-]\d+)?,? [A-Z]")


def table_rows(blocks: Sequence[Block]) -> dict[int, tuple[str, ...]]:
    """Block index to the heading of each of its cells, for every row of a text table; the row
    of headings itself gets empty strings."""
    order = sorted(boxes(blocks).values(), key=lambda box: (box.page, box.index))
    found: dict[int, tuple[str, ...]] = {}
    at = 0
    while at < len(order):
        head = order[at]
        headings = _cells(head)
        if not _heading_row(headings):
            at += 1
            continue
        rows: list[tuple[Box, list[str]]] = []
        last = head
        for box in order[at + 1 :]:
            cells = _cells(box)
            if not _next_row(head, last, box) or len(cells) != len(headings):
                break
            rows.append((box, cells))
            last = box
        if len(rows) < MIN_ROWS or not _columns_fit(headings, [cells for _, cells in rows]):
            at += 1
            continue
        found[head.index] = tuple("" for _ in headings)
        for box, _ in rows:
            found[box.index] = tuple(headings)
        at += len(rows) + 1
    return found


def _cells(box: Box) -> list[str]:
    """The cells of a block of one line; none for a block of several lines."""
    return [cell.strip() for cell in box.lines[0].split(CELL_GAP)] if len(box.lines) == 1 else []


def _heading_row(cells: Sequence[str]) -> bool:
    return (
        len(cells) >= 2
        and all(
            cell and not any(c.isdigit() for c in cell) and len(cell.split()) <= MAX_HEADING_WORDS
            for cell in cells
        )
        and any(column_kind(cell) is not None for cell in cells)
    )


def _next_row(head: Box, last: Box, box: Box) -> bool:
    """Whether `box` is the block directly below `last`, at the left edge of the heading row."""
    gap = box.y0 - last.y1
    return (
        box.page == head.page
        and box.index == last.index + 1
        and abs(box.x0 - head.x0) <= EDGE
        and -OVERLAP * head.size <= gap <= ROW_GAP * head.size
    )


def _columns_fit(headings: Sequence[str], rows: Sequence[Sequence[str]]) -> bool:
    for column, heading in enumerate(headings):
        body = [cells[column] for cells in rows]
        if not heading_cell(heading) and not all(_amount_cell(cell) for cell in body):
            return False  # a heading the rules do not know above cells that are no amounts
        if column_kind(heading) is not None and any(label_kind(cell) is not None for cell in body):
            return False  # a column of labels: a form, not a table
    return True


def _amount_cell(cell: str) -> bool:
    return any(c.isdigit() for c in cell) and _AMOUNT.fullmatch(cell) is not None


def stacked_lines(blocks: Sequence[Block]) -> dict[int, tuple[bool, ...]]:
    """Block index to one flag per line: whether a field row stands directly above or below it;
    only blocks with at least one such line are listed."""
    pages: dict[int, list[Box]] = {}
    for box in boxes(blocks).values():
        pages.setdefault(box.page, []).append(box)
    found: dict[int, tuple[bool, ...]] = {}
    for page in pages.values():
        for box in page:
            flags: list[bool] = []
            for number in range(len(box.lines)):
                near = [box.lines[n] for n in (number - 1, number + 1) if 0 <= n < len(box.lines)]
                if number == 0:
                    near += [o.lines[-1] for o in page if _stacked(o, box)]
                if number == len(box.lines) - 1:
                    near += [o.lines[0] for o in page if _stacked(box, o)]
                flags.append(any(_field_row(line) for line in near))
            if any(flags):
                found[box.index] = tuple(flags)
    return found


def _stacked(upper: Box, lower: Box) -> bool:
    """Whether `lower` stands directly below `upper` at the same left edge."""
    gap = lower.y0 - upper.y1
    return (
        upper.index != lower.index
        and abs(upper.x0 - lower.x0) <= EDGE
        and -OVERLAP * lower.size <= gap <= MAX_GAP * lower.size
    )


def _field_row(line: str) -> bool:
    """A known label followed by a colon or a column gap."""
    found = _FIELD_ROW.match(line)
    return found is not None and label_kind(found.group("label")) is not None


def stack_span(line: str) -> Span | None:
    """The value of a stacked line that starts with a name or address label and one space."""
    if line[:1].isspace():
        return None
    words = line.split(" ")
    for count in (3, 2, 1):
        if len(words) <= count:
            continue
        prefix = " ".join(words[:count])
        kind = phrase_kind(prefix)
        if kind is None or kind[1] != "sure" or kind[0] not in ("PERSON", "ADDRESS"):
            continue
        start = len(prefix) + 1
        value = line_value(line, start)
        span: Span | None = None
        if value is None:
            return None
        if kind[0] == "PERSON":
            span = role_name(line, start) if whole_name(value.text) else None
        elif _STREET_NO.match(value.text) and len(value.text) <= MAX_CHARS:
            span = Span(value.start, value.end, "ADDRESS", SCORE_LABEL, "rules")
        return span if span is not None and _only_fields_follow(line[span.end :]) else None
    return None


def _only_fields_follow(rest: str) -> bool:
    """Nothing follows the value, or only cells that each start with a known label."""
    if not rest.strip():
        return True
    cells = [cell for cell in rest.split(CELL_GAP) if cell.strip()]
    return rest.startswith(CELL_GAP) and all(_label_led(cell) for cell in cells)


def _label_led(cell: str) -> bool:
    words = cell.strip().split(" ")
    return any(
        label_kind(" ".join(words[:count])) is not None
        for count in (1, 2, 3)
        if len(words) >= count
    )
