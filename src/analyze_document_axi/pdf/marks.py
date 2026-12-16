"""Raised marks of a printed line: rule M of the change `add-footnotes-references`."""

from collections.abc import Mapping, Sequence
from typing import Any, cast

from analyze_document_axi.pdf.raw import RawMark, clean_text

# A mark is at most this share of the size of the longest piece of its line ...
RAISED_SIZE = 0.85
# ... stands at least this many points above that piece's baseline ...
RAISED_RISE = 0.5
# ... and is at most this many characters long.
MAX_MARK = 4


def line_marks(spans: Sequence[Mapping[str, Any]]) -> list[RawMark]:
    """The raised marks among the spans of one MuPDF line (rule M).

    The main piece is the inked span with the most characters (the first on a tie); it is never
    a mark. A line with fewer than two inked spans has none.
    """
    inked = [s for s in spans if str(s["text"]).strip()]
    if len(inked) < 2:
        return []
    main = max(inked, key=lambda s: len(str(s["text"]).strip()))  # first span wins a tie
    main_size = float(main["size"])
    main_base = float(cast(Sequence[float], main["origin"])[1])
    marks: list[RawMark] = []
    for span in inked:
        if span is main:
            continue
        text = str(span["text"]).strip()
        if not 1 <= len(text) <= MAX_MARK:
            continue
        if float(span["size"]) > RAISED_SIZE * main_size:
            continue
        if float(cast(Sequence[float], span["origin"])[1]) > main_base - RAISED_RISE:
            continue
        x0, y0, x1, y1 = (round(float(v), 1) for v in cast(Sequence[float], span["bbox"]))
        marks.append(RawMark(clean_text(text), (x0, y0, x1, y1), span is inked[0]))
    return marks
