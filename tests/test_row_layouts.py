"""Rows drawn as several fragments, through `index` and the lookup commands (join-same-row-lines).

Every fixture is a synthetic PDF. Before a result is checked, `_fragments` asserts through
`read_pdf` that the row really reaches us as separate lines of one MuPDF block: fragments drawn
closer than about 0.8 font sizes are merged by MuPDF itself and would never reach `pdf/rows.py`.
The joining rules are tested apart in `test_rows.py` and `test_blocks.py`.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Sequence
from itertools import pairwise
from pathlib import Path
from typing import Any

import pymupdf
import pytest

from analyze_document_axi.contracts import Block
from analyze_document_axi.pdf.reader import RawLine, read_pdf, same_row
from analyze_document_axi.store import open_job
from helpers import Text, make_pdf, run_cli

CENTRE = 216  # half of the 432 pt page width of `make_pdf`
BODY = "Body line {i} of the page is plain prose and runs on for a good while."
CODE_GAP = 7  # character widths of a mono gap


def _len(text: str, font: str = "helv", size: float = 10) -> float:
    return pymupdf.get_text_length(text, fontname=font, fontsize=size)


def _body(y0: float = 200, count: int = 6) -> list[Text]:
    """Full-width prose: lines straddle the centre, so a page of it is one-column."""
    return [Text(72, y0 + 12 * i, BODY.format(i=i)) for i in range(count)]


def _row(x: float, y: float, cells: list[tuple[str, float]], **style: Any) -> list[Text]:
    """Fragments of one row: each cell is (text, gap in points after the previous cell's end)."""
    runs: list[Text] = []
    for text, gap in cells:
        x += gap
        runs.append(Text(x, y, text, **style))
        x += _len(text, style.get("font", "helv"), style.get("size", 10))
    return runs


def _raw(pdf: Path, page: int = 1) -> list[RawLine]:
    return read_pdf(pdf).pages[page - 1].lines


def _fragments(pdf: Path, *texts: str, page: int = 1) -> list[RawLine]:
    """Assert that these texts arrive as separate lines of one MuPDF block on one row."""
    lines = _raw(pdf, page)
    found = [next(ln for ln in lines if ln.text.strip() == text) for text in texts]
    assert len({ln.group for ln in found}) == 1
    assert all(same_row(a, b) for a, b in pairwise(found))
    return found


def _index(pdf: Path, capsys: pytest.CaptureFixture[str], *flags: str) -> str:
    code, summary = run_cli(["index", str(pdf), *flags], capsys)
    assert code == 0
    return str(summary["job"])


def _blocks(pdf: Path, capsys: pytest.CaptureFixture[str]) -> list[Block]:
    return open_job(_index(pdf, capsys)).blocks()


def _block_with(blocks: list[Block], needle: str) -> Block:
    found = [b for b in blocks if needle in b["text"]]
    assert len(found) == 1, [b["text"] for b in blocks]
    return found[0]


def _lines(blocks: list[Block]) -> list[str]:
    return [line for b in blocks for line in b["text"].split("\n")]


# ---------------------------------------------------------------- text rows


def test_number_and_title_are_one_line_and_the_bookmark_matches(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    cells = _row(72, 100, [("1.3", 0), ("The first program", 21)], font="hebo", size=14)
    pdf = make_pdf(tmp_path / "a.pdf", [[*cells, *_body()]], toc=[(1, "The first program", 1)])
    _fragments(pdf, "1.3", "The first program")

    job = _index(pdf, capsys)
    heading = _block_with(open_job(job).blocks(), "first program")
    assert heading["kind"] == "heading"
    assert heading["text"] == "1.3 The first program"
    assert heading["lines"] == 1
    end = cells[1].x + _len("The first program", "hebo", 14)
    assert heading["bbox"][0] == pytest.approx(72, abs=2)
    assert heading["bbox"][2] == pytest.approx(end, abs=2)

    code, toc = run_cli(["toc", job, "--fields", "anchor"], capsys)
    assert code == 0
    assert [(row["title"], row["anchor"]) for row in toc["sections"]] == [
        ("The first program", "matched")
    ]


def test_run_in_heading_joins_into_the_first_line(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = [
        Text(72, 100, "Note.", font="hebo"),
        Text(72 + _len("Note.", "hebo") + 15, 100, "A longer first line"),
        Text(72, 112, "of the paragraph."),
    ]
    pdf = make_pdf(tmp_path / "a.pdf", [[*runs, *_body()]])
    _fragments(pdf, "Note.", "A longer first line")

    block = _block_with(_blocks(pdf, capsys), "Note.")
    assert block["text"] == "Note. A longer first line\nof the paragraph."
    assert block["kind"] == "text"


def test_list_label_joins_its_item(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = make_pdf(
        tmp_path / "a.pdf", [[*_row(72, 100, [("a.", 0), ("First item", 12)]), *_body()]]
    )
    _fragments(pdf, "a.", "First item")
    assert _block_with(_blocks(pdf, capsys), "First item")["text"] == "a. First item"


def test_table_row_cells_are_joined_with_tabs(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    rows = [
        *_row(72, 100, [("Model", 0), ("88.8", 60), ("94.6", 60)]),
        *_row(72, 112, [("Base", 0), ("81.2", 60), ("90.1", 60)]),
    ]
    pdf = make_pdf(tmp_path / "a.pdf", [[*rows, *_body()]])
    _fragments(pdf, "Model", "88.8", "94.6")

    block = _block_with(_blocks(pdf, capsys), "Model")
    assert block["text"] == "Model\t88.8\t94.6\nBase\t81.2\t90.1"
    assert block["lines"] == 2


def test_running_head_with_page_number_at_the_far_end_is_one_header_line(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pages = [
        [*_row(72, 40, [(str(n), 0)]), Text(300, 40, "Chapter 1. Basics"), *_body(120)]
        for n in range(1, 7)
    ]
    pdf = make_pdf(tmp_path / "a.pdf", pages)
    for n in (4, 5, 6):
        _fragments(pdf, str(n), "Chapter 1. Basics", page=n)

    blocks = _blocks(pdf, capsys)
    for n in (4, 5, 6):
        (head,) = [b for b in blocks if b["page"] == n and "Chapter 1." in b["text"]]
        assert head["text"] == f"{n}\tChapter 1. Basics"
        assert head["lines"] == 1
        assert head["furniture"] == "header"


def test_mono_fragment_inside_a_text_row_keeps_one_text_block(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = [Text(72, 100, "Run")]
    x = 72 + _len("Run") + 16
    runs.append(Text(x, 100, "make test", font="cour"))
    runs.append(Text(x + _len("make test", "cour") + 16, 100, "twice."))
    pdf = make_pdf(tmp_path / "a.pdf", [[*runs, *_body()]])
    _fragments(pdf, "Run", "make test", "twice.")

    block = _block_with(_blocks(pdf, capsys), "make test")
    assert block["text"] == "Run make test twice."
    assert block["kind"] == "text"


def test_hyphenated_row_end_is_not_merged(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = [Text(72, 100, "A word may be split as exam-"), Text(72, 112, "ple across two rows.")]
    pdf = make_pdf(tmp_path / "a.pdf", [[*runs, *_body()]])
    block = _block_with(_blocks(pdf, capsys), "exam-")
    assert block["text"] == "A word may be split as exam-\nple across two rows."


# ---------------------------------------------------------------- fragments that stay apart


def test_fragment_that_steps_back_stays_a_separate_line(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    first = "Alpha beta gamma delta"
    runs = [Text(72, 100, first), Text(72 + _len(first) - 30, 100, "omega")]
    pdf = make_pdf(tmp_path / "a.pdf", [[*runs, *_body()]])
    _fragments(pdf, first, "omega")

    block = _block_with(_blocks(pdf, capsys), "omega")
    assert block["text"] == f"{first}\nomega"


def test_fragments_of_two_text_layer_blocks_stay_in_two_blocks(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = [Text(72, 300, "Left words here"), Text(72, 312, "second left"), Text(300, 300, "Right")]
    pdf = make_pdf(tmp_path / "a.pdf", [[*runs, *_body(100)]])
    left, right = (
        next(ln for ln in _raw(pdf) if ln.text == t) for t in ("Left words here", "Right")
    )
    assert left.group != right.group
    assert left.bbox[1] < right.bbox[3] and right.bbox[1] < left.bbox[3]  # one row, two blocks

    blocks = _blocks(pdf, capsys)
    assert _block_with(blocks, "Left words here")["text"] == "Left words here\nsecond left"
    assert _block_with(blocks, "Right")["text"] == "Right"


# ---------------------------------------------------------------- code rows


def _code_row(y: float, left: str, right: str, *, x: float = 72) -> list[Text]:
    gap = CODE_GAP * _len("m", "cour")
    return [
        Text(x, y, left, font="cour"),
        Text(x + _len(left, "cour") + gap, y, right, font="cour"),
    ]


def test_aligned_comment_is_one_line_with_rebuilt_spaces(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    runs = [*_code_row(100, "x = 1", "# set"), Text(72, 112, "y = 2", font="cour")]
    pdf = make_pdf(tmp_path / "a.pdf", [[*runs, *_body()]])
    _fragments(pdf, "x = 1", "# set")

    job = _index(pdf, capsys)
    code_block = _block_with(open_job(job).blocks(), "# set")
    assert code_block["kind"] == "code"
    assert code_block["text"] == "x = 1" + " " * CODE_GAP + "# set\ny = 2"
    assert code_block["whitespace"] == "geometry"

    code, page = run_cli(["page", job, "--page", "1"], capsys)
    assert code == 0
    assert page["rebuilt_whitespace"] == [code_block["id"]]


def test_words_of_a_mono_row_drawn_apart_get_single_spaces(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    # 8 pt is 1.33 character widths of 10 pt Courier: wide enough for MuPDF to split, one space
    runs = _row(72, 100, [("alpha", 0), ("beta", 8), ("gamma", 8)], font="cour")
    pdf = make_pdf(tmp_path / "a.pdf", [[*runs, *_body()]])
    _fragments(pdf, "alpha", "beta", "gamma")

    block = _block_with(_blocks(pdf, capsys), "gamma")
    assert block["kind"] == "code"
    assert block["text"] == "alpha beta gamma"


def test_indentation_of_a_joined_code_row_comes_from_its_box(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    indent = 4 * _len("m", "cour")
    runs = [Text(72, 100, "if x:", font="cour"), *_code_row(112, "y = 1", "# set", x=72 + indent)]
    pdf = make_pdf(tmp_path / "a.pdf", [[*runs, *_body()]])
    _fragments(pdf, "y = 1", "# set")

    block = _block_with(_blocks(pdf, capsys), "# set")
    assert block["text"] == "if x:\n    y = 1" + " " * CODE_GAP + "# set"


# ---------------------------------------------------------------- columns

LEFT = [f"Left column line {i} of words" for i in range(6)]
RIGHT = [f"Right column line {i} of words" for i in range(6)]


def _column_pdf(path: Path, order: str, extra: Sequence[Text] = ()) -> Path:
    left = [Text(40, 100 + 12 * i + 30 * (i // 3), t) for i, t in enumerate(LEFT)]
    right = [Text(240, 100 + 12 * i + 30 * (i // 3), t) for i, t in enumerate(RIGHT)]
    if order == "rows":
        runs = [run for pair in zip(left, right, strict=True) for run in pair]
    else:
        runs = [*left, *right]
    return make_pdf(path, [[*runs, *extra]])


def test_two_column_page_drawn_row_by_row_joins_nothing_across_the_gutter(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _column_pdf(tmp_path / "a.pdf", "rows")
    lines = _raw(pdf)
    groups = {ln.group for ln in lines if ln.text in (LEFT[0], RIGHT[0])}
    assert len(groups) == 1  # left and right line of a row arrive in one block, one after another
    assert same_row(*(next(ln for ln in lines if ln.text == t) for t in (LEFT[0], RIGHT[0])))

    blocks = _blocks(pdf, capsys)
    stored = _lines(blocks)
    assert sorted(stored) == sorted(LEFT + RIGHT)
    assert not [line for line in stored if "Left" in line and "Right" in line]


def test_two_column_page_drawn_column_by_column_keeps_block_order_and_text(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _column_pdf(tmp_path / "a.pdf", "columns")
    blocks = _blocks(pdf, capsys)
    assert _lines(blocks) == LEFT + RIGHT
    sides = ["left" if b["bbox"][2] <= CENTRE else "right" for b in blocks]
    assert all(b["bbox"][2] <= CENTRE or b["bbox"][0] >= CENTRE for b in blocks)
    assert sides == sorted(sides, key=lambda side: side != "left")  # every left before every right
    assert len(blocks) > 2


def test_table_row_across_a_two_column_page_is_two_lines(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = [
        *_row(40, 300, [("Model", 0), ("88.8", 40)]),
        *_row(240, 300, [("Base", 0), ("81.2", 48)]),
    ]
    pdf = _column_pdf(tmp_path / "a.pdf", "columns", table)
    _fragments(pdf, "Model", "88.8", "Base", "81.2")

    block = _block_with(_blocks(pdf, capsys), "Model")
    assert block["text"] == "Model\t88.8\nBase\t81.2"


def test_table_row_on_a_one_column_page_is_one_line(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = _row(72, 300, [("Model", 0), ("88.8", 150), ("94.6", 60)])
    assert table[1].x > CENTRE > _len("Model") + 72  # cells on both sides of the centre
    pdf = make_pdf(tmp_path / "a.pdf", [[*table, *_body(100)]])
    _fragments(pdf, "Model", "88.8", "94.6")

    assert _block_with(_blocks(pdf, capsys), "Model")["text"] == "Model\t88.8\t94.6"


# ---------------------------------------------------------------- lookup and stability


def _mixed_book(path: Path) -> Path:
    table = _row(72, 300, [("Model", 0), ("88.8", 60), ("94.6", 60)])
    head = _row(72, 80, [("1.3", 0), ("The first program", 21)], font="hebo", size=14)
    runs = [*head, *table, *_code_row(340, "x = 1", "# set"), *_body(120)]
    return make_pdf(path, [runs], toc=[(1, "The first program", 1)])


def test_tab_survives_page_and_section_output(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = _index(_mixed_book(tmp_path / "a.pdf"), capsys)
    _, toc = run_cli(["toc", job], capsys)
    section = str(toc["sections"][0]["id"])

    _, page = run_cli(["page", job, "--page", "1"], capsys)
    _, sect = run_cli(["section", job, section], capsys)
    for doc in (page, sect):
        texts = [str(b["text"]) for b in doc["blocks"]]
        assert "Model\t88.8\t94.6" in texts
        assert "x = 1" + " " * CODE_GAP + "# set" in texts


def test_ids_and_text_are_equal_after_a_forced_index(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _mixed_book(tmp_path / "a.pdf")

    def snapshot() -> list[tuple[str, str]]:
        return [(b["id"], b["text"]) for b in open_job(_index(pdf, capsys, "--force")).blocks()]

    first = snapshot()
    assert any("\t" in text for _, text in first)
    assert snapshot() == first
