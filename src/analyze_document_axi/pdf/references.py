"""Reference lists and their entries: rule R of the change `add-footnotes-references`.

Imports the contracts only. Nothing but `kind` and `reference` of a block changes.

Rule R7 of the change `fix-ieee-paper-layout`: in a labelled list a block set in another size than
the first block of the list (sizes in steps of half a point) and without a label line stays out of
the list, so a paragraph after the last entry (an author biography) is not taken for its tail.
"""

import re
from collections.abc import Sequence

from analyze_document_axi.contracts import Block, PageRecord, ReferenceStart

# The heading of a list, optionally after a section number (full match on the stripped text).
HEAD = re.compile(
    r"\W*(?:(?:\d+|[A-Z])(?:\.\d+)*\.?\s+)?"
    r"(references|bibliography|works cited|literature cited)\W*",
    re.IGNORECASE,
)
# A label at the start of a left-stripped line: "[12]", "[Knu84]" (group 1) or "12." (group 2).
LABEL = re.compile(r"\[([^\]\s]{1,12})\]|(\d{1,3})\.(?=\s)")
# Points a block's left edge may lie right of the column's left edge and still start an entry.
EDGE = 2.0
_DIGITS = re.compile(r"\d+")


def _is_head(block: Block) -> bool:
    return (
        block["kind"] in ("heading", "text")
        and not block["furniture"]
        and block["lines"] == 1
        and HEAD.fullmatch(block["text"].strip()) is not None
    )


def _region(blocks: Sequence[Block], head: int) -> tuple[list[Block], int]:
    """Rule R2: the `text` blocks after `blocks[head]` and the index where the walk goes on."""
    region: list[Block] = []
    i = head + 1
    while i < len(blocks):
        block = blocks[i]
        if block["kind"] == "heading" and not block["furniture"]:
            break
        if block["kind"] == "text" and not block["furniture"]:
            region.append(block)
        i += 1
    return region, i


def _label(line: str) -> str | None:
    match = LABEL.match(line.lstrip())
    if match is None:
        return None
    return match.group(1) or match.group(2)


def _labelled_starts(
    block: Block, entry: int, last_number: int | None
) -> tuple[list[ReferenceStart], int, int | None]:
    """Rule R4 for one block; returns its starts, the entry counter and the last numeric label."""
    starts: list[ReferenceStart] = []
    for line_no, line in enumerate(block["text"].split("\n")):
        label = _label(line)
        if label is None:
            continue
        if _DIGITS.fullmatch(label):
            if last_number is not None and int(label) != last_number + 1:
                continue
            last_number = int(label)
        entry += 1
        starts.append({"line": line_no, "entry": entry, "label": label})
    return starts, entry, last_number


def _size(block: Block) -> float:
    """The font size in steps of half a point."""
    return round(block["font"]["size"] * 2) / 2


def _in_list_size(region: list[Block]) -> list[Block]:
    """Rule R7: drop the blocks of another size in which no line starts with a label."""
    size = _size(region[0])
    return [
        b
        for b in region
        if _size(b) == size or any(_label(line) is not None for line in b["text"].split("\n"))
    ]


def _half(block: Block, widths: dict[int, float | None]) -> bool:
    width = widths.get(block["page"])
    return width is not None and block["bbox"][0] >= width / 2


def add_references(pages: Sequence[PageRecord], blocks: list[Block]) -> None:
    """Rule R, in place; call after `add_footnotes`."""
    widths = {p["page"]: p["width"] for p in pages}
    entry = 0
    i = 0
    while i < len(blocks):
        if not _is_head(blocks[i]):
            i += 1
            continue
        region, i = _region(blocks, i)
        if region:
            entry = _mark_list(region, entry, widths)


def _mark_list(region: list[Block], entry: int, widths: dict[int, float | None]) -> int:
    """Rules R3 to R7 for one list; returns the entry counter after it."""
    labelled = _label(region[0]["text"].split("\n")[0]) is not None
    if labelled:
        region = _in_list_size(region)
    left: dict[tuple[int, bool], float] = {}
    if not labelled:
        for block in region:
            key = (block["page"], _half(block, widths))
            left[key] = min(left.get(key, block["bbox"][0]), block["bbox"][0])
    last_number: int | None = None
    current: int | None = None  # the last entry started in this list
    for block in region:
        if labelled:
            starts, entry, last_number = _labelled_starts(block, entry, last_number)
        elif block["bbox"][0] <= left[(block["page"], _half(block, widths))] + EDGE:
            entry += 1
            starts = [ReferenceStart(line=0, entry=entry, label=None)]
        else:
            starts = []
        if starts and starts[0]["line"] == 0:
            first = starts[0]["entry"]
        elif current is not None:
            first = current
        elif starts:
            first = starts[0]["entry"]
        else:
            continue  # before the first entry of the list
        block["kind"] = "reference"
        block["reference"] = {"entry": first, "starts": starts}
        if starts:
            current = starts[-1]["entry"]
    return entry
