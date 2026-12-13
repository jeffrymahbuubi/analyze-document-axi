"""Figure rules F2 to F6: graphics, pieces and barriers, sides, growing, validity.

Everything is built from boxes and hand-made blocks; no PDF is read. Invented data only.
"""

import random
import time
from collections.abc import Collection, Sequence
from pathlib import Path

from analyze_document_axi.contracts import Block
from analyze_document_axi.pdf.figure_regions import (
    EDGE,
    JOIN,
    MAX_GAP,
    MIN_FIGURE,
    MIN_GRAPHIC,
    SIDE_GAP,
    Box,
    Piece,
    Region,
    merge_graphics,
    side_region,
    split_page,
)
from analyze_document_axi.pdf.reader import read_pdf
from helpers import Text, make_block, make_pdf

W, H = 432.0, 648.0


def graphics(*boxes: Box, drawings: bool = True) -> list[Piece]:
    return merge_graphics([] if drawings else list(boxes), list(boxes) if drawings else [], W, H)


def block(
    order: int, box: Box, text: str = "words", *, size: float = 10, kind: str = "text"
) -> Block:
    made = make_block(1, order, text, bbox=box, size=size, mono=kind == "code")
    made["kind"] = "code" if kind == "code" else made["kind"]
    if kind == "table":
        made["kind"] = "table"
    return made


# ---- F2: clusters -------------------------------------------------------------------------------


def test_boxes_within_join_merge_and_farther_ones_do_not() -> None:
    near = graphics((10, 10, 50, 50), (53, 10, 90, 50))
    assert [p.box for p in near] == [(10, 10, 90, 50)]
    far = graphics((10, 10, 50, 50), (56, 10, 90, 50))
    assert len(far) == 2
    assert 3 <= JOIN < 6  # the two cases above straddle the constant


def test_join_needs_both_axes() -> None:
    pieces = graphics((10, 10, 50, 50), (53, 70, 90, 110))
    assert len(pieces) == 2


def test_a_chain_of_boxes_merges_whatever_the_order() -> None:
    chain: list[Box] = [(10 + 23 * i, 10, 30 + 23 * i, 40) for i in range(8)]
    expected = graphics(*chain)
    assert [p.box for p in expected] == [(10, 10, 30 + 23 * 7, 40)]
    for seed in range(5):
        shuffled = chain[:]
        random.Random(seed).shuffle(shuffled)  # noqa: S311
        assert graphics(*shuffled) == expected


def test_union_boxes_merge_again() -> None:
    # c is near the union of a, m and b but near none of them alone: a closure, not one pass
    a, m, b, c = (0, 0, 10, 10), (8, 8, 14, 24), (12, 22, 22, 30), (26, 12, 30, 16)
    assert [p.box for p in graphics(a, m, b)] == [(0, 0, 22, 30)]
    assert [p.box for p in graphics(c, a, b, m)] == [(0, 0, 30, 30)]
    assert len(graphics(a, b, c)) == 3  # without the bridge nothing joins


def test_tags_are_united() -> None:
    pieces = merge_graphics([(10, 10, 50, 50)], [(52, 20, 80, 40)], W, H)
    assert len(pieces) == 1
    assert pieces[0].tags == {"image", "drawing"}
    alone = merge_graphics([(10, 10, 50, 50)], [], W, H)
    assert alone[0].tags == {"image"}


def test_a_drawing_covering_most_of_the_page_is_no_graphic() -> None:
    background = (0.0, 0.0, W, 0.6 * H)
    assert graphics(background) == []
    # the same box as an image is kept: a cover picture is a figure
    assert len(graphics(background, drawings=False)) == 1
    # and a drawing below the share stays
    assert len(graphics((0.0, 0.0, W, 0.4 * H))) == 1


def test_a_thin_line_is_no_graphic() -> None:
    assert graphics((10, 10, 200, 10.5)) == []
    assert graphics((10, 10, 10 + MIN_GRAPHIC - 0.1, 100)) == []
    assert len(graphics((10, 10, 10 + MIN_GRAPHIC, 100))) == 1


def test_thin_lines_merge_into_a_graphic() -> None:
    lines: list[Box] = [(10, 10, 200, 10.5), (10, 40, 200, 40.5), (10, 10, 10.5, 40.5)]
    assert graphics(*lines) == [Piece((10, 10, 200, 40.5), frozenset({"drawing"}))]


def test_identical_boxes_count_once() -> None:
    assert len(graphics(*([(10, 10, 50, 50)] * 5))) == 1


def test_five_thousand_boxes_are_clustered_quickly() -> None:
    grid: list[Box] = []
    for row in range(50):
        for col in range(100):
            x, y = 10 + col * 4.0, 10 + row * 11.0
            grid.append((x, y, x + 2.0, y + 6.0))  # 2 pt gaps on x merge a row; rows 5 pt apart
    random.Random(1).shuffle(grid)  # noqa: S311
    started = time.perf_counter()
    pieces = merge_graphics([], grid, 1000.0, 1000.0)
    assert time.perf_counter() - started < 2.0
    assert len(pieces) == 50  # one graphic per row
    spaced = [(x * 9.0, y * 9.0, x * 9.0 + 3, y * 9.0 + 3) for x in range(70) for y in range(72)]
    started = time.perf_counter()
    assert len(merge_graphics([], spaced, 1000.0, 1000.0)) == 5040
    assert time.perf_counter() - started < 2.0


def test_thousands_of_overlapping_lines_are_clustered_quickly() -> None:
    hatching: list[Box] = [(10.0, 10 + 0.1 * i, 400.0, 10.5 + 0.1 * i) for i in range(5000)]
    started = time.perf_counter()
    pieces = merge_graphics([], hatching, 1000.0, 1000.0)
    assert time.perf_counter() - started < 2.0
    assert len(pieces) == 1


# ---- F3: pieces and barriers --------------------------------------------------------------------


def split(blocks: list[Block], *boxes: Box, body: float | None = 10, named: Collection[int] = ()):
    return split_page(blocks, graphics(*boxes), body, named)


def test_small_text_next_to_a_graphic_is_a_piece_and_body_text_a_barrier() -> None:
    label = block(0, (300, 100, 340, 108), "label", size=7)
    prose = block(1, (72, 300, 360, 340), "a paragraph")
    pieces, barriers = split([label, prose], (72, 80, 280, 200))
    assert [p.box for p in pieces] == [(72, 80, 280, 200), (300, 100, 340, 108)]
    assert barriers == [(1, (72, 300, 360, 340))]


def test_larger_text_below_heading_size_is_no_figure_text() -> None:
    # 11 pt in a 10 pt body is another size, but 11.5 reaches the heading ratio
    assert len(split([block(0, (300, 100, 340, 108), size=11)], (72, 80, 280, 200))[0]) == 2
    assert len(split([block(0, (300, 100, 340, 108), size=11.5)], (72, 80, 280, 200))[0]) == 1


def test_code_inside_a_graphic_is_a_piece() -> None:
    code = block(0, (90, 100, 250, 140), "x = 1", kind="code")
    pieces, barriers = split([code], (72, 80, 280, 200))
    assert len(pieces) == 2 and barriers == []
    outside = block(0, (90, 300, 250, 340), "x = 1", kind="code")
    assert split([outside], (72, 80, 280, 200))[1] == [(0, (90, 300, 250, 340))]


def test_text_half_inside_a_graphic_is_a_piece() -> None:
    inside = block(0, (72, 150, 272, 250), "half in")  # 50 of 100 pt inside: exactly half
    assert split([inside], (72, 80, 280, 200))[1] == []
    mostly_out = block(0, (72, 160, 272, 280), "mostly out")  # 40 of 120 pt inside
    assert len(split([mostly_out], (72, 80, 280, 200))[1]) == 1


def test_text_inside_a_small_graphic_stays_a_barrier() -> None:
    near = block(0, (72, 80, 90, 90), "x")
    assert len(split([near], (72, 80, 90, 95))[1]) == 1  # the graphic is below MIN_FIGURE


def test_captions_are_barriers_even_in_a_small_font() -> None:
    caption = block(0, (300, 100, 340, 108), "Figure 1: x", size=7)
    caption["kind"] = "caption"
    assert split([caption], (72, 80, 280, 200))[1] == [(0, (300, 100, 340, 108))]


def test_tables_are_pieces_unless_named() -> None:
    tab = block(0, (72, 300, 360, 340), "t", kind="table")
    assert len(split([tab], (72, 80, 280, 200))[0]) == 2
    pieces, barriers = split([tab], (72, 80, 280, 200), named={0})
    assert len(pieces) == 1 and barriers == [(0, (72, 300, 360, 340))]


def test_without_a_body_size_only_graphics_hold_text() -> None:
    label = block(0, (300, 100, 340, 108), "label", size=7)
    assert len(split([label], (72, 80, 280, 200), body=None)[1]) == 1


# ---- F4 to F6: sides, grow, valid ---------------------------------------------------------------

CAP: tuple[int, Box] = (0, (72, 300, 360, 312))
UNDER: tuple[int, Box] = (0, (72, 100, 360, 112))


def above(
    pieces: list[Piece],
    barriers: Sequence[tuple[int, Box]] = (),
    caption: tuple[int, Box] = CAP,
) -> Region | None:
    return side_region(pieces, barriers, caption, "above", range(len(pieces)), H)


def below(
    pieces: list[Piece],
    barriers: Sequence[tuple[int, Box]] = (),
    caption: tuple[int, Box] = UNDER,
) -> Region | None:
    return side_region(pieces, barriers, caption, "below", range(len(pieces)), H)


def piece(box: Box) -> Piece:
    return Piece(box, frozenset({"drawing"}))


def test_region_above_a_caption() -> None:
    region = above([piece((72, 150, 300, 290))])
    assert region is not None and region.box == (72, 150, 300, 290)
    assert above([piece((72, 150, 300, 290))], caption=(0, (72, 100, 360, 112))) is None


def test_region_below_a_caption() -> None:
    region = below([piece((72, 130, 300, 280))])
    assert region is not None and region.box == (72, 130, 300, 280)
    assert below([piece((72, 130, 300, 280))], caption=(0, (72, 400, 360, 412))) is None


def test_a_piece_above_the_gap_limit_does_not_join() -> None:
    near = above([piece((72, 150, 300, 300 - MAX_GAP + 5))])  # 35 pt from the caption
    assert near is not None
    far = above([piece((72, 150, 300, 300 - MAX_GAP - 5))])  # 45 pt
    assert far is None


def test_the_gap_to_the_region_is_checked_for_the_next_piece() -> None:
    lower, upper = piece((72, 200, 300, 290)), piece((72, 120, 300, 200 - MAX_GAP + 5))
    region = above([lower, upper])
    assert region is not None and region.box[1] == 120
    region = above([lower, piece((72, 100, 300, 200 - MAX_GAP - 5))])
    assert region is not None and region.box[1] == 200


def test_a_piece_beside_the_region_joins_only_within_the_side_gap_or_the_caption_width() -> None:
    base = piece((100, 150, 200, 290))
    beside = piece((200 + SIDE_GAP - 2, 150, 260, 290))  # within SIDE_GAP of the region
    region = above([base, beside], caption=(0, (72, 300, 200, 312)))
    assert region is not None and region.box[2] == 260
    wide = piece((200 + SIDE_GAP + 2, 150, 260, 290))
    region = above([base, wide], caption=(0, (72, 300, 200, 312)))
    assert region is not None and region.box[2] == 200  # 12 pt away and outside the caption
    # the same piece overlaps a caption that is wide enough
    region = above([base, wide], caption=(0, (72, 300, 300, 312)))
    assert region is not None and region.box[2] == 260


def test_a_piece_beside_the_caption_alone_does_not_start_a_region() -> None:
    assert above([piece((300, 150, 400, 290))], caption=(0, (72, 300, 200, 312))) is None


def test_a_region_of_15_by_60_points_is_not_valid() -> None:
    assert above([piece((72, 230, 87, 290))]) is None
    assert MIN_FIGURE > 15
    assert above([piece((72, 230, 92, 290))]) is not None  # 20 by 60


def test_a_region_needs_a_graphic() -> None:
    assert above([Piece((72, 150, 300, 290))]) is None  # figure text alone
    with_text = above([piece((72, 150, 300, 250)), Piece((72, 255, 300, 290))])
    assert with_text is not None and with_text.box[3] == 290


def test_a_barrier_ends_the_region_above() -> None:
    barriers = [(1, (72, 200, 360, 240))]
    region = above([piece((72, 150, 300, 190)), piece((72, 250, 300, 290))], barriers)
    assert region is not None and region.box == (72, 250, 300, 290)
    # a barrier that does not overlap the caption horizontally is no limit
    aside = [(1, (400, 200, 430, 240))]
    region = above([piece((72, 150, 300, 215)), piece((72, 250, 300, 290))], aside)
    assert region is not None and region.box[1] == 150


def test_a_barrier_ends_the_region_below() -> None:
    barriers = [(1, (72, 200, 360, 240))]
    region = below([piece((72, 120, 300, 150)), piece((72, 250, 300, 290))], barriers)
    assert region is not None and region.box == (72, 120, 300, 150)


def test_the_caption_is_no_barrier_of_itself() -> None:
    barriers = [(0, (72, 100, 360, 112))]
    assert below([piece((72, 130, 300, 280))], barriers) is not None


def test_taken_pieces_are_not_free() -> None:
    pieces = [piece((72, 150, 300, 290))]
    assert side_region(pieces, [], CAP, "above", [], H) is None
    assert side_region(pieces, [], CAP, "above", [0], H) is not None


def test_tags_of_the_region() -> None:
    pieces = [
        Piece((72, 150, 300, 220), frozenset({"image"})),
        Piece((72, 225, 300, 290), frozenset({"drawing"})),
    ]
    region = above(pieces)
    assert region is not None and region.tags == {"image", "drawing"}
    assert sorted(region.members) == [0, 1]


def test_pieces_on_the_far_side_of_the_caption_edge_are_not_in_the_pool() -> None:
    assert above([piece((72, 330, 300, 400))]) is None
    assert below([piece((72, 20, 300, 90))]) is None
    assert EDGE > 0


def test_rectangles_of_a_drawn_pdf_form_one_region(tmp_path: Path) -> None:
    runs = [
        Text(72, 80, "A paragraph of plain prose."),
        Text(72, 190, "Figure 2.1: State diagram."),
    ]
    path = make_pdf(
        tmp_path / "d.pdf", [runs], rects=[[(100, 120, 160, 160), (170, 120, 230, 160)]]
    )
    raw = read_pdf(path).pages[0]
    pieces = merge_graphics([], raw.drawings, raw.width, raw.height)
    assert len(pieces) == 2  # 10 pt apart: two graphics
    region = side_region(pieces, [], (0, (72, 178, 360, 190)), "above", range(2), raw.height)
    assert region is not None
    assert all(abs(a - b) <= 1 for a, b in zip(region.box, (100, 120, 230, 160), strict=True))
    assert region.tags == {"drawing"}
