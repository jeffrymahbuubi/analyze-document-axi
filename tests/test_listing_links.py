"""Listing captions and the code blocks they name: scenarios of "Listing captions are linked to
code blocks" (fix-book-captions-listings-code), through `add_figures`. Invented data only.
"""

from collections.abc import Sequence

from analyze_document_axi.contracts import Block, PageRecord
from analyze_document_axi.pdf.figures import add_figures
from analyze_document_axi.pdf.reader import RawImage, RawPage
from helpers import make_block

SHA = "0" * 64
W, H = 432.0, 648.0
Box = tuple[float, float, float, float]
PROSE = "A paragraph of plain prose that sets the body size of the document " * 4


def prose(top: float, bottom: float | None = None) -> Block:
    return make_block(1, 0, PROSE, bbox=(72, top, 360, bottom or top + 30), size=8.0)


def caption(
    text: str, top: float, *, x0: float = 72.0, x1: float = 360.0, demi: bool = False
) -> Block:
    block = make_block(1, 0, text, bbox=(x0, top, x1, top + 10), size=8.0)
    if demi:
        block["font"]["name"] = "Demi-Regular"
    return block


def code(top: float, bottom: float, *, x0: float = 72.0, x1: float = 360.0) -> Block:
    return make_block(1, 0, "x = 1\ny = 2", kind="code", bbox=(x0, top, x1, bottom), mono=True)


def run(
    blocks: Sequence[Block], images: Sequence[Box] = (), pages: Sequence[Sequence[Block]] = ()
) -> list[Block]:
    """The blocks of page 1 (and any further pages) through `add_figures`."""
    sheets = [list(blocks), *[list(p) for p in pages]]
    records: list[PageRecord] = []
    flat: list[Block] = []
    raws: list[RawPage] = []
    for number, sheet in enumerate(sheets, start=1):
        for order, block in enumerate(sheet):
            moved = block.copy()
            moved["page"], moved["order"] = number, order
            flat.append(moved)
        records.append(
            {
                "page": number,
                "label": None,
                "width": W,
                "height": H,
                "rotation": 0,
                "blocks": len(sheet),
            }
        )
        found = [RawImage(box, f"d{i}") for i, box in enumerate(images)] if number == 1 else []
        raws.append(RawPage(number, None, W, H, 0, [], [], found, []))
    return add_figures(records, flat, raws, SHA)


def named(out: Sequence[Block], start: str) -> tuple[Block, Block]:
    """The caption starting with `start` and the block its target names."""
    cap = next(b for b in out if b["text"].startswith(start))
    info = cap.get("caption")
    assert info is not None and info["target"] is not None
    target = next(b for b in out if b["id"] == info["target"])
    assert info["target_page"] == target["page"]
    return cap, target


def target_of(out: Sequence[Block], start: str) -> str | None:
    cap = next(b for b in out if b["text"].startswith(start))
    info = cap.get("caption")
    assert info is not None
    return info["target"]


# ---- scenarios -------------------------------------------------------------------------------


def test_caption_above_its_code() -> None:
    out = run(
        [prose(40), caption("Listing 2.1 Adding two numbers", 100, demi=True), code(113, 160)]
    )
    _, target = named(out, "Listing 2.1")
    assert target["kind"] == "code" and target["bbox"][1] == 113


def test_two_listings_on_one_page() -> None:
    out = run(
        [
            prose(40),
            caption("Listing 2.1: First", 100),
            code(113, 160),
            caption("Listing 2.2: Second", 200),
            code(213, 260),
        ]
    )
    assert named(out, "Listing 2.1")[1]["bbox"][1] == 113
    assert named(out, "Listing 2.2")[1]["bbox"][1] == 213


def test_code_that_is_far_away() -> None:
    out = run([caption("Listing 2.1: First", 100), code(200, 240)])
    assert target_of(out, "Listing 2.1") is None


def test_code_above_the_caption() -> None:
    out = run([code(60, 120), caption("Listing 2.1: First", 130)])
    assert target_of(out, "Listing 2.1") is None


def test_a_code_block_is_named_by_one_caption() -> None:
    out = run(
        [caption("Listing 2.1: First", 100), caption("Listing 2.2: Second", 112), code(125, 170)]
    )
    assert named(out, "Listing 2.1")[1]["kind"] == "code"
    assert target_of(out, "Listing 2.2") is None


def test_the_nearest_code_block_is_taken() -> None:
    out = run([caption("Listing 2.1: First", 100), code(140, 170), code(115, 135)])
    assert named(out, "Listing 2.1")[1]["bbox"][1] == 115


def test_code_that_shares_no_horizontal_range_is_not_named() -> None:
    out = run([caption("Listing 2.1: First", 100, x1=200), code(113, 160, x0=250)])
    assert target_of(out, "Listing 2.1") is None


def test_gap_limits() -> None:
    near = run([caption("Listing 2.1: First", 100), code(148, 180)])  # gap 38
    edge = run([caption("Listing 2.1: First", 100), code(150, 180)])  # gap 40
    over = run([caption("Listing 2.1: First", 100), code(151, 180)])  # gap 41
    assert target_of(near, "Listing 2.1") is not None
    assert target_of(edge, "Listing 2.1") is not None
    assert target_of(over, "Listing 2.1") is None


def test_the_code_block_stays_as_it_was() -> None:
    blocks = [prose(40), caption("Listing 2.1: First", 100), code(113, 160)]
    plain = run([prose(40), code(113, 160)])
    out = run(blocks)
    before = next(b for b in plain if b["kind"] == "code")
    after = next(b for b in out if b["kind"] == "code")
    assert after["text"] == before["text"] and after["bbox"] == before["bbox"]
    assert after["kind"] == "code" and "caption" not in after


def test_caption_in_another_type_family_names_its_code() -> None:
    out = run([prose(40), caption("Listing 9.1 Loading", 100, demi=True), code(113, 160)])
    cap, target = named(out, "Listing 9.1")
    assert cap["kind"] == "caption" and target["kind"] == "code"


def test_listing_caption_below_an_image_takes_no_figure() -> None:
    out = run(
        [prose(40), caption("Listing 2.1: First", 205), code(218, 260)],
        images=[(100, 80, 300, 200)],
    )
    figures = [b for b in out if b["kind"] == "figure"]
    assert len(figures) == 1
    info = figures[0].get("figure")
    assert info is not None and info["caption"] is None and info["name"] is None
    assert named(out, "Listing 2.1")[1]["kind"] == "code"


def test_table_and_listing_caption_on_one_page() -> None:
    table = make_block(1, 0, "", kind="table", bbox=(72, 113, 360, 160))
    out = run(
        [
            caption("Table 2.1: Results", 100),
            table,
            caption("Listing 2.1: First", 200),
            code(213, 260),
        ]
    )
    assert named(out, "Table 2.1")[1]["kind"] == "table"
    assert named(out, "Listing 2.1")[1]["kind"] == "code"


def test_listing_caption_does_not_take_a_table_nor_a_table_caption_a_code_block() -> None:
    table = make_block(1, 0, "", kind="table", bbox=(72, 113, 360, 160))
    out = run([caption("Listing 2.1: First", 100), table, caption("Table 2.1: Results", 170)])
    assert target_of(out, "Listing 2.1") is None
    assert target_of(out, "Table 2.1") is not None
