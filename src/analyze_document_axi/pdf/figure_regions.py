"""Where a figure is: graphics, pieces and barriers, and the region grown from a caption.

Rules F2 to F6 of the change add-figures-captions. Boxes are `(x0, y0, x1, y1)` in PDF points from
the top-left of the page. Pure geometry over boxes and blocks: no PDF library, no model.
"""

from collections.abc import Iterable, Sequence
from dataclasses import dataclass
from typing import Literal

from analyze_document_axi.contracts import Block
from analyze_document_axi.structure.headings import SIZE_RATIO, SIZE_STEP

Box = tuple[float, float, float, float]
Side = Literal["above", "below"]

JOIN = 4.0  # pt: graphics this close on both axes form one graphic
MIN_GRAPHIC = 3.0  # pt: a merged graphic narrower or lower than this is dropped
BACKGROUND_SHARE = 0.5  # a drawing covering this share of the page is its background
MAX_GAP = 40.0  # pt: vertical gap a region bridges
SIDE_GAP = 10.0  # pt: horizontal gap a region bridges
MIN_FIGURE = 20.0  # pt: both sides of a captioned figure region
EDGE = 2.0  # pt: tolerance of an edge
INSIDE_SHARE = 0.5  # of a block's box inside a graphic makes it figure text


def rs(size: float) -> float:
    """A font size rounded to `SIZE_STEP`, as the structure pass compares sizes."""
    return round(size / SIZE_STEP) * SIZE_STEP


def x_overlap(a: Sequence[float], b: Sequence[float]) -> float:
    """Width shared by the x ranges of two boxes (0 or less when they share none)."""
    return min(a[2], b[2]) - max(a[0], b[0])


def y_overlap(a: Sequence[float], b: Sequence[float]) -> float:
    return min(a[3], b[3]) - max(a[1], b[1])


@dataclass(frozen=True)
class Piece:
    """A graphic (`tags` holds `image` and/or `drawing`), figure text or an unnamed table."""

    box: Box
    tags: frozenset[str] = frozenset()

    @property
    def graphic(self) -> bool:
        return bool(self.tags)


@dataclass(frozen=True)
class Region:
    box: Box
    members: tuple[int, ...]  # indices into the page's pieces
    tags: frozenset[str]  # of its graphics


# ---- F2: graphics of a page ------------------------------------------------------------------


def merge_graphics(
    images: Iterable[Box], drawings: Iterable[Box], width: float, height: float
) -> list[Piece]:
    """F2: image and drawing boxes merged where they lie within `JOIN`, as graphic pieces.

    Drawings covering `BACKGROUND_SHARE` of the page are dropped first; results narrower or lower
    than `MIN_GRAPHIC` are dropped last. The result does not depend on the input order.
    """
    page_area = width * height
    items: dict[Box, set[str]] = {}
    for box in images:
        items.setdefault(box, set()).add("image")
    for box in drawings:
        if (box[2] - box[0]) * (box[3] - box[1]) >= BACKGROUND_SHARE * page_area:
            continue
        items.setdefault(box, set()).add("drawing")
    boxes = [(box, frozenset(tags)) for box, tags in items.items()]
    while True:
        merged = _merge_pass(boxes)
        if len(merged) == len(boxes):
            break
        boxes = merged
    return [
        Piece(box, tags)
        for box, tags in sorted(boxes)
        if box[2] - box[0] >= MIN_GRAPHIC and box[3] - box[1] >= MIN_GRAPHIC
    ]


def _near(a: Box, b: Box) -> bool:
    return (
        a[0] - JOIN <= b[2] and b[0] - JOIN <= a[2] and a[1] - JOIN <= b[3] and b[1] - JOIN <= a[3]
    )


def _join(
    a: tuple[Box, frozenset[str]], b: tuple[Box, frozenset[str]]
) -> tuple[Box, frozenset[str]]:
    (p, q), tags = (a[0], b[0]), a[1] | b[1]
    return (min(p[0], q[0]), min(p[1], q[1]), max(p[2], q[2]), max(p[3], q[3])), tags


def _merge_pass(
    boxes: Sequence[tuple[Box, frozenset[str]]],
) -> list[tuple[Box, frozenset[str]]]:
    """One sweep along x: each box absorbs the open boxes near it. Repeat until nothing merges.

    Boxes whose right edge lies more than `JOIN` left of the sweep are closed. A pass that merges
    nothing has compared every pair that can be near, so the repeat ends in a fixed point.
    """
    done: list[tuple[Box, frozenset[str]]] = []
    active: list[tuple[Box, frozenset[str]]] = []
    for item in sorted(boxes):
        left = item[0][0]
        still = []
        for other in active:
            (done if other[0][2] + JOIN < left else still).append(other)
        active = still
        grew = True
        while grew:  # the union may come near boxes that the box alone was not near
            grew = False
            rest: list[tuple[Box, frozenset[str]]] = []
            for other in active:
                if _near(item[0], other[0]):
                    item, grew = _join(item, other), True
                else:
                    rest.append(other)
            active = rest
        active.append(item)
    return done + active


# ---- F3: pieces and barriers -----------------------------------------------------------------


def is_figure_text(block: Block, body: float | None) -> bool:
    """A `text` block in a size other than the body size and below heading size."""
    if block["kind"] != "text" or body is None:
        return False
    size = rs(block["font"]["size"])
    return size != body and size < body * SIZE_RATIO - 1e-9


def _inside_graphic(block: Block, graphics: Sequence[Box]) -> bool:
    """At least `INSIDE_SHARE` of the block's box lies inside one graphic."""
    x0, y0, x1, y1 = block["bbox"]
    area = max(1e-6, (x1 - x0) * (y1 - y0))
    for g in graphics:
        w, h = min(x1, g[2]) - max(x0, g[0]), min(y1, g[3]) - max(y0, g[1])
        if w > 0 and h > 0 and w * h >= INSIDE_SHARE * area:
            return True
    return False


def split_page(
    blocks: Sequence[Block],
    graphics: Sequence[Piece],
    body: float | None,
    named_tables: Iterable[int],
) -> tuple[list[Piece], list[tuple[int, Box]]]:
    """F3: the pieces of a page (graphics first, then blocks in order) and its barriers.

    `blocks` are the page's blocks in order; `named_tables` are the indices of the table blocks a
    table caption names. A barrier is `(block index, box)` of every block that is no piece.
    """
    named = set(named_tables)
    big = [
        g.box
        for g in graphics
        if g.box[2] - g.box[0] >= MIN_FIGURE and g.box[3] - g.box[1] >= MIN_FIGURE
    ]
    pieces = list(graphics)
    barriers: list[tuple[int, Box]] = []
    for index, block in enumerate(blocks):
        box = _box(block["bbox"])
        kind = block["kind"]
        figure_text = is_figure_text(block, body) or (
            kind in ("text", "code") and _inside_graphic(block, big)
        )
        if figure_text or (kind == "table" and index not in named):
            pieces.append(Piece(box))
        else:
            barriers.append((index, box))
    return pieces, barriers


def _box(bbox: Sequence[float]) -> Box:
    return (bbox[0], bbox[1], bbox[2], bbox[3])


# ---- F4 to F6: sides, grow, valid ------------------------------------------------------------


def side_region(
    pieces: Sequence[Piece],
    barriers: Sequence[tuple[int, Box]],
    caption: tuple[int, Box],
    side: Side,
    free: Iterable[int],
    page_height: float,
) -> Region | None:
    """F4 to F6: the valid region above or below a caption from the free pieces, or None.

    `caption` is `(block index, box)`; the caption is no barrier of itself.
    """
    index, c = caption
    free_set = set(free)
    if side == "above":
        limit = max(
            (
                box[3]
                for i, box in barriers
                if i != index and box[3] <= c[1] + EDGE and x_overlap(box, c) > 0
            ),
            default=0.0,
        )
        pool = [
            p
            for p in sorted(free_set)
            if pieces[p].box[3] <= c[1] + EDGE and pieces[p].box[1] >= limit - EDGE
        ]
        return grow(pieces, pool, c[1], -1, (c[0], c[2]))
    limit = min(
        (
            box[1]
            for i, box in barriers
            if i != index and box[1] >= c[3] - EDGE and x_overlap(box, c) > 0
        ),
        default=page_height,
    )
    pool = [
        p
        for p in sorted(free_set)
        if pieces[p].box[1] >= c[3] - EDGE and pieces[p].box[3] <= limit + EDGE
    ]
    return grow(pieces, pool, c[3], 1, (c[0], c[2]))


def grow(
    pieces: Sequence[Piece],
    pool: Sequence[int],
    seed: float,
    direction: Literal[-1, 1],
    x_range: tuple[float, float],
) -> Region | None:
    """F5 and F6: grow a region from `seed` over the pool; None unless it is valid.

    A pool piece joins when its vertical distance to the region (to `seed` while the region is
    empty, `direction` -1 growing up and 1 growing down) is at most `MAX_GAP` and it overlaps
    `x_range` or, once the region exists, the region widened by `SIDE_GAP`.
    """
    joined: list[int] = []
    seen: set[int] = set()
    region: Box | None = None
    changed = True
    while changed:
        changed = False
        for p in pool:
            if p in seen:
                continue
            box = pieces[p].box
            if region is None:
                distance = seed - box[3] if direction < 0 else box[1] - seed
                near_x = min(box[2], x_range[1]) - max(box[0], x_range[0]) > 0
            else:
                distance = max(region[1] - box[3], box[1] - region[3])
                near_x = (
                    min(box[2], x_range[1]) - max(box[0], x_range[0]) > 0
                    or min(box[2], region[2] + SIDE_GAP) - max(box[0], region[0] - SIDE_GAP) > 0
                )
            if distance > MAX_GAP or not near_x:
                continue
            joined.append(p)
            seen.add(p)
            changed = True
            region = (
                box
                if region is None
                else (
                    min(region[0], box[0]),
                    min(region[1], box[1]),
                    max(region[2], box[2]),
                    max(region[3], box[3]),
                )
            )
    if region is None or region[2] - region[0] < MIN_FIGURE or region[3] - region[1] < MIN_FIGURE:
        return None
    tags: frozenset[str] = frozenset()
    for p in joined:
        tags |= pieces[p].tags
    if not tags:
        return None
    return Region(region, tuple(joined), tags)
