"""Figure and caption lines in the export pack (invented data only)."""

from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi.contracts import Block, PageRecord
from analyze_document_axi.pack.build import DEFAULT_PART_TOKENS, MIN_PART_TOKENS, build_pack
from analyze_document_axi.pack.parts import plan_parts
from analyze_document_axi.pack.render import CITATION, render_block
from analyze_document_axi.store import open_job
from helpers import make_block, make_caption_block, make_figure_block, make_job, run_cli

JOB = "0123456789abcdef"
BIN = "analyze-document-axi"


def _figure_pair() -> tuple[Block, Block]:
    """Figure on page 13, its caption on page 12 (the caption-above case)."""
    caption = make_caption_block(
        12, 5, "Figure 1.2 The timeline", name="Figure 1.2", number="1.2", bbox=(72, 600, 360, 612)
    )
    figure = make_figure_block(
        13,
        0,
        bbox=(72, 72, 540, 648),
        graphics="image",
        name="Figure 1.2",
        caption=caption["id"],
        caption_page=12,
    )
    info = caption.get("caption")
    assert info is not None
    info["target"] = figure["id"]
    info["target_page"] = 13
    return figure, caption


def test_figure_line_with_its_caption() -> None:
    figure, caption = _figure_pair()
    assert render_block(figure) == (
        f"[p13 {figure['id']}] figure 468x576 pt (image); Figure 1.2, caption "
        f"[p12 {caption['id']}]\n\n"
    )


def test_figure_line_without_a_caption() -> None:
    cover = make_figure_block(1, 0, bbox=(0, 0, 612, 792))
    assert render_block(cover) == f"[p1 {cover['id']}] figure 612x792 pt (image); no caption\n\n"


@pytest.mark.parametrize("graphics", ["image", "drawing", "mixed"])
def test_figure_line_names_what_it_is_made_of(graphics: Any) -> None:
    block = make_figure_block(2, 0, bbox=(10, 10, 110.4, 60), graphics=graphics)
    assert f"figure 100x50 pt ({graphics}); no caption" in render_block(block)


def test_caption_of_a_figure() -> None:
    figure, caption = _figure_pair()
    assert render_block(caption) == (
        f"[p12 {caption['id']}] caption of figure [p13 {figure['id']}]\nFigure 1.2 The timeline\n\n"
    )


def test_caption_of_a_table() -> None:
    caption = make_caption_block(
        6, 0, "Table 2: Results", type="table", name="Table 2", number="2", target="b7a1c0a97d33",
        target_page=6,
    )  # fmt: skip
    first = render_block(caption).split("\n")[0]
    assert first == f"[p6 {caption['id']}] caption of table [p6 b7a1c0a97d33]"


@pytest.mark.parametrize("kind", ["figure", "table"])
def test_caption_that_names_nothing(kind: Any) -> None:
    caption = make_caption_block(3, 0, "Figure 9: Lost", type=kind, name="Figure 9", number="9")
    assert (
        render_block(caption).split("\n")[0] == f"[p3 {caption['id']}] caption, {kind} not located"
    )


def test_caption_in_two_pieces_carries_the_note_first() -> None:
    figure, _ = _figure_pair()
    caption = make_caption_block(
        12,
        6,
        "Figure 1.2 first\nsecond\nthird\nfourth\nfifth\nsixth\nseventh\neighth\nninth",
        name="Figure 1.2",
        number="1.2",
        target=figure["id"],
        target_page=13,
    )
    first = render_block(caption, 0, 3).split("\n")
    assert first[0] == (
        f"[p12 {caption['id']}] caption of figure [p13 {figure['id']}]; lines 1-3 of 9"
    )
    assert first[1:4] == ["Figure 1.2 first", "second", "third"]
    second = render_block(caption, 3, 9).split("\n")[0]
    assert second.endswith("caption of figure [p13 " + figure["id"] + "]; lines 4-9 of 9")


def _pages(count: int) -> list[PageRecord]:
    return [
        {"page": n, "label": None, "width": 612, "height": 792, "rotation": 0, "blocks": 1}
        for n in range(1, count + 1)
    ]


def test_a_figure_block_is_one_unit_that_is_never_cut() -> None:
    figure, _ = _figure_pair()
    assert render_block(figure, 0, 1) == render_block(figure)
    filler = [make_block(1, i, "word " * 40) for i in range(60)]
    blocks = [*filler, figure]
    parts = plan_parts(
        blocks, [], _pages(13), job_id=JOB, name="book.pdf", max_tokens=MIN_PART_TOKENS
    )
    holders = [p for p in parts if f"[p13 {figure['id']}]" in p.text]
    assert len(holders) == 1
    assert render_block(figure).rstrip() in holders[0].text  # the file ends with one newline
    assert "lines" not in render_block(figure)


# --- index.md and the whole pack --------------------------------------------------------------


def _job_with_figures(home: Path) -> list[Block]:
    figure, caption = _figure_pair()
    cover = make_figure_block(1, 0, bbox=(0, 0, 612, 792))
    furniture_figure = make_figure_block(12, 6, bbox=(500, 20, 560, 50), name=None)
    furniture_figure["furniture"] = "header"
    blocks = [cover, make_block(12, 0, "Intro text."), caption, figure, furniture_figure]
    blocks.sort(key=lambda b: (b["page"], b["order"]))
    pages: list[PageRecord] = [
        {
            "page": n,
            "label": None,
            "width": 612,
            "height": 792,
            "rotation": 0,
            "blocks": sum(1 for b in blocks if b["page"] == n),
        }
        for n in range(1, 14)
    ]
    make_job(home, pages=pages, blocks=blocks)
    return blocks


def test_index_counts_figures_and_names_the_command(home: Path) -> None:
    _job_with_figures(home)
    files, fields = build_pack(open_job(JOB), max_part_tokens=DEFAULT_PART_TOKENS)
    index = files["index.md"]
    assert "- Figures: 2 (1 with a caption)\n" in index
    assert index.index("- Tables: 0\n") < index.index("- Figures: 2")
    assert index.index("- Figures: 2") < index.index("- Parts: ")
    assert (
        f"- Check a citation: `{BIN} page {JOB} --page <page>` shows the page, "
        f"`{BIN} table {JOB} <block id>` shows a table with its cells, "
        f"`{BIN} figure {JOB} <block id> --image` renders a figure as a PNG.\n"
    ) in index
    assert fields["counts"]["blocks"] == 4  # the furniture figure is left out
    assert fields["counts"]["citations"] == 4


def test_index_says_figures_are_not_described(home: Path) -> None:
    _job_with_figures(home)
    files, _ = build_pack(open_job(JOB), max_part_tokens=DEFAULT_PART_TOKENS)
    index = files["index.md"]
    note = (
        "- A `figure` line gives a figure's place, size and caption only; the picture is not "
        "described. Look at the rendered PNG before you describe it.\n"
    )
    assert note in index
    assert index.index(note) < index.index("- Leave the names and personal details")


def test_index_of_a_job_without_figures_counts_zero(home: Path) -> None:
    make_job(home, pages=_pages(1), blocks=[make_block(1, 0, "Only text.")])
    files, _ = build_pack(open_job(JOB), max_part_tokens=DEFAULT_PART_TOKENS)
    assert "- Figures: 0 (0 with a caption)\n" in files["index.md"]


def test_export_holds_the_lines_resolves_and_is_up_to_date_twice(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _job_with_figures(home)
    by_id = {b["id"]: b for b in blocks}
    out = tmp_path / "out"
    code, doc = run_cli(["export", JOB, "--out", str(out)], capsys)
    assert code == 0 and doc["status"] == "written"
    assert sorted(p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()) == [
        "index.md",
        "manifest.json",
        "parts/001.md",
    ]
    text = (out / "parts" / "001.md").read_text(encoding="utf-8")
    figure, caption = _figure_pair()
    assert render_block(figure).rstrip() in text
    assert render_block(caption) in text
    lines = [line for line in text.splitlines() if line.startswith("[p")]
    assert len(lines) == 4  # cover, intro, caption, figure; the furniture figure is left out
    for page, ident, *_ in CITATION.findall(text):  # cross references resolve as well
        assert by_id[ident]["page"] == int(page)

    code, again = run_cli(["export", JOB, "--out", str(out)], capsys)
    assert code == 0
    assert (again["status"], again["written"], again["removed"]) == ("already up to date", 0, 0)
