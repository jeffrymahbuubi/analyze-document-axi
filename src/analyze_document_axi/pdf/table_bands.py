"""Rule N of add-word-table-rules: text lines inside a cell or column, and "not a wrap".

A wrapped line is full: the first word of the next line did not fit behind it. When it would have
fit with half a text height to spare, the author broke the line, so the lines are entries and not
one wrapped text. The helpers here read lines, words and widths of `Piece`s; a ruled grid (R8,
`table_rulings.py`) and a frame of horizontal lines (B5, `table_hrules.py`) both use them. Pure
functions of geometry and text; no PDF library.
"""

import statistics
from collections.abc import Sequence
from itertools import pairwise

from analyze_document_axi.pdf.table_grid import NUMERIC, PLACEHOLDER
from analyze_document_axi.pdf.table_rows import Piece

LINE_STEP = 0.5  # a fragment starts a new line below this share of the smaller text height
SPACE = 0.25  # width of the space before the next word, in font sizes
FREE_MARGIN = 0.5  # room that must be left over for a break not to be a wrap, in font sizes
RUNNING_WORDS = 4  # median words per line of running text

Line = list[Piece]


def lines_of(pieces: Sequence[Piece]) -> list[Line]:
    """Group fragments into text lines, top to bottom (the text lines of R5)."""
    lines: list[Line] = []
    previous: Piece | None = None
    for piece in sorted(pieces, key=lambda p: (p.centre, p.x0)):
        if previous is not None and piece.centre - previous.centre <= LINE_STEP * min(
            piece.height, previous.height
        ):
            lines[-1].append(piece)
        else:
            lines.append([piece])
        previous = piece
    return lines


def width(line: Line) -> float:
    """Largest right edge minus smallest left edge (0 for an empty line)."""
    if not line:
        return 0.0
    return max(p.x1 for p in line) - min(p.x0 for p in line)


def line_text(line: Line) -> str:
    """The stripped fragment texts from left to right, joined by one space."""
    return " ".join(p.line.text.strip() for p in sorted(line, key=lambda p: p.x0))


def free_break(upper: Line, lower: Line, inner: float) -> bool:
    """True when the first word of `lower` would have fit behind `upper` with room to spare.

    The word's width is estimated from the average character width of its line.
    """
    text = line_text(lower).strip()
    if not upper or not text:
        return False
    word = text.split()[0]
    word_width = width(lower) * len(word) / len(text)
    size = upper[0].line.size
    return width(upper) + SPACE * size + word_width <= inner - FREE_MARGIN * size


def numeric_lines(lines: Sequence[Line]) -> bool:
    """At least two lines, each a number or a placeholder, at least one of them a number."""
    if len(lines) < 2:
        return False
    texts = [line_text(line).strip() for line in lines]
    if not all(NUMERIC.fullmatch(t) or PLACEHOLDER.fullmatch(t) for t in texts):
        return False
    return any(NUMERIC.fullmatch(t) for t in texts)


def same_rows(cells: Sequence[Sequence[Line]], min_lines: int) -> bool:
    """At least two cells holding the same number (>= `min_lines`) of lines, side by side."""
    if len(cells) < 2:
        return False
    count = len(cells[0])
    if count < min_lines or any(len(cell) != count for cell in cells):
        return False
    for number in range(count):
        first = cells[0][number][0]
        for cell in cells[1:]:
            other = cell[number][0]
            if abs(other.centre - first.centre) > LINE_STEP * min(first.height, other.height):
                return False
    return True


def any_free(cells: Sequence[Sequence[Line]], inner: Sequence[float]) -> bool:
    """Some neighbouring pair of lines of some cell is a free break against that cell's room."""
    return any(
        free_break(upper, lower, room)
        for cell, room in zip(cells, inner, strict=True)
        for upper, lower in pairwise(cell)
    )


def running_text(lines: Sequence[Line], inner: float) -> bool:
    """Two or more lines, every break a wrap, a median of `RUNNING_WORDS` words or more."""
    if len(lines) < 2:
        return False
    if any(free_break(upper, lower, inner) for upper, lower in pairwise(lines)):
        return False
    words = [len(line_text(line).split()) for line in lines]
    return statistics.median(words) >= RUNNING_WORDS
