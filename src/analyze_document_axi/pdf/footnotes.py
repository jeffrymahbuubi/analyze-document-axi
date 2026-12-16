"""Footnote blocks and the links from their marks: rules N and L of `add-footnotes-references`.

Standard library plus the contracts, the plain records and the body size of the structure pass:
no PDF library. Nothing but `kind`, `footnote` and `notes` of a block changes.
"""

import re
from collections.abc import Sequence

from analyze_document_axi.contracts import Block, NoteLink
from analyze_document_axi.pdf.raw import RawMark
from analyze_document_axi.structure.headings import SIZE_STEP, body_size

# A footnote mark: one to three digits or one to three footnote signs (full match).
MARKER = re.compile(r"\d{1,3}|[*∗†‡§¶‖]{1,3}")  # noqa: RUF001
# A mark is inside a block when the centre of its box lies in the block's box grown by this much.
INSIDE = 1.0
HOST_KINDS = ("text", "heading", "caption")


def _round(size: float) -> float:
    return round(size / SIZE_STEP) * SIZE_STEP


def _inside(mark: RawMark, bbox: Sequence[float]) -> bool:
    cx, cy = (mark.bbox[0] + mark.bbox[2]) / 2, (mark.bbox[1] + mark.bbox[3]) / 2
    return bbox[0] - INSIDE <= cx <= bbox[2] + INSIDE and bbox[1] - INSIDE <= cy <= bbox[3] + INSIDE


def _note_markers(block: Block, marks: Sequence[RawMark]) -> list[str]:
    """Rule N2: the marks that open a line of the block, in reader order, each once."""
    lines = [line.strip() for line in block["text"].split("\n")]
    markers: list[str] = []
    for mark in marks:
        if not mark.lead or not MARKER.fullmatch(mark.text) or mark.text in markers:
            continue
        if _inside(mark, block["bbox"]) and any(line.startswith(mark.text) for line in lines):
            markers.append(mark.text)
    if not markers or not lines[0].startswith(markers[0]):
        return []
    return markers


def add_footnotes(blocks: list[Block], marks: Sequence[Sequence[RawMark]]) -> None:
    """Rules N and L, in place. `marks[i]` are the marks of page `i + 1`."""
    body = body_size(blocks)
    if body is None:
        return
    by_page: dict[int, list[Block]] = {}
    for block in blocks:
        by_page.setdefault(block["page"], []).append(block)
    for page, page_blocks in by_page.items():
        page_marks = marks[page - 1] if 1 <= page <= len(marks) else ()
        if not page_marks:
            continue
        for block in page_blocks:  # N1 to N3
            if (
                block["kind"] != "text"
                or block["furniture"]
                or _round(block["font"]["size"]) >= body
            ):
                continue
            markers = _note_markers(block, page_marks)
            if markers:
                block["kind"] = "footnote"
                block["footnote"] = {"markers": markers}
        _link_marks(page, page_blocks, page_marks)


def _link_marks(page: int, page_blocks: list[Block], page_marks: Sequence[RawMark]) -> None:
    """Rules L1 and L2 for one page."""
    targets: dict[str, Block] = {}  # marker -> first footnote block of the page that holds it
    for block in page_blocks:
        info = block.get("footnote")
        if block["kind"] == "footnote" and info:
            for marker in info["markers"]:
                targets.setdefault(marker, block)
    if not targets:
        return
    hosts = [b for b in page_blocks if b["kind"] in HOST_KINDS and not b["furniture"]]
    for mark in page_marks:
        if mark.lead or not MARKER.fullmatch(mark.text) or mark.text not in targets:
            continue
        link: NoteLink = {
            "marker": mark.text,
            "target": targets[mark.text]["id"],
            "target_page": page,
        }
        for host in hosts:
            if not _inside(mark, host["bbox"]):
                continue
            notes = host.setdefault("notes", [])
            if not any(
                n["marker"] == link["marker"] and n["target"] == link["target"] for n in notes
            ):
                notes.append(link)
