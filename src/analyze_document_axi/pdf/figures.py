"""Figure and caption blocks: rules C, T and F of the change add-figures-captions.

`add_figures` runs after block formation and before the structure pass. It marks caption blocks,
links table captions to the table they name, finds the region of every captioned figure, adds a
`figure` block for each region and for each large uncaptioned image, and links both ways. It reads
the page boxes `read_pdf` gave (`RawPage.images` and `drawings`); it imports no PDF library.
"""

from collections.abc import Sequence
from dataclasses import dataclass, field

from analyze_document_axi.contracts import (
    Block,
    CaptionInfo,
    FigureInfo,
    Graphics,
    PageRecord,
    block_id,
)
from analyze_document_axi.pdf.captions import (
    body_family,
    caption_info,
    link_listings,
    link_tables,
)
from analyze_document_axi.pdf.figure_regions import (
    EDGE,
    Box,
    Piece,
    Region,
    Side,
    grow,
    merge_graphics,
    side_region,
    split_page,
)
from analyze_document_axi.pdf.reader import RawImage, RawPage
from analyze_document_axi.structure.headings import body_size

REPEAT_PAGES = 3  # an image at the same place on this many pages is page decoration
MIN_IMAGE = 30.0  # pt: both sides of an uncaptioned image that is a figure
ZONE = 0.12  # share of the page height that holds running heads and feet
_ANYWHERE = (float("-inf"), float("inf"))


@dataclass
class _Page:
    number: int
    height: float
    blocks: list[Block]
    images: list[RawImage]  # without page decoration
    pieces: list[Piece]
    barriers: list[tuple[int, Box]]
    free: set[int] = field(default_factory=set[int])


@dataclass
class _Found:
    box: Box
    tags: frozenset[str]
    caption: Block | None


def add_figures(
    pages: list[PageRecord],
    blocks: list[Block],
    raw_pages: Sequence[RawPage],
    pdf_sha256: str,
) -> list[Block]:
    """Rules C, T and F. Returns the new block list; updates `PageRecord.blocks`.

    The input blocks are not changed. Pages without figures keep their blocks as they were.
    """
    body = body_size(blocks)
    family = body_family(blocks, body)
    by_page: dict[int, list[Block]] = {p["page"]: [] for p in pages}
    for block in blocks:
        by_page.setdefault(block["page"], []).append(_classify(block, body, family))

    table_links: list[tuple[Block, Block]] = []
    named: dict[int, set[int]] = {}
    for number, page_blocks in by_page.items():
        links = link_tables(page_blocks)
        named[number] = set(links.values())
        table_links.extend((page_blocks[c], page_blocks[t]) for c, t in links.items())
        listing_links = link_listings(page_blocks)
        table_links.extend((page_blocks[c], page_blocks[t]) for c, t in listing_links.items())

    raw = {r.page: r for r in raw_pages}
    decoration = _decoration(raw_pages)
    contexts: dict[int, _Page] = {}
    for record in pages:
        number = record["page"]
        if record["rotation"] != 0 or number not in raw:
            continue
        contexts[number] = _context(raw[number], by_page[number], body, named[number], decoration)

    found: dict[int, list[_Found]] = {}
    _find_captioned(list(contexts.values()), contexts, found)
    _find_uncaptioned(contexts, found, pages)
    return _assemble(pages, by_page, found, table_links, pdf_sha256)


# ---- rule C and the page contexts ------------------------------------------------------------


def _classify(block: Block, body: float | None, family: str | None) -> Block:
    copy = block.copy()
    info = caption_info(block, body, family)
    if info is not None:
        copy["kind"] = "caption"
        copy["caption"] = info
    return copy


def _image_key(image: RawImage) -> tuple[str, tuple[int, ...]]:
    return image.digest, tuple(round(v) for v in image.bbox)


def _decoration(raw_pages: Sequence[RawPage]) -> set[tuple[str, tuple[int, ...]]]:
    """F1: images whose content and place repeat on `REPEAT_PAGES` or more pages."""
    seen: dict[tuple[str, tuple[int, ...]], set[int]] = {}
    for page in raw_pages:
        for image in page.images:
            seen.setdefault(_image_key(image), set()).add(page.page)
    return {key for key, numbers in seen.items() if len(numbers) >= REPEAT_PAGES}


def _context(
    raw: RawPage,
    blocks: list[Block],
    body: float | None,
    named: set[int],
    decoration: set[tuple[str, tuple[int, ...]]],
) -> _Page:
    images = [image for image in raw.images if _image_key(image) not in decoration]
    graphics = merge_graphics([i.bbox for i in images], raw.drawings, raw.width, raw.height)
    pieces, barriers = split_page(blocks, graphics, body, named)
    return _Page(raw.page, raw.height, blocks, images, pieces, barriers, set(range(len(pieces))))


# ---- F7, F8: captioned figures ---------------------------------------------------------------


def _info(block: Block) -> CaptionInfo:
    info = block.get("caption")
    if info is None:
        raise ValueError("a caption block without caption info")
    return info


def _side(page: _Page, index: int, side: Side, free: set[int]) -> Region | None:
    box = page.blocks[index]["bbox"]
    caption = (index, (box[0], box[1], box[2], box[3]))
    return side_region(page.pieces, page.barriers, caption, side, free, page.height)


def _find_captioned(
    ordered: list[_Page], contexts: dict[int, _Page], found: dict[int, list[_Found]]
) -> None:
    captions = [
        (page, index)
        for page in ordered
        for index, block in enumerate(page.blocks)
        if block["kind"] == "caption" and _info(block)["type"] == "figure"
    ]
    votes = {"above": 0, "below": 0}
    for page, index in captions:
        everything = set(range(len(page.pieces)))
        above = _side(page, index, "above", everything) is not None
        below = _side(page, index, "below", everything) is not None
        if above != below:
            votes["above" if above else "below"] += 1
    side: Side = "above" if votes["above"] >= votes["below"] else "below"

    for page, index in captions:
        target, region = page, _side(page, index, side, page.free)
        if region is None and side == "below":
            target, region = _next_page(page, index, contexts)
        if region is None or target is None:
            continue
        target.free -= set(region.members)
        x0, y0, x1, y1 = region.box
        box = (round(x0, 1), round(y0, 1), round(x1, 1), round(y1, 1))
        found.setdefault(target.number, []).append(_Found(box, region.tags, page.blocks[index]))


def _centred_in(box: Sequence[float], height: float, zone: str) -> bool:
    centre = (box[1] + box[3]) / 2
    return centre >= (1 - ZONE) * height if zone == "bottom" else centre <= ZONE * height


def _next_page(
    page: _Page, index: int, contexts: dict[int, _Page]
) -> tuple[_Page | None, Region | None]:
    """F8: the figure of a caption that ends its page lies on the next page."""
    following = contexts.get(page.number + 1)
    if following is None:
        return None, None
    bottom = page.blocks[index]["bbox"][3]
    for i, block in enumerate(page.blocks):
        if (
            i != index
            and block["bbox"][1] >= bottom - EDGE
            and not _centred_in(block["bbox"], page.height, "bottom")
        ):
            return None, None
    limit = min(
        (box[1] for _, box in following.barriers if not _centred_in(box, following.height, "top")),
        default=following.height,
    )
    pool = [i for i in sorted(following.free) if following.pieces[i].box[3] <= limit + EDGE]
    tops = [following.pieces[i].box[1] for i in pool if following.pieces[i].graphic]
    if not tops:
        return None, None
    return following, grow(following.pieces, pool, min(tops), 1, _ANYWHERE)


# ---- F10: uncaptioned images -----------------------------------------------------------------


def _find_uncaptioned(
    contexts: dict[int, _Page], found: dict[int, list[_Found]], pages: list[PageRecord]
) -> None:
    for record in pages:
        page = contexts.get(record["page"])
        if page is None:
            continue
        regions = found.setdefault(page.number, [])
        for image in page.images:
            x0, y0, x1, y1 = image.bbox
            if x1 - x0 < MIN_IMAGE or y1 - y0 < MIN_IMAGE:
                continue
            if any(
                x0 >= r.box[0] - EDGE
                and y0 >= r.box[1] - EDGE
                and x1 <= r.box[2] + EDGE
                and y1 <= r.box[3] + EDGE
                for r in regions
            ):
                continue
            regions.append(_Found(image.bbox, frozenset({"image"}), None))


# ---- F11: place, ids, links ------------------------------------------------------------------


def _graphics(tags: frozenset[str]) -> Graphics:
    if len(tags) > 1:
        return "mixed"
    return "image" if "image" in tags else "drawing"


def _figure_block(page: int, found: _Found) -> Block:
    caption = found.caption
    info: FigureInfo = {
        "graphics": _graphics(found.tags),
        "name": None if caption is None else _info(caption)["name"],
        "caption": None,
        "caption_page": None,
    }
    return {
        "id": "",
        "page": page,
        "order": 0,
        "kind": "figure",
        "bbox": list(found.box),
        "text": "",
        "lines": 1,
        "font": {"name": "", "size": 0.0, "bold": False, "mono": False},
        "furniture": None,
        "level": None,
        "section": None,
        "whitespace": None,
        "table": None,
        "figure": info,
    }


def _assemble(
    pages: list[PageRecord],
    by_page: dict[int, list[Block]],
    found: dict[int, list[_Found]],
    table_links: list[tuple[Block, Block]],
    pdf_sha256: str,
) -> list[Block]:
    out: list[Block] = []
    pairs: list[tuple[Block, Block]] = []  # (figure block, caption block)
    for record in pages:
        number = record["page"]
        page_blocks = by_page[number]
        for item in sorted(found.get(number, []), key=lambda f: (f.box[1], f.box[0])):
            figure = _figure_block(number, item)
            if item.caption is not None and item.caption["page"] == number:
                at = next(i for i, b in enumerate(page_blocks) if b is item.caption)
            else:
                at = next(
                    (
                        i
                        for i, b in enumerate(page_blocks)
                        if b["kind"] != "figure" and b["bbox"][1] >= item.box[3] - EDGE
                    ),
                    len(page_blocks),
                )
            page_blocks.insert(at, figure)
            if item.caption is not None:
                pairs.append((figure, item.caption))
        for order, block in enumerate(page_blocks):
            block["order"] = order
            block["id"] = block_id(pdf_sha256, number, order, block["bbox"])
        record["blocks"] = len(page_blocks)
        out.extend(page_blocks)
    for figure, caption in pairs:
        info = figure.get("figure")
        if info is None:
            raise ValueError("a figure block without figure info")
        info["caption"], info["caption_page"] = caption["id"], caption["page"]
        target = _info(caption)
        target["target"], target["target_page"] = figure["id"], figure["page"]
    for caption, table in table_links:
        target = _info(caption)
        target["target"], target["target_page"] = table["id"], table["page"]
    return out
