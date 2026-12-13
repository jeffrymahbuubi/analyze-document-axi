"""`add_figures`: figure blocks, places, links and invariants, on hand-built blocks and `RawPage`s
and, in the last group, on PDFs drawn with `make_pdf(images=, rects=)`. Invented data only."""

import copy
from collections.abc import Sequence
from dataclasses import dataclass, field
from pathlib import Path

from analyze_document_axi.contracts import (
    Block,
    BlockKind,
    CaptionInfo,
    FigureInfo,
    PageRecord,
    block_id,
)
from analyze_document_axi.pdf import extract_pdf
from analyze_document_axi.pdf.figures import add_figures
from analyze_document_axi.pdf.reader import RawImage, RawPage
from analyze_document_axi.store import file_sha256
from helpers import Picture, Text, make_block, make_pdf

SHA = "0" * 64  # the file hash `make_block` uses for its ids
W, H = 432.0, 648.0
Box = tuple[float, float, float, float]
Blk = tuple[str, Box, float, bool, BlockKind]
Img = tuple[Box, str]
PROSE = "A paragraph of plain prose that sets the body size of the document " * 2
SENTENCE = "A paragraph of plain prose that sets the body size."


@dataclass
class Spec:
    """One page: its blocks in reading order, images (box, digest), drawing boxes, rotation."""

    blocks: list[Blk] = field(default_factory=list[Blk])
    images: list[Img] = field(default_factory=list[Img])
    drawings: list[Box] = field(default_factory=list[Box])
    rotation: int = 0


def para(top: float, bottom: float | None = None) -> Blk:
    return (PROSE, (72.0, top, 360.0, bottom or top + 30), 10.0, False, "text")


def line(text: str, top: float, *, x0: float = 72.0, x1: float = 360.0, bold: bool = False) -> Blk:
    return (text, (x0, top, x1, top + 12), 10.0, bold, "text")


def small(text: str, box: Box) -> Blk:
    return (text, box, 7.0, False, "text")


def img(box: Box, digest: str = "d1") -> Img:
    return box, digest


def build(specs: Sequence[Spec]) -> tuple[list[PageRecord], list[Block], list[RawPage]]:
    pages: list[PageRecord] = []
    blocks: list[Block] = []
    raws: list[RawPage] = []
    for number, spec in enumerate(specs, start=1):
        for order, (text, box, size, bold, kind) in enumerate(spec.blocks):
            block = make_block(number, order, text, bbox=box, size=size, bold=bold)
            block["kind"] = kind
            blocks.append(block)
        page: PageRecord = {
            "page": number,
            "label": None,
            "width": W,
            "height": H,
            "rotation": spec.rotation,
            "blocks": len(spec.blocks),
        }
        pages.append(page)
        images = [RawImage(box, digest) for box, digest in spec.images]
        raws.append(RawPage(number, None, W, H, spec.rotation, [], [], images, spec.drawings))
    return pages, blocks, raws


def run(*specs: Spec) -> list[Block]:
    pages, blocks, raws = build(specs)
    return add_figures(pages, blocks, raws, SHA)


def kinds(blocks: Sequence[Block], page: int = 1) -> list[str]:
    return [b["kind"] for b in blocks if b["page"] == page]


def figures(blocks: Sequence[Block]) -> list[Block]:
    return [b for b in blocks if b["kind"] == "figure"]


def by_text(blocks: Sequence[Block], start: str) -> Block:
    return next(b for b in blocks if b["text"].startswith(start))


def fig(block: Block) -> FigureInfo:
    info = block.get("figure")
    assert info is not None
    return info


def cap(block: Block) -> CaptionInfo:
    info = block.get("caption")
    assert info is not None
    return info


def target_of(blocks: Sequence[Block], start: str) -> tuple[str | None, int | None]:
    info = cap(by_text(blocks, start))
    return info["target"], info["target_page"]


# ---- A figure block marks where a figure is -----------------------------------------------------


def test_image_with_a_caption() -> None:
    page = Spec([para(40), line("Figure 1: Overview", 270), para(300)], [img((100, 120, 300, 260))])
    out = run(page)
    assert kinds(out) == ["text", "figure", "caption", "text"]
    figure, caption = out[1], out[2]
    assert figure["bbox"] == [100, 120, 300, 260]
    assert figure["text"] == "" and figure["lines"] == 1
    want = {"graphics": "image", "name": "Figure 1", "caption": caption["id"], "caption_page": 1}
    assert fig(figure) == want
    assert cap(caption) == {
        "type": "figure",
        "name": "Figure 1",
        "number": "1",
        "target": figure["id"],
        "target_page": 1,
    }
    assert caption["text"] == "Figure 1: Overview" and caption["bbox"] == [72, 270, 360, 282]
    assert figure["font"] == {"name": "", "size": 0.0, "bold": False, "mono": False}
    assert (figure["furniture"], figure["level"], figure["section"]) == (None, None, None)
    assert (figure["whitespace"], figure["table"], "caption" in figure) == (None, None, False)
    assert all("figure" not in b for b in out if b["kind"] != "figure")


def test_citation_of_a_figure() -> None:
    out = run(Spec([para(40), line("Figure 2: Results", 360)], [img((100, 150, 400, 350))]))
    figure = figures(out)[0]
    assert (figure["page"], figure["text"]) == (1, "")
    assert all(abs(a - b) <= 2 for a, b in zip(figure["bbox"], [100, 150, 400, 350], strict=True))


def test_vector_diagram() -> None:
    boxes: list[Box] = [(100, 120, 160, 160), (200, 120, 260, 160), (160, 138, 200, 142)]
    out = run(Spec([para(40), line("Figure 2.1: State diagram.", 180)], drawings=boxes))
    assert fig(figures(out)[0])["graphics"] == "drawing"
    assert figures(out)[0]["bbox"] == [100, 120, 260, 160]


def test_chart_with_a_picture_inside() -> None:
    page = Spec(
        [para(40), line("Figure 3 Example", 270, bold=True)],
        [img((120, 150, 240, 230))],
        [(100, 120, 110, 260), (250, 120, 260, 260)],
    )
    figure = figures(run(page))[0]
    assert fig(figure)["graphics"] == "mixed"
    assert figure["bbox"] == [100, 120, 260, 260]


# ---- Figure blocks take a place among the blocks of their page ----------------------------------


def test_figure_before_its_caption() -> None:
    page = Spec([para(40), line("Figure 1: Overview", 270), para(300)], [img((100, 120, 300, 260))])
    out = run(page)
    assert kinds(out) == ["text", "figure", "caption", "text"]
    assert [b["order"] for b in out] == [0, 1, 2, 3]


def test_image_without_a_caption_between_paragraphs() -> None:
    out = run(Spec([para(40), para(300)], [img((81, 200, 351, 254))]))  # a formula set as an image
    assert kinds(out) == ["text", "figure", "text"]


def test_figure_below_the_last_block_goes_last() -> None:
    assert kinds(run(Spec([para(40)], [img((100, 300, 300, 400))]))) == ["text", "figure"]


def test_figures_of_a_page_come_in_order_of_top_then_left() -> None:
    boxes = [
        img((250, 300, 350, 400), "a"),
        img((72, 300, 170, 400), "b"),
        img((72, 100, 170, 200), "c"),
    ]
    out = run(Spec([para(40)], boxes))
    assert [b["bbox"][:2] for b in figures(out)] == [[72, 100], [72, 300], [250, 300]]


def test_other_blocks_are_untouched() -> None:
    specs = [
        Spec([para(40), line("Figure 1: Overview", 270), para(300)], [img((100, 120, 300, 260))]),
        Spec([para(40), para(100)]),
    ]
    pages, blocks, raws = build(specs)
    kept = [b for b in add_figures(pages, blocks, raws, SHA) if b["kind"] != "figure"]
    assert [(b["page"], b["text"], b["bbox"]) for b in kept] == [
        (b["page"], b["text"], b["bbox"]) for b in blocks
    ]


# ---- A figure is found from its caption ---------------------------------------------------------


def test_diagram_of_several_boxes_with_labels() -> None:
    drawings: list[Box] = [(150, 100 + 37 * i, 250, 130 + 37 * i) for i in range(5)]
    labels = [small(f"layer {i}", (72, 110 + 37 * i, 140, 120 + 37 * i)) for i in range(5)]
    out = run(Spec([para(20, 50), *labels, line("Figure 5.1: Stack diagram.", 300)], [], drawings))
    assert [b["bbox"] for b in figures(out)] == [[72, 100, 250, 278]]


def test_sub_captions_between_the_panels() -> None:
    panels: list[Box] = [(72, 100, 180, 170), (220, 100, 330, 170), (72, 205, 330, 280)]
    subs = [small("(a) Left", (72, 175, 180, 185)), small("(b) Right", (220, 175, 330, 185))]
    out = run(Spec([para(20, 50), *subs, line("Figure 1: A comparison", 295)], [], panels))
    assert [b["bbox"] for b in figures(out)] == [[72, 100, 330, 280]]
    assert kinds(out).count("caption") == 1  # the sub-captions are no captions


def test_two_figures_side_by_side() -> None:
    blocks = [
        para(20, 50),
        line("Figure 4: Left chart", 260, x1=205),
        line("Figure 5: Right chart", 260, x0=215, x1=350),
    ]
    left, right = figures(run(Spec(blocks, [], [(72, 100, 200, 250), (218, 100, 350, 250)])))
    assert (left["bbox"], fig(left)["name"]) == ([72, 100, 200, 250], "Figure 4")
    assert (right["bbox"], fig(right)["name"]) == ([218, 100, 350, 250], "Figure 5")


def test_caption_without_graphics() -> None:
    out = run(Spec([para(40, 100), line("Figure 9: Missing", 120), para(150)]))
    assert figures(out) == []
    assert by_text(out, "Figure 9")["kind"] == "caption"
    assert target_of(out, "Figure 9") == (None, None)


def test_rotated_page() -> None:
    page = Spec([para(40), line("Figure 1: Rotated", 270)], [img((100, 120, 300, 260))], [], 90)
    out = run(page)
    assert figures(out) == []
    assert by_text(out, "Figure 1")["kind"] == "caption"


def test_a_graphic_belongs_to_one_figure() -> None:
    blocks = [para(20, 50), line("Figure 1: First", 270), line("Figure 2: Second", 290)]
    out = run(Spec(blocks, [], [(72, 100, 300, 260)]))
    assert [fig(b)["name"] for b in figures(out)] == ["Figure 1"]
    assert target_of(out, "Figure 2") == (None, None)


# ---- Graphics and figure text -------------------------------------------------------------------


def test_text_drawn_inside_a_picture() -> None:
    code: Blk = ("print(1)\nprint(2)", (90, 140, 250, 170), 8.0, False, "code")
    blocks = [para(20, 50), code, line("Figure 2: Example of a PDF", 230)]
    out = run(Spec(blocks, [], [(80, 120, 260, 200)]))
    assert kinds(out) == ["text", "code", "figure", "caption"]
    assert figures(out)[0]["bbox"] == [80, 120, 260, 200]


def test_body_text_ends_the_figure() -> None:
    blocks = [para(20, 50), para(130, 160), line("Figure 3: Lower", 262)]
    out = run(Spec(blocks, [], [(72, 60, 300, 120), (72, 170, 300, 250)]))
    assert [b["bbox"] for b in figures(out)] == [[72, 170, 300, 250]]


def test_diagram_that_was_read_as_a_table() -> None:
    grid: Blk = ("a  b\nc  d", (72, 100, 300, 200), 10.0, False, "table")
    blocks = [para(20, 50), grid, line("Figure 5.1: Stack diagram.", 215)]
    out = run(Spec(blocks, [], [(72, 100, 300, 200)]))
    assert kinds(out) == ["text", "table", "figure", "caption"]
    assert figures(out)[0]["bbox"] == [72, 100, 300, 200]


def test_page_background() -> None:
    assert figures(run(Spec([para(40), line("Figure 1: Nothing", 270)], [], [(0, 0, W, H)]))) == []


def test_ruling_of_a_table_is_not_a_figure() -> None:
    table: Blk = ("a  b\nc  d", (72, 130, 300, 200), 10.0, False, "table")
    rules: list[Box] = [(72, 130, 300, 130.5), (72, 165, 300, 165.5), (72, 130, 72.5, 200)]
    out = run(Spec([para(20, 50), line("Table 3: Counts", 105), table], [], rules))
    assert figures(out) == []
    assert target_of(out, "Table 3") == (by_text(out, "a  b")["id"], 1)


def test_table_that_no_caption_names_is_a_piece() -> None:
    table: Blk = ("a  b\nc  d", (72, 100, 300, 200), 10.0, False, "table")
    out = run(Spec([para(20, 50), table, line("Figure 1: Grid", 215)], [], [(72, 100, 300, 200)]))
    assert len(figures(out)) == 1


# ---- Figures of a document lie on one side of their captions ------------------------------------


def test_two_figures_in_a_row() -> None:
    blocks = [line("Figure 4.1: Flowers.", 168), line("Figure 4.2: Pies.", 298)]
    one = Spec(blocks, [], [(72, 60, 300, 160), (72, 190, 300, 290)])
    two = Spec([para(20, 50), line("Figure 4.3: Plain", 270)], [], [(72, 100, 300, 260)])
    first, second = [b for b in figures(run(one, two)) if b["page"] == 1]
    assert (first["bbox"], fig(first)["name"]) == ([72, 60, 300, 160], "Figure 4.1")
    assert (second["bbox"], fig(second)["name"]) == ([72, 190, 300, 290], "Figure 4.2")


def test_caption_above_the_image() -> None:
    specs = [
        Spec([line(f"Figure 1.{n}: Fig", 60), para(300, 330)], [img((100, 80, 300, 200), str(n))])
        for n in (1, 2)
    ]
    out = run(*specs)
    assert [fig(b)["name"] for b in figures(out)] == ["Figure 1.1", "Figure 1.2"]
    assert kinds(out, 1) == kinds(out, 2) == ["figure", "caption", "text"]


def book(last: Spec | None = None, middle: Spec | None = None) -> list[Spec]:
    # page 1: a figure below its caption; page 2 ends with a caption; page 3 opens with an image
    first = Spec([line("Figure 1.1: One", 60), para(300, 330)], [img((100, 80, 300, 200), "a")])
    pushed = middle or Spec([para(100, 130), line("Figure 1.2: The timeline", 520)])
    return [first, pushed, last or Spec([para(250, 280)], [img((100, 40, 300, 160), "b")])]


def test_image_pushed_to_the_next_page() -> None:
    out = run(*book())
    pushed = [b for b in figures(out) if b["page"] == 3]
    assert [b["bbox"] for b in pushed] == [[100, 40, 300, 160]]
    caption = by_text(out, "Figure 1.2")
    assert (fig(pushed[0])["caption"], fig(pushed[0])["caption_page"]) == (caption["id"], 2)
    assert target_of(out, "Figure 1.2") == (pushed[0]["id"], 3)
    assert kinds(out, 3) == ["figure", "text"]


def test_caption_not_last_on_its_page_gets_no_next_page_figure() -> None:
    middle = Spec([para(100, 130), line("Figure 1.2: The timeline", 520), para(540, 570)])
    out = run(*book(middle=middle))
    assert target_of(out, "Figure 1.2") == (None, None)
    assert fig(figures(out)[-1])["name"] is None  # the picture stays an uncaptioned figure


def test_running_feet_and_heads_do_not_stop_the_next_page_rule() -> None:
    foot = Spec([para(100, 130), line("Figure 1.2: The timeline", 520), line("12 | Foot", 620)])
    assert target_of(run(*book(middle=foot)), "Figure 1.2")[1] == 3
    head = Spec([line("Running head", 20), para(250, 280)], [img((100, 40, 300, 160), "b")])
    assert target_of(run(*book(last=head)), "Figure 1.2")[1] == 3


def test_next_page_needs_graphics_before_the_first_text() -> None:
    last = Spec([para(120, 150)], [img((100, 300, 300, 400), "b")])
    assert target_of(run(*book(last=last)), "Figure 1.2") == (None, None)


def test_no_next_page_figure_in_a_document_with_figures_above() -> None:
    above = Spec([para(20, 50), line("Figure 1.1: One", 270)], [img((100, 100, 300, 260), "a")])
    out = run(above, *book()[1:])
    assert target_of(out, "Figure 1.2") == (None, None)


# ---- Embedded images without a caption are figures ----------------------------------------------


def test_cover_image() -> None:
    out = run(Spec([], [img((0, 0, W, H))]))
    assert [b["kind"] for b in out] == ["figure"]
    assert fig(out[0]) == {"graphics": "image", "name": None, "caption": None, "caption_page": None}


def test_small_icon() -> None:
    assert figures(run(Spec([para(40)], [img((100, 100, 144, 114))]))) == []


def test_logo_on_every_page() -> None:
    logo = [img((350, 10, 410, 40), "logo")]
    assert figures(run(*[Spec([para(40)], logo) for _ in range(12)])) == []
    assert len(figures(run(*[Spec([para(40)], logo) for _ in range(2)]))) == 2


def test_same_image_in_another_place_is_no_decoration() -> None:
    specs = [
        Spec([para(40)], [img((350, 10 + 50 * i, 410, 40 + 50 * i), "logo")]) for i in range(4)
    ]
    assert len(figures(run(*specs))) == 4


def test_box_behind_a_code_listing() -> None:
    code: Blk = ("x = 1\ny = 2", (90, 100, 250, 140), 9.0, False, "code")
    assert figures(run(Spec([para(40), code], [], [(80, 90, 260, 150)]))) == []


def test_uncaptioned_image_inside_a_captioned_region_is_not_repeated() -> None:
    page = Spec([para(20, 50), line("Figure 1: Overview", 270)], [img((100, 120, 300, 260))])
    page.drawings = [(90, 110, 310, 265)]
    figure = figures(run(page))
    assert len(figure) == 1 and fig(figure[0])["graphics"] == "mixed"


def test_uncaptioned_image_beside_a_captioned_figure_stays() -> None:
    blocks = [para(20, 50), line("Figure 1: Overview", 270, x1=200)]
    out = run(Spec(blocks, [img((100, 120, 190, 260), "a"), img((300, 120, 400, 260), "b")]))
    assert sorted(fig(b)["name"] or "" for b in figures(out)) == ["", "Figure 1"]


# ---- Invariants ---------------------------------------------------------------------------------


def rich() -> list[Spec]:
    return [
        Spec(
            [para(40), line("Figure 1: Overview", 270), para(300)], [img((100, 120, 300, 260), "a")]
        ),
        Spec([para(40), para(100)]),
        Spec([para(40), para(300)], [img((100, 120, 300, 260), "b")]),
    ]


def test_ids_are_unique_and_follow_block_id() -> None:
    pages, blocks, raws = build(rich())
    out = add_figures(pages, blocks, raws, SHA)
    assert len({b["id"] for b in out}) == len(out)
    assert all(b["id"] == block_id(SHA, b["page"], b["order"], b["bbox"]) for b in out)
    for record in pages:
        assert record["blocks"] == sum(1 for b in out if b["page"] == record["page"])
    for page in (1, 2, 3):
        assert [b["order"] for b in out if b["page"] == page] == list(range(len(kinds(out, page))))


def test_pages_without_figures_keep_their_ids() -> None:
    pages, blocks, raws = build(rich())
    out = add_figures(pages, blocks, raws, SHA)
    assert [b["id"] for b in out if b["page"] == 2] == [b["id"] for b in blocks if b["page"] == 2]


def test_a_document_without_graphics_or_labels_is_returned_equal() -> None:
    pages, blocks, raws = build([Spec([para(40), para(100)]), Spec([para(40)])])
    out = add_figures(pages, blocks, raws, SHA)
    assert out == blocks
    assert all("figure" not in b and "caption" not in b for b in out)


def test_the_input_is_not_changed_and_the_same_input_gives_the_same_output() -> None:
    pages, blocks, raws = build(rich())
    before = copy.deepcopy(blocks)
    first = add_figures(copy.deepcopy(pages), blocks, raws, SHA)
    assert blocks == before
    assert first == add_figures(copy.deepcopy(pages), blocks, raws, SHA)


def test_a_page_missing_from_the_raw_pages_gets_captions_but_no_figure() -> None:
    pages, blocks, _ = build([Spec([para(40), line("Figure 1: Overview", 270)])])
    assert [b["kind"] for b in add_figures(pages, blocks, [], SHA)] == ["text", "caption"]


def test_a_rotated_page_gets_captions_but_no_figure() -> None:
    out = run(Spec([para(40), line("Table 1: Counts", 270)], rotation=90))
    assert [b["kind"] for b in out] == ["text", "caption"]


# ---- PDFs drawn with make_pdf and read with read_pdf --------------------------------------------


def from_pdf(path: Path) -> tuple[list[PageRecord], list[Block]]:
    extraction = extract_pdf(path, file_sha256(path))  # runs `add_figures` on the read pages
    return extraction.pages, extraction.blocks


def test_paper_like_file(tmp_path: Path) -> None:
    runs = [Text(72, 80, SENTENCE), Text(72, 280, "Figure 1: Overview of the method")]
    path = make_pdf(
        tmp_path / "paper.pdf",
        [[*runs, Text(72, 400, SENTENCE)]],
        images=[[Picture(100, 120, 300, 260)]],
    )
    pages, out = from_pdf(path)
    assert [b["kind"] for b in out] == ["text", "figure", "caption", "text"]
    assert all(abs(a - b) <= 0.2 for a, b in zip(out[1]["bbox"], [100, 120, 300, 260], strict=True))
    assert fig(out[1])["name"] == "Figure 1"
    assert cap(out[2])["target"] == out[1]["id"]
    assert pages[0]["blocks"] == 4


def test_book_like_file_with_the_image_on_the_next_page(tmp_path: Path) -> None:
    pages = [
        [Text(72, 80, "Figure 1.1: One"), Text(72, 400, SENTENCE)],
        [Text(72, 80, SENTENCE), Text(72, 500, "Figure 1.2: The timeline")],
        [Text(72, 300, SENTENCE), Text(72, 340, SENTENCE + " More.")],
    ]
    pictures = [[Picture(100, 100, 300, 220, 100)], [], [Picture(100, 40, 300, 160, 200)]]
    _, out = from_pdf(make_pdf(tmp_path / "book.pdf", pages, images=pictures))
    third = [b for b in out if b["page"] == 3]
    assert third[0]["kind"] == "figure" and fig(third[0])["caption_page"] == 2
    assert target_of(out, "Figure 1.2")[1] == 3
