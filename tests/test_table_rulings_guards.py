"""Ruled grids that are not tables, bands with several rows, and drawn variants (add-table-rulings).

One test per scenario of `specs/pdf-indexing/spec.md` ("Ruled grids that are not tables", "Bands
that may hold several rows", and three of the drawing requirements), on PDFs from `make_pdf(...,
strokes=...)` or drawn with `pymupdf`, read with `read_pdf`. Each test asserts what the reader gave
(fragments and rules) before it checks `find_ruled`, so a scenario that the reader changed cannot
pass for the wrong reason. Invented data only.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Callable, Sequence
from pathlib import Path
from typing import Any

import pymupdf

from analyze_document_axi.contracts import Table
from analyze_document_axi.pdf.reader import RawPage, read_pdf
from analyze_document_axi.pdf.table_emit import Found
from analyze_document_axi.pdf.table_rulings import find_ruled
from helpers import Stroke, Text, grid_strokes, make_pdf
from test_table_rulings import (
    WORDS_FRAGMENTS,
    WORDS_RUNS,
    WORDS_XS,
    WORDS_YS,
    only,
    pieces_of,
    texts_of,
    words_page,
)

Draw = Callable[[Any], None]


def _page(tmp_path: Path, runs: Sequence[Text], strokes: Sequence[Stroke]) -> RawPage:
    return read_pdf(make_pdf(tmp_path / "doc.pdf", [runs], strokes=[strokes])).pages[0]


def _ruled(page: RawPage) -> list[Found]:
    return find_ruled(pieces_of(page), page.rules, set())


def _drawn(tmp_path: Path, name: str, runs: Sequence[Text], draw: Draw) -> RawPage:
    doc = pymupdf.open()
    page = doc.new_page(width=432, height=648)
    for run in runs:
        page.insert_text((run.x, run.y), run.text, fontname=run.font, fontsize=run.size)
    draw(page)
    path = tmp_path / name
    path.write_bytes(doc.tobytes(no_new_id=True))
    doc.close()
    return read_pdf(path).pages[0]


def _shape(table: Table) -> tuple[Any, ...]:
    return (
        table["rows"],
        table["cols"],
        table["header_rows"],
        table["columns"],
        table["col_x"],
        sorted(texts_of(table).items()),
        table["source"],
    )


def _cells(draw_cell: Callable[[Any, float, float, float, float], None]) -> Draw:
    """One call of `draw_cell` per cell of the words table."""

    def draw(page: Any) -> None:
        for r in range(len(WORDS_YS) - 1):
            for c in range(len(WORDS_XS) - 1):
                draw_cell(page, WORDS_XS[c], WORDS_YS[r], WORDS_XS[c + 1], WORDS_YS[r + 1])

    return draw


def _thin_borders(page: Any, x0: float, y0: float, x1: float, y1: float) -> None:
    half = 0.375  # 0.75 pt thick
    for rect in (
        (x0, y0 - half, x1, y0 + half),
        (x0, y1 - half, x1, y1 + half),
        (x0 - half, y0, x0 + half, y1),
        (x1 - half, y0, x1 + half, y1),
    ):
        page.draw_rect(rect, color=None, fill=(0, 0, 0), width=0)


def _stroked_cell(page: Any, x0: float, y0: float, x1: float, y1: float) -> None:
    page.draw_rect((x0, y0, x1, y1), color=(0, 0, 0), width=0.5)


# ---- the drawing requirements ----------------------------------------------------------------


def test_borders_drawn_cell_by_cell_as_thin_rectangles(tmp_path: Path) -> None:
    reference = only(_ruled(words_page(tmp_path)))
    page = _drawn(tmp_path, "thin.pdf", WORDS_RUNS, _cells(_thin_borders))
    assert len(page.lines) == WORDS_FRAGMENTS and len(page.rules) == 12 * 4
    table = only(_ruled(page))
    assert (table["rows"], table["cols"]) == (4, 3)
    assert _shape(table) == _shape(reference)


def test_cells_drawn_as_stroked_rectangles(tmp_path: Path) -> None:
    reference = only(_ruled(words_page(tmp_path)))
    page = _drawn(tmp_path, "stroked.pdf", WORDS_RUNS, _cells(_stroked_cell))
    assert len(page.lines) == WORDS_FRAGMENTS and len(page.rules) == 12 * 4
    table = only(_ruled(page))
    assert (table["rows"], table["cols"]) == (4, 3)
    assert _shape(table) == _shape(reference)


def test_table_continued_from_the_previous_page(tmp_path: Path) -> None:
    ys = [60.0, 90.0, 130.0]  # horizontal lines; the vertical lines also start at the page edge
    strokes = [(WORDS_XS[0], y, WORDS_XS[-1], y) for y in ys]
    strokes += [(x, 0.0, x, ys[-1]) for x in WORDS_XS]
    words = [("Delta", "Echo", "Foxtrot"), ("Hotel", "India", "Juliet"), ("Kilo", "Lima", "Mike")]
    runs = [
        Text(x + 6, base, word)
        for base, row in zip((40, 80, 115), words, strict=True)
        for x, word in zip(WORDS_XS, row, strict=False)
    ]
    page = _page(tmp_path, runs, strokes)
    assert len(page.lines) == 9 and len(page.rules) == 3 + 4
    table = only(_ruled(page))
    assert (table["rows"], table["cols"]) == (3, 3)
    assert [texts_of(table)[0, c] for c in range(3)] == ["Delta", "Echo", "Foxtrot"]


# ---- Ruled grids that are not tables ---------------------------------------------------------


def test_box_around_a_paragraph(tmp_path: Path) -> None:
    runs = [
        Text(70, 120 + 12 * i, line)
        for i, line in enumerate(
            (
                "The first line of a short paragraph",
                "and a second line below it",
                "then a last one.",
            )
        )
    ]
    page = _page(tmp_path, runs, grid_strokes((60, 380), (100, 180)))
    assert len(page.lines) == 3 and len(page.rules) == 4
    assert _ruled(page) == []


def test_chart_grid(tmp_path: Path) -> None:
    xs = [60.0 + 50 * i for i in range(7)]
    ys = [100.0 + 30 * i for i in range(7)]
    runs = [Text(66, 120, "10"), Text(166, 150, "20"), Text(266, 180, "30")]
    page = _page(tmp_path, runs, grid_strokes(xs, ys))
    assert len(page.lines) == 3 and len(page.rules) == 14
    assert _ruled(page) == []


def test_grid_without_side_lines(tmp_path: Path) -> None:
    inner = [WORDS_XS[1], WORDS_XS[2]]
    strokes = [(WORDS_XS[0], y, WORDS_XS[-1], y) for y in WORDS_YS]
    strokes += [(x, WORDS_YS[0], x, WORDS_YS[-1]) for x in inner]
    page = _page(tmp_path, WORDS_RUNS, strokes)
    assert len(page.lines) == WORDS_FRAGMENTS and len(page.rules) == 5 + 2
    assert _ruled(page) == []


def test_a_row_without_a_line_on_its_left_side(tmp_path: Path) -> None:
    strokes = grid_strokes(WORDS_XS, WORDS_YS)[:-4]  # the horizontal lines only
    strokes += [(x, WORDS_YS[0], x, WORDS_YS[-1]) for x in WORDS_XS[1:]]
    strokes.append((WORDS_XS[0], WORDS_YS[0], WORDS_XS[0], WORDS_YS[3]))  # stops above the last row
    page = _page(tmp_path, WORDS_RUNS, strokes)
    assert len(page.lines) == WORDS_FRAGMENTS and len(page.rules) == 5 + 3 + 1
    assert _ruled(page) == []


def test_text_across_the_cells(tmp_path: Path) -> None:
    sentences = (
        "The committee agreed that the plan should go ahead after a short review",
        "Every report was read twice before the final vote was taken by all",
        "Nobody asked for more time to study the new draft of the budget",
        "The meeting ended early and everyone went home to their families",
    )
    ys = [100.0 + 30 * i for i in range(5)]
    runs = [Text(66, 120 + 30 * i, text) for i, text in enumerate(sentences)]
    page = _page(tmp_path, runs, grid_strokes(WORDS_XS, ys))
    assert len(page.lines) == 4 and len(page.rules) == 5 + 4
    assert all(ln.bbox[0] + 2 < WORDS_XS[1] and ln.bbox[2] - 2 > WORDS_XS[2] for ln in page.lines)
    assert _ruled(page) == []


# ---- Bands that may hold several rows --------------------------------------------------------

THREE = (60.0, 160.0, 290.0, 400.0)
HEADER = [Text(66, 116, "Tool"), Text(166, 116, "Strength"), Text(296, 116, "Weakness")]


def _column(x: float, baseline: float, words: Sequence[str]) -> list[Text]:
    return [Text(x, baseline + 12 * i, word) for i, word in enumerate(words)]


def test_rows_without_lines_between_them(tmp_path: Path) -> None:
    ys = [100.0, 124.0, 210.0]  # a line below the header and around the table only
    runs = list(HEADER)
    for x, words in zip(THREE, (("Alpha", "Beta", "Gamma", "Delta"),) * 3, strict=False):
        runs += _column(x + 6, 140, words)
    page = _page(tmp_path, runs, grid_strokes(THREE, ys))
    assert len(page.lines) == 3 + 12 and len(page.rules) == 3 + 4
    table = only(_ruled(page))  # rule R8: the four lines of each cell are rows
    assert (table["rows"], table["cols"]) == (5, 3)
    texts = texts_of(table)
    assert [texts[r, 0] for r in range(5)] == ["Tool", "Alpha", "Beta", "Gamma", "Delta"]
    assert [texts[r, 2] for r in range(5)] == ["Weakness", "Alpha", "Beta", "Gamma", "Delta"]


def test_two_rows_with_a_wrapped_cell(tmp_path: Path) -> None:
    ys = [100.0, 124.0, 176.0]
    runs = [*HEADER, Text(66, 146, "Alpha")]
    runs += _column(166, 140, ("Runs on a", "laptop")) + _column(
        296, 134, ("Slow on", "large", "inputs")
    )
    page = _page(tmp_path, runs, grid_strokes(THREE, ys))
    assert len(page.lines) == 3 + 1 + 2 + 3 and len(page.rules) == 3 + 4
    assert _ruled(page) == []


def test_same_number_of_lines_in_every_cell(tmp_path: Path) -> None:
    ys = [100.0, 136.0, 172.0, 208.0]
    runs: list[Text] = []
    for r in range(3):
        for x in THREE[:3]:
            runs += _column(x + 6, ys[r] + 16, ("First line", "Second line"))
    page = _page(tmp_path, runs, grid_strokes(THREE, ys))
    assert len(page.lines) == 18 and len(page.rules) == 4 + 4
    assert _ruled(page) == []


def test_two_rows_of_one_line_each(tmp_path: Path) -> None:
    ys = [100.0, 124.0, 148.0]
    runs = [*HEADER, Text(66, 140, "Alpha"), Text(166, 140, "Runs offline"), Text(296, 140, "Slow")]
    page = _page(tmp_path, runs, grid_strokes(THREE, ys))
    assert len(page.lines) == 6 and len(page.rules) == 3 + 4
    table = only(_ruled(page))
    assert (table["rows"], table["cols"]) == (2, 3)
