"""Join the fragments of one printed row into one line (design D1-D7 of join-same-row-lines).

MuPDF starts a new line inside a block when the gap on a baseline is wide, so a row such as
"1.2  Title" or a table row arrives as several `RawLine`s. `join_rows` runs before block formation
and gives back one `RawLine` per row. It only joins neighbours of the text-layer order, never
reorders and never joins lines of different MuPDF blocks. No PDF library is needed here.
"""

from collections.abc import Sequence
from itertools import pairwise

from analyze_document_axi.pdf.reader import RawLine, same_row

WIDE_GAP_EM = 3.0  # a gap of this many font sizes is a column gap: joined with COLUMN_GAP
MAX_BACKSTEP = 1.0  # a fragment may start this many points left of the end of the previous one
COLUMN_LINE_FRACTION = 0.25  # a line counts for the column guard from this share of the page width
MIN_COLUMN_LINES = 3  # lines wholly on each side of the centre that make a page two-column
COLUMN_GAP = "\t"  # a character the text layer never holds, so it always means "gap here"


def column_split(lines: Sequence[RawLine], page_width: float) -> float | None:
    """The centre of the page when it looks two-column, else None (D6)."""
    if page_width <= 0:
        return None
    centre = page_width / 2
    wide = [
        ln for ln in lines if ln.text.strip() and _width(ln) >= COLUMN_LINE_FRACTION * page_width
    ]
    left = sum(1 for ln in wide if ln.bbox[2] <= centre)
    right = sum(1 for ln in wide if ln.bbox[0] >= centre)
    return centre if left >= MIN_COLUMN_LINES and right >= MIN_COLUMN_LINES else None


def join_rows(lines: Sequence[RawLine], page_width: float) -> list[RawLine]:
    """One `RawLine` per printed row; whitespace-only lines are dropped, order is kept (D3)."""
    kept = [ln for ln in lines if ln.text.strip()]
    split = column_split(kept, page_width)
    rows: list[list[RawLine]] = []
    for line in kept:
        if rows and _continues(rows[-1][-1], line, split):
            rows[-1].append(line)
        else:
            rows.append([line])
    return [row[0] if len(row) == 1 else _join(row) for row in rows]


def _width(line: RawLine) -> float:
    return line.bbox[2] - line.bbox[0]


def _continues(last: RawLine, line: RawLine, split: float | None) -> bool:
    if not same_row(last, line) or line.bbox[0] < last.bbox[2] - MAX_BACKSTEP:
        return False
    return split is None or not (last.bbox[2] <= split <= line.bbox[0])


def _join(row: Sequence[RawLine]) -> RawLine:
    code = all(ln.mono for ln in row)
    text = _join_code(row) if code else _join_text(row)
    main = max(row, key=_ink)  # max keeps the first of equal keys
    bbox = (
        min(ln.bbox[0] for ln in row),
        min(ln.bbox[1] for ln in row),
        max(ln.bbox[2] for ln in row),
        max(ln.bbox[3] for ln in row),
    )
    return RawLine(
        text=text,
        bbox=bbox,
        font=main.font,
        size=main.size,
        bold=main.bold,
        mono=code,
        group=main.group,
        rebuilt=code,
    )


def _ink(line: RawLine) -> int:
    return sum(1 for ch in line.text if not ch.isspace())


def _join_text(row: Sequence[RawLine]) -> str:
    text = row[0].text
    for left, right in pairwise(row):
        gap = right.bbox[0] - left.bbox[2]
        sep = COLUMN_GAP if gap >= WIDE_GAP_EM * max(left.size, right.size) else " "
        text = text.rstrip() + sep + right.text.lstrip()
    return text


def _join_code(row: Sequence[RawLine]) -> str:
    chars = sum(len(ln.text) for ln in row)
    char_width = sum(_width(ln) for ln in row) / chars if chars else 0.0
    text = row[0].text
    for left, right in pairwise(row):
        gap = right.bbox[0] - left.bbox[2]
        spaces = max(1, int(gap / char_width + 0.5)) if char_width > 0 else 1
        text += " " * spaces + right.text
    return text
