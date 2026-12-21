"""Table pictures (rules F12, F13) and mentions of a caption label (rule C5 in `add_figures`).

Pages are hand-built blocks and `RawPage`s; the last test draws a PDF with `make_pdf`. Invented
data only.
"""

from collections.abc import Sequence
from pathlib import Path

from analyze_document_axi.contracts import Block, CaptionInfo, FigureInfo, PageRecord
from analyze_document_axi.pdf import extract_pdf
from analyze_document_axi.pdf.figures import add_figures
from analyze_document_axi.pdf.reader import RawImage, RawPage
from analyze_document_axi.store import file_sha256
from helpers import Text, make_block, make_pdf

SHA = "0" * 64
W, H = 432.0, 648.0
Box = tuple[float, float, float, float]
PROSE = "A paragraph of plain prose that sets the body size of the document " * 2


class Page:
    """One page: blocks added in reading order, drawings and images by box."""

    def __init__(self, number: int = 1) -> None:
        self.number = number
        self.blocks: list[Block] = []
        self.drawings: list[Box] = []
        self.images: list[RawImage] = []

    def add(
        self,
        text: str,
        top: float,
        *,
        bottom: float | None = None,
        x0: float = 72.0,
        x1: float = 360.0,
        size: float = 10.0,
        bold: bool = False,
        kind: str = "text",
    ) -> "Page":
        box = (x0, top, x1, bottom if bottom is not None else top + 12)
        block = make_block(self.number, len(self.blocks), text, bbox=box, size=size, bold=bold)
        block["kind"] = kind  # type: ignore[typeddict-item]
        self.blocks.append(block)
        return self

    def prose(self, top: float) -> "Page":
        return self.add(PROSE, top, bottom=top + 30)

    def caption(self, text: str, top: float) -> "Page":
        return self.add(text, top, size=8.0, bold=True)

    def draw(self, box: Box) -> "Page":
        self.drawings.append(box)
        return self

    def image(self, box: Box) -> "Page":
        self.images.append(RawImage(box, f"d{self.number}{len(self.images)}"))
        return self


def run(*pages: Page) -> list[Block]:
    records: list[PageRecord] = [
        {"page": p.number, "label": None, "width": W, "height": H, "rotation": 0, "blocks": 0}
        for p in pages
    ]
    blocks = [b for p in pages for b in p.blocks]
    raws = [RawPage(p.number, None, W, H, 0, [], [], p.images, p.drawings) for p in pages]
    return add_figures(records, blocks, raws, SHA)


def figures(blocks: Sequence[Block]) -> list[Block]:
    return [b for b in blocks if b["kind"] == "figure"]


def by_text(blocks: Sequence[Block], start: str) -> Block:
    return next(b for b in blocks if b["text"].startswith(start))


def cap(block: Block) -> CaptionInfo:
    info = block.get("caption")
    assert info is not None
    return info


def fig(block: Block) -> FigureInfo:
    info = block.get("figure")
    assert info is not None
    return info


def grid(top: float, bottom: float, x0: float = 72.0, x1: float = 360.0) -> list[Box]:
    """A drawn table without text: its frame and some small glyph outlines inside."""
    return [
        (x0, top, x1, bottom),
        (x0 + 10, top + 5, x0 + 30, top + 15),
        (x0 + 60, top + 5, x0 + 90, top + 15),
    ]


def drawn(page: Page, top: float, bottom: float) -> Page:
    for box in grid(top, bottom):
        page.draw(box)
    return page


# ---- 9.1: a mention is no caption --------------------------------------------------------------


def test_body_sentence_next_to_a_styled_caption_stays_text() -> None:
    page = Page().prose(40)
    page.caption("TABLE 2. Summary of techniques.", 100)
    page.add("Table 2. summarizes few approaches to the problem and how they fare.", 300)
    out = run(page)
    assert by_text(out, "TABLE 2.")["kind"] == "caption"
    sentence = by_text(out, "Table 2. summarizes")
    assert sentence["kind"] == "text" and "caption" not in sentence


def test_sentence_without_a_twin_is_still_a_caption() -> None:
    page = Page().prose(40).add("Table 2. summarizes few approaches", 100)
    assert by_text(run(page), "Table 2.")["kind"] == "caption"


# ---- 9.3: a drawn table without text is stored as a picture -------------------------------------


def test_table_drawn_as_outlines() -> None:
    page = Page().prose(40)
    page.caption("TABLE 1. Summary of datasets.", 100)
    drawn(page, 125, 225).prose(300)
    out = run(page)
    [picture] = figures(out)
    caption = by_text(out, "TABLE 1.")
    assert fig(picture)["name"] == "TABLE 1" and fig(picture)["graphics"] == "drawing"
    assert picture["bbox"] == [72.0, 125.0, 360.0, 225.0]
    assert cap(caption)["target"] == picture["id"] and cap(caption)["target_page"] == 1
    assert fig(picture)["caption"] == caption["id"]
    assert out.index(picture) + 1 == out.index(caption)
    assert not [b for b in out if b["kind"] == "table"]


def test_table_that_was_not_recognised_gets_no_picture() -> None:
    page = Page().prose(40)
    page.caption("Table 1. Criteria", 100)
    page.draw((72.0, 125.0, 360.0, 225.0))  # ruled lines of a text table
    page.add("Criterion", 130, size=8.0, x1=150.0).add("Value of it", 130, size=8.0, x0=200.0)
    page.add("Speed in use", 160, size=8.0, x1=150.0).add("High", 160, size=8.0, x0=200.0)
    out = run(page)
    assert figures(out) == []
    assert cap(by_text(out, "Table 1."))["target"] is None


def test_caption_with_nothing_drawn_has_no_target() -> None:
    page = Page().prose(40).add("Table 9: Example summaries", 100).prose(130)
    out = run(page)
    assert figures(out) == [] and cap(by_text(out, "Table 9:"))["target"] is None


def test_region_smaller_than_a_figure_is_no_picture() -> None:
    page = Page().prose(40).caption("TABLE 3. Tiny.", 100).draw((72.0, 125.0, 90.0, 135.0))
    assert figures(run(page)) == []


def test_table_block_wins_over_a_picture() -> None:
    page = Page().prose(40).add("Table 2: Results", 100)
    page.add("a b\nc d", 121, bottom=170, kind="table")  # 9 points below the caption
    page.draw((72.0, 175.0, 360.0, 260.0))
    out = run(page)
    table = next(b for b in out if b["kind"] == "table")
    assert cap(by_text(out, "Table 2:"))["target"] == table["id"]
    assert figures(out) == []


def test_pictures_follow_caption_order_and_ids_stay_unique() -> None:
    page = Page().prose(20)
    page.caption("TABLE 1. First.", 60)
    drawn(page, 80, 140)
    page.caption("TABLE 2. Second.", 160)
    drawn(page, 180, 240)
    out = run(page)
    first, second = by_text(out, "TABLE 1."), by_text(out, "TABLE 2.")
    pictures = {fig(f)["name"]: f for f in figures(out)}
    assert pictures["TABLE 1"]["bbox"][1] == 80.0 and pictures["TABLE 2"]["bbox"][1] == 180.0
    assert cap(first)["target"] == pictures["TABLE 1"]["id"]
    assert cap(second)["target"] == pictures["TABLE 2"]["id"]
    assert len({b["id"] for b in out}) == len(out)


# ---- 9.3: table pictures lie on one side of their captions --------------------------------------


def test_captions_above_the_tables() -> None:
    page = Page().prose(20)
    for k, top in enumerate((60, 180, 300)):
        page.caption(f"TABLE {k + 1}. Set {k + 1}.", top)
        drawn(page, top + 20, top + 90)
    out = run(page)
    for k in range(3):
        caption = by_text(out, f"TABLE {k + 1}.")
        picture = next(b for b in figures(out) if b["id"] == cap(caption)["target"])
        assert picture["bbox"][1] >= caption["bbox"][3]


def test_captions_below_the_tables_when_most_captions_say_so() -> None:
    page = Page().prose(20)
    for k, top in enumerate((120, 260, 400)):
        drawn(page, top - 70, top - 10)
        page.caption(f"TABLE {k + 1}. Set {k + 1}.", top)
    out = run(page)
    for k in range(3):
        caption = by_text(out, f"TABLE {k + 1}.")
        picture = next(b for b in figures(out) if b["id"] == cap(caption)["target"])
        assert picture["bbox"][3] <= caption["bbox"][1]


def test_tie_goes_below() -> None:
    page = Page().prose(20)
    drawn(page, 50, 100)
    page.caption("TABLE 1. Both sides.", 110)
    drawn(page, 130, 190)
    out = run(page)  # regions on both sides: no vote, so below
    [picture] = figures(out)
    assert picture["bbox"][1] == 130.0
    page_two = Page().prose(20).caption("TABLE 5. Above.", 200)
    drawn(page_two, 120, 190)
    [above] = figures(run(page_two))
    assert above["bbox"][3] == 190.0  # the only vote is above


def test_page_without_a_table_caption_keeps_its_figure_regions() -> None:
    page = Page().prose(40).image((100.0, 100.0, 300.0, 240.0))
    page.add("Figure 1: Overview", 250, size=8.0, bold=True)
    out = run(page)
    [picture] = figures(out)
    assert picture["bbox"] == [100.0, 100.0, 300.0, 240.0]
    assert fig(picture)["name"] == "Figure 1" and fig(picture)["graphics"] == "image"


# ---- 9.2, 9.3: graphics between a table caption and a figure caption ----------------------------


def test_table_above_an_image() -> None:
    page = Page().prose(20)
    page.caption("TABLE 3. Dataset details.", 100)
    drawn(page, 125, 185)  # 13 below the caption
    page.image((100.0, 202.0, 300.0, 300.0))  # 17 below the table
    page.caption("FIGURE 5. Conversion code.", 312)  # 12 below the image
    out = run(page)
    table_caption, figure_caption = by_text(out, "TABLE 3."), by_text(out, "FIGURE 5.")
    pictures = {fig(f)["name"]: f for f in figures(out)}
    assert pictures["TABLE 3"]["bbox"] == [72.0, 125.0, 360.0, 185.0]
    assert pictures["FIGURE 5"]["bbox"] == [100.0, 202.0, 300.0, 300.0]
    assert cap(table_caption)["target"] == pictures["TABLE 3"]["id"]
    assert cap(figure_caption)["target"] == pictures["FIGURE 5"]["id"]


def test_equal_distance_goes_to_the_figure() -> None:
    page = Page().prose(20)
    page.caption("TABLE 1. Between.", 100)
    page.draw((72.0, 125.0, 360.0, 225.0))  # 13 below the table caption
    page.caption("FIGURE 1. Between.", 238)  # 13 below the drawing: a tie
    out = run(page)
    [picture] = figures(out)
    assert fig(picture)["name"] == "FIGURE 1"
    assert cap(by_text(out, "TABLE 1."))["target"] is None


def test_figure_caption_alone_on_another_page_does_not_hold_pieces() -> None:
    first = Page(1).prose(20).caption("TABLE 1. Alone.", 100)
    drawn(first, 125, 190)
    second = Page(2).prose(20).image((100.0, 100.0, 300.0, 200.0))
    second.add("Figure 2: Elsewhere", 210, size=8.0, bold=True)
    out = run(first, second)
    assert sorted(str(fig(f)["name"]) for f in figures(out)) == ["Figure 2", "TABLE 1"]


# ---- a PDF drawn with make_pdf ------------------------------------------------------------------


def test_drawn_table_in_a_pdf(tmp_path: Path) -> None:
    sentence = "A paragraph of plain prose that sets the body size."
    runs = [
        Text(72, 80, sentence),
        Text(72, 120, "TABLE 1. Summary of datasets.", "hebo", 8),
        Text(72, 330, sentence),
        Text(72, 360, "Table 1. shows the summary of datasets in a sentence."),
    ]
    path = make_pdf(
        tmp_path / "paper.pdf",
        [runs],
        rects=[[(72, 135, 360, 235), (90, 145, 140, 160), (160, 145, 230, 160)]],
    )
    extraction = extract_pdf(path, file_sha256(path))
    out = extraction.blocks
    caption = by_text(out, "TABLE 1.")
    [picture] = figures(out)
    assert fig(picture)["name"] == "TABLE 1" and cap(caption)["target"] == picture["id"]
    assert by_text(out, "Table 1. shows")["kind"] == "text"
    assert [b["kind"] for b in out].count("table") == 0
