"""Captions (rule C) and the table they name (rule T) of the change add-figures-captions.

A caption is a `text` block whose first line starts with a label such as `Figure 3` or `Table 2.1`
and either punctuation or a caption-like font follows. Pure functions over blocks: no PDF library.
"""

import re
from collections.abc import Sequence

from analyze_document_axi.contracts import Block, CaptionInfo
from analyze_document_axi.pdf.figure_regions import MAX_GAP, rs, x_overlap

# C1: the label at the start of the first line; the number is `3`, `2.1`, `B.1`, `A1`, `S3`.
# A table label may stand in Indonesian, and after a word that says the table goes on.
LABEL = re.compile(
    r"^(?:(?i:continued|lanjutan)\s+(?=(?i:tab)))?"
    r"(Figure|Fig\.|FIGURE|Table|TABLE|Tabel|TABEL)\s+((?:[A-Z]\.?)?\d+(?:\.\d+)*)"
)
# C2: what may follow the number in a strong caption.
_STRONG_TAIL = re.compile(r"\s*[:.|\u2013\u2014](?:\s|$)")
# C2: `(continued)` after the number, or the bare word up to the end of the line.
_GOES_ON = r"(?:continued|cont\.|cont['\u2019]d|lanjutan)"
_CONTINUED_TAIL = re.compile(rf"(?i)\s*(?:[(\[]\s*{_GOES_ON}\s*[)\]]|{_GOES_ON}\s*$)")
# C3: white space and more text after the number.
_WEAK_TAIL = re.compile(r"\s+\S")
# C4: text set smaller than this share of the body size is no caption (it is inside a picture).
MIN_CAPTION_SIZE = 0.6
# T: a table caption names a table whose gap to it is at least this (pt; negative = overlap).
MIN_TABLE_GAP = -2.0


def caption_info(block: Block, body: float | None) -> CaptionInfo | None:
    """Rule C: the caption record of a `text` block, or None when it is no caption."""
    if block["kind"] != "text":
        return None
    first = block["text"].split("\n")[0].strip()
    match = LABEL.match(first)
    if match is None:
        return None
    if body is not None and block["font"]["size"] < MIN_CAPTION_SIZE * body:
        return None
    rest = first[match.end() :]
    strong = (
        rest == ""
        or _STRONG_TAIL.match(rest) is not None
        or _CONTINUED_TAIL.match(rest) is not None
    )
    if not strong:
        if _WEAK_TAIL.match(rest) is None:
            return None
        caption_font = block["font"]["bold"] or (
            body is not None and rs(block["font"]["size"]) != body
        )
        if not caption_font:
            return None
    word, number = match.group(1), match.group(2)
    return {
        "type": "table" if word.lower().startswith("tab") else "figure",
        "name": f"{word} {number}",
        "number": number,
        "target": None,
        "target_page": None,
    }


def link_tables(page_blocks: Sequence[Block]) -> dict[int, int]:
    """Rule T on the blocks of one page in order: table-caption index -> table block index.

    Each caption, in block order, takes the nearest table block not yet named that overlaps it
    horizontally and lies within `MAX_GAP` above or below it; a tie goes to the first block.
    """
    tables = [i for i, block in enumerate(page_blocks) if block["kind"] == "table"]
    named: dict[int, int] = {}
    taken: set[int] = set()
    for index, block in enumerate(page_blocks):
        info = block.get("caption")
        if block["kind"] != "caption" or info is None or info["type"] != "table":
            continue
        cap = block["bbox"]
        best: tuple[float, int] | None = None
        for t in tables:
            if t in taken:
                continue
            box = page_blocks[t]["bbox"]
            if x_overlap(cap, box) <= 0:
                continue
            gap = cap[1] - box[3]
            if gap < MIN_TABLE_GAP:
                gap = box[1] - cap[3]
            if MIN_TABLE_GAP <= gap <= MAX_GAP and (best is None or gap < best[0]):
                best = (gap, t)
        if best is not None:
            taken.add(best[1])
            named[index] = best[1]
    return named
