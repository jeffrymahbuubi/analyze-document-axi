"""Captions (rule C), the table they name (rule T) and the code a listing caption names (rule L).

A caption is a `text` block whose first line starts with a label such as `Figure 3`, `Table 2.1`
or `Listing 3.2` and either punctuation or a caption-like font follows. Pure functions over
blocks: no PDF library.
"""

import re
from collections.abc import Sequence

from analyze_document_axi.contracts import Block, CaptionInfo
from analyze_document_axi.pdf.figure_regions import MAX_GAP, rs, x_overlap

# C1: the label at the start of the first line; the number is `3`, `2.1`, `B.1`, `A1`, `S3`.
# A table label may stand in Indonesian, and after a word that says the table goes on.
# After `Table`/`TABLE` (group `tbl`) the number may also be a roman numeral (`II`) that no letter
# or digit follows; the conditional makes any other word fail on a roman numeral.
LABEL = re.compile(
    r"^(?:(?i:continued|lanjutan)\s+(?=(?i:tab)))?"
    r"(?P<word>(?P<tbl>Table|TABLE)|Figure|Fig\.|FIGURE|Tabel|TABEL|Listing|LISTING)\s+"
    r"(?P<number>(?:[A-Z]\.?)?\d+(?:\.\d+)*|(?(tbl)[IVXL]+(?![A-Za-z0-9])|(?!)))"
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


def family(name: str) -> str:
    """C3: the type family of a font name, the name up to the first hyphen."""
    return name.split("-")[0]


def body_family(blocks: Sequence[Block], body: float | None) -> str | None:
    """C3: the family with most characters among the non-code blocks at the body size."""
    if body is None:
        return None
    chars: dict[str, int] = {}
    for block in blocks:
        font = block["font"]
        if block["kind"] == "code" or font["mono"] or rs(font["size"]) != body:
            continue
        name = family(font["name"])
        chars[name] = chars.get(name, 0) + len(block["text"])
    if not chars:
        return None
    return max(chars.items(), key=lambda item: item[1])[0]


def caption_info(
    block: Block, body: float | None, body_family: str | None = None
) -> CaptionInfo | None:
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
        caption_font = (
            block["font"]["bold"]
            or (body is not None and rs(block["font"]["size"]) != body)
            or (body_family is not None and family(block["font"]["name"]) != body_family)
        )
        if not caption_font:
            return None
    word, number = match.group("word"), match.group("number")
    kind = word.lower()
    return {
        "type": "listing"
        if kind.startswith("lis")
        else "table"
        if kind.startswith("tab")
        else "figure",
        "name": f"{word} {number}",
        "number": number,
        "target": None,
        "target_page": None,
    }


def mentions(blocks: Sequence[Block], body: float | None, body_family: str | None) -> set[str]:
    """C5: ids of the blocks that only mention a caption label found in a caption font elsewhere.

    Blocks that `caption_info` accepts are grouped by (type, number). In a group with a member in
    the body font (not bold, body size, body family when one is known) and a member not in it, the
    body-font members are sentences such as `Table 2. summarizes ...`, not captions.
    """
    if body is None:
        return set()
    groups: dict[tuple[str, str], list[tuple[str, bool]]] = {}
    for block in blocks:
        info = caption_info(block, body, body_family)
        if info is None:
            continue
        font = block["font"]
        plain = (
            not font["bold"]
            and rs(font["size"]) == body
            and (body_family is None or family(font["name"]) == body_family)
        )
        groups.setdefault((info["type"], info["number"]), []).append((block["id"], plain))
    found: set[str] = set()
    for members in groups.values():
        if any(plain for _, plain in members) and not all(plain for _, plain in members):
            found.update(ident for ident, plain in members if plain)
    return found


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


def link_listings(page_blocks: Sequence[Block]) -> dict[int, int]:
    """Rule L on the blocks of one page in order: listing-caption index -> code block index.

    Each caption, in block order, takes the nearest code block not yet named that overlaps it
    horizontally and starts within `MAX_GAP` below it; a tie goes to the first block.
    """
    codes = [i for i, block in enumerate(page_blocks) if block["kind"] == "code"]
    named: dict[int, int] = {}
    taken: set[int] = set()
    for index, block in enumerate(page_blocks):
        info = block.get("caption")
        if block["kind"] != "caption" or info is None or info["type"] != "listing":
            continue
        cap = block["bbox"]
        best: tuple[float, int] | None = None
        for c in codes:
            box = page_blocks[c]["bbox"]
            if c in taken or x_overlap(cap, box) <= 0:
                continue
            gap = box[1] - cap[3]
            if MIN_TABLE_GAP <= gap <= MAX_GAP and (best is None or gap < best[0]):
                best = (gap, c)
        if best is not None:
            taken.add(best[1])
            named[index] = best[1]
    return named
