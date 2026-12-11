"""Text that is never a table, tables on two-column pages and running heads (add-table-blocks).

One test per scenario of `specs/pdf-indexing/spec.md`, on synthetic PDFs from `make_pdf` read with
`read_pdf`. Before a result is checked, each test asserts what the reader gave: the number of
fragments and, for two-column pages, the MuPDF block of each one (cells drawn closer than about
0.8 font sizes would be merged by MuPDF and the scenario would test nothing).
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Sequence
from pathlib import Path

import pymupdf

from analyze_document_axi.contracts import Table
from analyze_document_axi.pdf.reader import RawLine, RawPage, read_pdf
from analyze_document_axi.pdf.rows import column_split, join_rows
from analyze_document_axi.pdf.tables import find_tables
from helpers import Text, make_pdf
from test_tables import DATA, frag, grid, tables

CENTRE = 216.0  # half of the 432 pt page width of `make_pdf`
SENTENCE = "This sentence explains the point in plain words and then stops."


def _page(tmp_path: Path, runs: Sequence[Sequence[Text]], number: int = 1) -> RawPage:
    return read_pdf(make_pdf(tmp_path / "doc.pdf", runs)).pages[number - 1]


def _find(page: RawPage) -> tuple[list[RawLine], dict[int, Table]]:
    return find_tables(page.lines, page.width, page.height)


def _no_table(page: RawPage) -> None:
    out, found = _find(page)
    assert found == {}
    assert len(out) == len(page.lines) and all(a is b for a, b in zip(out, page.lines, strict=True))


def _length(text: str, size: float = 10, font: str = "helv") -> float:
    return pymupdf.get_text_length(text, fontname=font, fontsize=size)


# ---- Text that is never a table --------------------------------------------------------------


def test_paragraph_with_a_run_in_label(tmp_path: Path) -> None:
    runs = [
        run
        for i in range(8)
        for run in (
            Text(72, 100 + 14 * i, "Note."),
            Text(130, 100 + 14 * i, f"{SENTENCE[:40]} {i}"),
        )
    ]
    page = _page(tmp_path, [runs])
    assert len(page.lines) == 16
    _no_table(page)


def test_numbered_list(tmp_path: Path) -> None:
    runs = [
        run
        for i in range(6)
        for run in (Text(72, 100 + 14 * i, f"{i + 1}."), Text(100, 100 + 14 * i, SENTENCE))
    ]
    page = _page(tmp_path, [runs])
    assert len(page.lines) == 12
    _no_table(page)


def test_code_with_aligned_comments_stays_code(tmp_path: Path) -> None:
    runs = [
        run
        for i in range(6)
        for run in (
            Text(72, 100 + 12 * i, f"x{i} = compute({i})", "cour", 9),
            Text(250, 100 + 12 * i, "# adds one to the value", "cour", 9),
        )
    ]
    page = _page(tmp_path, [runs])
    assert len(page.lines) == 12 and all(ln.mono for ln in page.lines)
    _no_table(page)


def _two_column_rows(count: int, *, numbers: str) -> list[Text]:
    """30 rows of two-column text; `numbers` is "" (none), "inline" or "separate" at line ends."""
    runs: list[Text] = []
    for i in range(count):
        end = f" {i + 10}" if numbers == "inline" else ""
        left = f"left column text of line {i} in the page{end}"
        right = f"right column text of line {i} in the page{end}"
        assert 112 < _length(left, 8) < 150 and 112 < _length(right, 8) < 150  # wide, one column
        runs += [Text(36, 60 + 10 * i, left, size=8), Text(230, 60 + 10 * i, right, size=8)]
        if numbers == "separate":
            runs += [
                Text(200, 60 + 10 * i, str(i + 10), size=8),
                Text(396, 60 + 10 * i, str(i), size=8),
            ]
    return runs


def _assert_columns_in_blocks(page: RawPage) -> None:
    """Left lines and right lines come from different MuPDF blocks, so no row can join them."""
    left = {ln.group for ln in page.lines if ln.bbox[2] <= CENTRE}
    right = {ln.group for ln in page.lines if ln.bbox[0] >= CENTRE}
    assert left and right and left.isdisjoint(right)


def test_two_column_text_drawn_row_by_row(tmp_path: Path) -> None:
    for numbers, fragments in (("", 60), ("inline", 60), ("separate", 120)):
        page = _page(tmp_path, [_two_column_rows(30, numbers=numbers)])
        assert len(page.lines) == fragments
        assert column_split(page.lines, page.width) == CENTRE  # a two-column page for the join
        _no_table(page)


def test_contents_rows_with_dot_leaders(tmp_path: Path) -> None:
    runs = [
        run
        for i in range(8)
        for run in (
            Text(72, 100 + 14 * i, f"{i + 1}.{i}"),
            Text(110, 100 + 14 * i, f"Chapter title number {i} " + "." * 30),
            Text(380, 100 + 14 * i, str(10 * i + 3)),
        )
    ]
    page = _page(tmp_path, [runs])
    assert len(page.lines) == 24 and sum("...." in ln.text for ln in page.lines) == 8
    _no_table(page)


def test_table_of_words_only_stays_text_with_a_tab_at_each_gap(tmp_path: Path) -> None:
    people = [
        ("Alice", "Chair", "Berlin"),
        ("Boris", "Member", "Madrid"),
        ("Chen", "Editor", "Oslo"),
    ]
    people += [("Dana", "Member", "Paris"), ("Emil", "Member", "Vienna")]
    runs = [
        Text(x, 100 + 14 * i, cell)
        for i, cells in enumerate(people)
        for x, cell in zip((72, 170, 270), cells, strict=True)
    ]
    page = _page(tmp_path, [runs])
    assert len(page.lines) == 15
    _no_table(page)
    joined = join_rows(page.lines, page.width)
    assert len(joined) == 5 and all(ln.text.count("\t") == 2 for ln in joined)


def test_two_aligned_rows(tmp_path: Path) -> None:
    runs = [
        Text(x, 100 + 14 * i, cell)
        for i, cells in enumerate([("Alpha", "1,5", "2,5"), ("Beta", "3,5", "4,5")])
        for x, cell in zip((72, 170, 270), cells, strict=True)
    ]
    page = _page(tmp_path, [runs])
    assert len(page.lines) == 6
    _no_table(page)


# ---- Tables on two-column pages --------------------------------------------------------------


def _prose(x: float, y0: float, count: int, word: str) -> list[Text]:
    return [
        Text(x, y0 + 10 * i, f"{word} column running text line {i} goes on", size=8)
        for i in range(count)
    ]


def test_table_in_the_left_column(tmp_path: Path) -> None:
    table = [
        run
        for i in range(5)
        for run in (
            Text(36, 140 + 12 * i, f"Item {i}", size=8),
            Text(110, 140 + 12 * i, f"{i},5", size=8),
            Text(150, 140 + 12 * i, f"{i},7", size=8),
        )
    ]
    runs = [
        *_prose(36, 60, 4, "left"),
        *table,
        *_prose(36, 220, 3, "left"),
        *_prose(230, 60, 20, "right"),
    ]
    page = _page(tmp_path, [runs])
    assert len(page.lines) == 4 + 15 + 3 + 20
    _assert_columns_in_blocks(page)
    out, found = _find(page)
    (marker,) = (ln for ln in out if ln.group < 0)
    (info,) = found.values()
    assert (info["rows"], info["cols"]) == (5, 3)
    assert "right" not in marker.text and marker.bbox[2] < CENTRE
    assert sum(1 for ln in out if ln.text.startswith("right")) == 20


def test_table_across_both_columns(tmp_path: Path) -> None:
    xs = (36, 120, 250, 330)
    table = [
        run
        for i in range(5)
        for x, cell in zip(xs, (f"Item {i}", f"{i},5", f"{i},7", f"{i},9"), strict=True)
        for run in (Text(x, 100 + 12 * i, cell, size=8),)
    ]
    runs = [*table, *_prose(36, 180, 5, "left"), *_prose(230, 180, 5, "right")]
    page = _page(tmp_path, [runs])
    assert len(page.lines) == 20 + 10
    for i in range(5):  # the cells of each row arrive in one text-layer block
        row = [ln for ln in page.lines if abs(ln.bbox[1] - (100 + 12 * i - 7)) < 3]
        assert len(row) == 4 and len({ln.group for ln in row}) == 1
    _assert_columns_in_blocks_below(page, 170)
    out, found = _find(page)
    (info,) = found.values()
    assert (info["rows"], info["cols"]) == (5, 4)
    assert sum(1 for ln in out if ln.group >= 0) == 10


def _assert_columns_in_blocks_below(page: RawPage, top: float) -> None:
    prose = [ln for ln in page.lines if ln.bbox[1] > top]
    left = {ln.group for ln in prose if ln.bbox[2] <= CENTRE}
    right = {ln.group for ln in prose if ln.bbox[0] >= CENTRE}
    assert left and right and left.isdisjoint(right)


# ---- Running heads stay out of tables --------------------------------------------------------


def _head(page_number: int) -> list[Text]:
    return [Text(72, 40, str(page_number)), Text(250, 40, "Chapter title")]


def _numbers(top: float, step: float) -> list[Text]:
    rows = [
        ("Name", "Col A", "Col B", "Col C"),
        *[(f"Row {i}", f"{i},5", f"{i},7", f"{i},9") for i in range(4)],
    ]
    return [
        Text(x, top + step * i, cell)
        for i, cells in enumerate(rows)
        for x, cell in zip((72, 170, 250, 330), cells, strict=True)
    ]


def test_running_head_above_a_table(tmp_path: Path) -> None:
    prose = [Text(72, 100 + 14 * i, SENTENCE) for i in range(3)]
    pages = [[*_head(1), *prose], [*_head(2), *_numbers(72, 14.5)], [*_head(3), *prose]]
    pdf = make_pdf(tmp_path / "doc.pdf", pages)
    content = read_pdf(pdf)
    for number, page in enumerate(content.pages, start=1):
        head = [ln for ln in page.lines if ln.bbox[3] < 50]
        assert [ln.text for ln in head] == [str(number), "Chapter title"]
    table_page = content.pages[1]
    header = next(ln for ln in table_page.lines if ln.text == "Name")
    assert (
        15 <= header.bbox[1] - max(ln.bbox[3] for ln in table_page.lines if ln.bbox[3] < 50) <= 25
    )
    for page in (content.pages[0], content.pages[2]):
        _no_table(page)
    out, found = _find(table_page)
    (info,) = found.values()
    assert (info["rows"], info["header_rows"]) == (5, 1)
    assert [ln.text for ln in out if ln.bbox[3] < 50] == ["2", "Chapter title"]  # still lines
    (marker,) = (ln for ln in out if ln.group < 0)
    assert "Chapter" not in marker.text and marker.bbox[1] > 55


def test_table_at_the_top_of_a_page(tmp_path: Path) -> None:
    page = _page(tmp_path, [_numbers(50, 16.7)])
    header = next(ln for ln in page.lines if ln.text == "Name")
    first = next(ln for ln in page.lines if ln.text == "Row 0")
    assert header.bbox[3] / page.height < 0.12  # the header row sits in the top band
    assert 2 <= first.bbox[1] - header.bbox[3] <= 4  # and the first data row follows 3 pt below
    _, found = _find(page)
    (info,) = found.values()
    assert (info["rows"], info["header_rows"]) == (5, 1)
    assert info["columns"] == ["Name", "Col A", "Col B", "Col C"]


# ---- Evidence a region needs (T11) -----------------------------------------------------------


def test_fewer_than_three_full_rows_is_no_table() -> None:
    partial = ("Gamma", "3,5", "40,0", "")
    assert tables(grid([DATA[0], DATA[1], partial, partial])) == []
    assert [t["rows"] for t in tables(grid([DATA[0], DATA[1], DATA[2], partial]))] == [4]


def test_full_rows_below_sixty_percent_is_no_table() -> None:
    partial = ("Gamma", "3,5", "40,0", "")
    assert tables(grid([DATA[0], DATA[1], DATA[2], partial, partial, partial])) == []
    assert [t["rows"] for t in tables(grid([*DATA[:3], partial, partial]))] == [5]  # 3 of 5


def test_no_numeric_column_is_no_table() -> None:
    words = [
        ("Alice", "Chair", "Berlin"),
        ("Boris", "Member", "Madrid"),
        ("Chen", "Editor", "Oslo"),
    ]
    assert tables(grid([*words, ("Dana", "Member", "Paris")])) == []
    with_number = [(a, b, f"{i + 1},5") for i, (a, b, _) in enumerate(words)]
    assert len(tables(grid([*with_number, ("Dana", "Member", "4,5")]))) == 1


def test_placeholders_are_not_counted_as_numbers() -> None:
    dashes = [("Alice", "-", "Chair"), ("Boris", "-", "Member"), ("Chen", "n/a", "Editor")]
    assert tables(grid([*dashes, ("Dana", "--", "Chair")])) == []
    mixed = [
        ("Alice", "-", "1,5"),
        ("Boris", "2,5", "3,5"),
        ("Chen", "4,5", "5,5"),
        ("Dana", "-", "6,5"),
    ]
    assert len(tables(grid(mixed))) == 1  # placeholders left out: the rest is all numbers


def test_two_prose_columns_are_no_table() -> None:
    sentence = "this cell holds a long running sentence of many words"
    two = [(f"k{i}", sentence, sentence, f"{i},5") for i in range(4)]
    one = [(f"k{i}", sentence, f"{i},5", f"{i},7") for i in range(4)]
    xs = (40.0, 100.0, 300.0, 500.0)
    assert tables(grid_xs(two, xs)) == []
    assert len(tables(grid_xs(one, xs))) == 1


def grid_xs(rows: Sequence[Sequence[str]], xs: Sequence[float]) -> list[RawLine]:
    lines: list[RawLine] = []
    for i, cells in enumerate(rows):
        for text, x in zip(cells, xs, strict=True):
            width = 190.0 if len(text) > 12 else 50.0
            lines.append(frag(text, x, 200 + 14 * i, x1=x + width, group=i))
    return lines
