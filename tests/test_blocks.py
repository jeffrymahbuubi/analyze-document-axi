from pathlib import Path

import pymupdf
import pytest

from analyze_document_axi.contracts import Block, Table, block_id
from analyze_document_axi.pdf import Extraction, extract_pdf
from analyze_document_axi.pdf.blocks import form_blocks
from analyze_document_axi.pdf.reader import RawLine
from helpers import Text, make_pdf, make_table_block

SHA = "ab" * 32
CHAR = 6.0  # character width of Courier at 10 pt
LINE_H = 12.5  # line box height of Courier at 10 pt


def raw(
    text: str,
    x0: float,
    y0: float,
    *,
    mono: bool = False,
    group: int = 0,
    width: float | None = None,
    height: float = LINE_H,
    size: float = 10,
    bold: bool = False,
    font: str = "Helvetica",
    rebuilt: bool = False,
) -> RawLine:
    w = width if width is not None else CHAR * len(text)
    return RawLine(text, (x0, y0, x0 + w, y0 + height), font, size, bold, mono, group, rebuilt)


def code_page(runs: list[Text], tmp_path: Path) -> Extraction:
    return extract_pdf(make_pdf(tmp_path / "b.pdf", [runs]), SHA)


# --- through real PDFs ------------------------------------------------------------------------


def test_text_layer_spaces_are_kept_and_marked(tmp_path: Path) -> None:
    ext = code_page(
        [Text(72, 100, "def f(x):", "cour"), Text(72, 112, "        return  x   + 1", "cour")],
        tmp_path,
    )
    (block,) = ext.blocks
    assert block["kind"] == "code"
    assert block["text"] == "def f(x):\n        return  x   + 1"
    assert block["whitespace"] == "text-layer"
    assert block["font"]["mono"] is True


def test_indentation_rebuilt_for_a_positioned_line(tmp_path: Path) -> None:
    ext = code_page(
        [
            Text(72, 100, "def f(x):", "cour"),
            Text(72 + 4 * CHAR, 112, "return x", "cour"),
            Text(72, 124, "print(f(1))", "cour"),
        ],
        tmp_path,
    )
    (block,) = ext.blocks
    assert block["text"] == "def f(x):\n    return x\nprint(f(1))"
    assert block["whitespace"] == "geometry"


def test_one_blank_line_rebuilt(tmp_path: Path) -> None:
    ext = code_page(
        [
            Text(72, 100, "import os", "cour"),
            Text(72, 124, "def main():", "cour"),
            Text(72, 136, "    pass", "cour"),
        ],
        tmp_path,
    )
    (block,) = ext.blocks
    assert block["text"] == "import os\n\ndef main():\n    pass"
    assert block["lines"] == 4
    assert block["whitespace"] == "geometry"


def test_hyphenated_line_end_is_kept(tmp_path: Path) -> None:
    ext = code_page(
        [Text(72, 100, "A long exam-"), Text(72, 112, "ple of wrapped text.")], tmp_path
    )
    (block,) = ext.blocks
    assert block["kind"] == "text"
    assert block["text"] == "A long exam-\nple of wrapped text."
    assert block["whitespace"] is None


def test_paragraph_bbox_within_two_points(tmp_path: Path) -> None:
    words = "The quick brown fox jumps over the lazy dog again and again."
    runs = [Text(72, 130 + 12 * n, words) for n in range(4)]
    ext = code_page(runs, tmp_path)
    (block,) = ext.blocks
    right = 72 + pymupdf.get_text_length(words, fontname="helv", fontsize=10)
    x0, y0, x1, y1 = block["bbox"]
    assert x0 == pytest.approx(72, abs=2)
    assert x1 == pytest.approx(right, abs=2)
    assert y0 == pytest.approx(120, abs=2)  # first baseline 130 minus the font size
    assert y1 == pytest.approx(169, abs=2)  # last baseline 166 plus the descent
    assert all(round(v, 1) == v for v in block["bbox"])


def test_text_and_code_on_one_page_are_separate_blocks(tmp_path: Path) -> None:
    ext = code_page(
        [
            Text(72, 100, "Run this:"),
            Text(72, 130, "x = 1", "cour"),
            Text(72, 142, "y = 2", "cour"),
            Text(72, 180, "Then continue."),
        ],
        tmp_path,
    )
    assert [(b["order"], b["kind"]) for b in ext.blocks] == [(0, "text"), (1, "code"), (2, "text")]
    assert ext.blocks[1]["text"] == "x = 1\ny = 2"


def test_ids_are_equal_across_runs_and_unique(tmp_path: Path) -> None:
    runs = [[Text(72, 100, f"Paragraph {n}"), Text(72, 200, "x = 1", "cour")] for n in range(5)]
    pdf = make_pdf(tmp_path / "b.pdf", runs)
    first, second = extract_pdf(pdf, SHA), extract_pdf(pdf, SHA)
    assert [b["id"] for b in first.blocks] == [b["id"] for b in second.blocks]
    assert len({b["id"] for b in first.blocks}) == len(first.blocks) == 10
    assert extract_pdf(pdf, "cd" * 32).blocks[0]["id"] != first.blocks[0]["id"]
    one = first.blocks[3]
    assert one["id"] == block_id(SHA, one["page"], one["order"], one["bbox"])


def test_page_without_text_among_others(tmp_path: Path) -> None:
    pdf = make_pdf(
        tmp_path / "b.pdf",
        [[Text(72, 100, "first")], [], [Text(72, 100, "third"), Text(72, 300, "more")]],
        labels=[{"startpage": 0, "prefix": "", "style": "D", "firstpagenum": 1}],
    )
    ext = extract_pdf(pdf, SHA)
    assert [p["blocks"] for p in ext.pages] == [1, 0, 2]
    assert [p["label"] for p in ext.pages] == ["1", "2", "3"]
    assert [b["page"] for b in ext.blocks] == [1, 3, 3]
    assert [b["order"] for b in ext.blocks] == [0, 0, 1]


def test_extraction_facts(tmp_path: Path) -> None:
    ext = code_page([Text(72, 100, "hello")], tmp_path)
    assert ext.pdf["page_count"] == 1
    assert ext.extractor["name"] == "pymupdf"
    assert ext.extractor["version"]
    assert ext.extractor["mupdf"]
    (page,) = ext.pages
    assert page == {
        "page": 1,
        "label": None,
        "width": 432,
        "height": 648,
        "rotation": 0,
        "blocks": 1,
    }
    block = ext.blocks[0]
    assert block["furniture"] is None
    assert block["level"] is None
    assert block["section"] is None


def test_progress_every_fifty_pages(tmp_path: Path) -> None:
    pdf = make_pdf(tmp_path / "b.pdf", [[Text(72, 100, f"p{n}")] for n in range(120)])
    seen: list[tuple[int, int]] = []
    extract_pdf(pdf, SHA, lambda done, total: seen.append((done, total)))
    assert seen == [(50, 120), (100, 120), (120, 120)]


# --- rules on hand-built lines ----------------------------------------------------------------


def test_whitespace_only_lines_are_dropped() -> None:
    lines = [raw("   ", 72, 100), raw("text", 72, 112)]
    (block,) = form_blocks(1, lines, SHA)
    assert block["text"] == "text"
    assert form_blocks(1, [raw(" \xa0 ", 72, 100)], SHA) == []


def test_mupdf_block_splits_by_mono_ness() -> None:
    lines = [
        raw("Intro", 72, 100),
        raw("x = 1", 72, 112, mono=True),
        raw("Outro", 72, 124),
    ]
    blocks = form_blocks(1, lines, SHA)
    assert [(b["kind"], b["text"]) for b in blocks] == [
        ("text", "Intro"),
        ("code", "x = 1"),
        ("text", "Outro"),
    ]


def test_text_lines_of_two_mupdf_blocks_stay_two_blocks() -> None:
    lines = [raw("one", 72, 100, group=0), raw("two", 72, 112, group=1)]
    assert [b["text"] for b in form_blocks(1, lines, SHA)] == ["one", "two"]


def test_adjacent_mono_runs_merge_when_close() -> None:
    lines = [
        raw("a = 1", 72, 100, mono=True, group=0),
        raw("b = 2", 72, 112, mono=True, group=1),
    ]
    (block,) = form_blocks(1, lines, SHA)
    assert block["text"] == "a = 1\nb = 2"
    assert block["whitespace"] == "text-layer"


def test_mono_runs_far_apart_do_not_merge() -> None:
    far = 100 + 5 * LINE_H
    lines = [
        raw("a = 1", 72, 100, mono=True, group=0),
        raw("b = 2", 72, far, mono=True, group=1),
    ]
    assert len(form_blocks(1, lines, SHA)) == 2


def test_mono_runs_without_horizontal_overlap_do_not_merge() -> None:
    lines = [
        raw("a = 1", 72, 100, mono=True, group=0),
        raw("b = 2", 300, 112, mono=True, group=1),
    ]
    assert len(form_blocks(1, lines, SHA)) == 2


def test_mono_run_starting_above_the_previous_one_does_not_merge() -> None:
    lines = [
        raw("a = 1", 72, 300, mono=True, group=0),
        raw("b = 2", 72, 100, mono=True, group=1),
    ]
    assert len(form_blocks(1, lines, SHA)) == 2


def test_blank_lines_from_a_larger_gap() -> None:
    lines = [
        raw("a", 72, 100, mono=True),
        raw("b", 72, 100 + 3 * 12.0, mono=True),  # two empty lines between
    ]
    (block,) = form_blocks(1, lines, SHA)
    assert block["text"] == "a\n\n\nb"
    assert block["lines"] == 4
    assert block["whitespace"] == "geometry"


def test_no_blank_line_for_normal_leading() -> None:
    lines = [raw("a", 72, 100, mono=True), raw("b", 72, 112, mono=True)]
    (block,) = form_blocks(1, lines, SHA)
    assert block["text"] == "a\nb"


def test_indentation_is_relative_to_the_leftmost_line() -> None:
    lines = [
        raw("if x:", 90, 100, mono=True),
        raw("go()", 90 + 2 * CHAR, 112, mono=True),
        raw("    deep()", 90, 124, mono=True),  # text-layer spaces, already at the left edge
    ]
    (block,) = form_blocks(1, lines, SHA)
    assert block["text"] == "if x:\n  go()\n    deep()"
    assert block["whitespace"] == "geometry"


def test_font_is_the_dominant_one_by_characters() -> None:
    lines = [
        raw("short", 72, 100, font="Helvetica", size=10),
        raw("a much longer second line", 72, 112, font="Times", size=11, bold=True),
    ]
    (block,) = form_blocks(1, lines, SHA)
    assert block["font"] == {"name": "Times", "size": 11, "bold": True, "mono": False}


def test_order_follows_the_lines_and_ids_use_the_rounded_box() -> None:
    lines = [raw("one", 72.04, 100.04, group=0), raw("two", 72, 200, group=1)]
    first, second = form_blocks(3, lines, SHA)
    assert (first["order"], second["order"]) == (0, 1)
    assert first["bbox"][0] == 72.0
    assert first["id"] == block_id(SHA, 3, 0, first["bbox"])
    assert first["page"] == 3


def test_blocks_have_every_field_of_the_contract() -> None:
    (block,) = form_blocks(1, [raw("text", 72, 100)], SHA)
    expected = set(Block.__required_keys__)
    assert set(block) == expected


def test_a_rebuilt_line_marks_the_code_block_as_geometry() -> None:
    lines = [
        raw("x = 1", 72, 100, mono=True),
        raw("y = 2       # set", 72, 112.5, mono=True, rebuilt=True),
    ]
    (block,) = form_blocks(1, lines, SHA)
    assert block["whitespace"] == "geometry"
    assert block["text"] == "x = 1\ny = 2       # set"


def test_the_same_run_without_the_flag_stays_text_layer() -> None:
    lines = [raw("x = 1", 72, 100, mono=True), raw("y = 2       # set", 72, 112.5, mono=True)]
    (block,) = form_blocks(1, lines, SHA)
    assert block["whitespace"] == "text-layer"


def test_joined_mono_line_keeps_its_text_and_is_indented_from_its_box() -> None:
    first = raw("def f():", 72, 100, mono=True)
    joined = raw("return  1   # one", 72 + 4 * CHAR, 112.5, mono=True, rebuilt=True)
    (block,) = form_blocks(1, [first, joined], SHA)
    assert block["text"] == "def f():\n    return  1   # one"
    assert block["whitespace"] == "geometry"


def test_mixed_row_as_one_text_line_does_not_split_the_paragraph() -> None:
    lines = [
        raw("Call foo() here", 72, 100),
        raw("and then stop.", 72, 112.5),
    ]
    (block,) = form_blocks(1, lines, SHA)
    assert block["kind"] == "text"
    assert block["whitespace"] is None
    assert block["lines"] == 2


# --- table markers (rule 7) -----------------------------------------------------------------

ROWS = [
    ["Item", "Qty", "Price"],
    ["Pen", "2", "1,50"],
    ["Ink", "10", "20,00"],
    ["Pad", "4", "8,25"],
]


def marker(
    k: int = 0, y: float = 130, rows: list[list[str]] | None = None
) -> tuple[RawLine, Table]:
    """A marker line (group `-1 - k`) and the table it stands for, built as `find_tables` does."""
    table = make_table_block(1, 0, rows or ROWS, header_rows=1)["table"]
    assert table is not None
    text = "\n".join("\t".join(row) for row in rows or ROWS)
    line = RawLine(text, (72.04, y, 250.0, y + 48), "Helvetica", 8, False, False, -1 - k)
    return line, table


def test_a_marker_between_two_text_lines_gives_three_blocks_in_order() -> None:
    line, table = marker()
    lines = [raw("before", 72, 100, group=0), line, raw("after", 72, 200, group=1)]
    blocks = form_blocks(2, lines, SHA, {line.group: table})
    assert [b["kind"] for b in blocks] == ["text", "table", "text"]
    assert [b["order"] for b in blocks] == [0, 1, 2]
    assert [b["id"] for b in blocks] == [block_id(SHA, 2, b["order"], b["bbox"]) for b in blocks]
    assert [b["text"] for b in blocks] == ["before", line.text, "after"]


def test_a_table_block_holds_the_marker_text_rows_box_and_table() -> None:
    line, table = marker()
    (block,) = form_blocks(1, [line], SHA, {line.group: table})
    assert block["kind"] == "table"
    assert block["text"] == line.text
    assert block["lines"] == len(ROWS) == table["rows"]
    assert block["bbox"] == [72.0, 130.0, 250.0, 178.0]
    assert block["table"] is table
    assert block["whitespace"] is None
    assert block["font"] == {"name": "Helvetica", "size": 8, "bold": False, "mono": False}
    assert (block["furniture"], block["level"], block["section"]) == (None, None, None)
    assert set(block) == set(Block.__required_keys__)
    assert all(row.count("\t") == table["cols"] - 1 for row in block["text"].split("\n"))


def test_a_marker_between_two_mono_runs_keeps_them_two_code_blocks() -> None:
    line, table = marker(y=112)
    lines = [
        raw("a = 1", 72, 100, mono=True, group=0),
        line,
        raw("b = 2", 72, 112 + 48, mono=True, group=1),
    ]
    blocks = form_blocks(1, lines, SHA, {line.group: table})
    assert [b["kind"] for b in blocks] == ["code", "table", "code"]
    assert [b["text"] for b in blocks if b["kind"] == "code"] == ["a = 1", "b = 2"]


def test_the_same_two_mono_runs_without_the_marker_still_merge() -> None:
    lines = [raw("a = 1", 72, 100, mono=True, group=0), raw("b = 2", 72, 112, mono=True, group=1)]
    assert len(form_blocks(1, lines, SHA)) == 1


def test_two_neighbouring_markers_give_two_table_blocks() -> None:
    first, one = marker(0, y=100)
    second, two = marker(1, y=170)
    blocks = form_blocks(1, [first, second], SHA, {first.group: one, second.group: two})
    assert [b["kind"] for b in blocks] == ["table", "table"]
    assert blocks[0]["table"] is one and blocks[1]["table"] is two
    assert blocks[0]["id"] != blocks[1]["id"]


def test_other_blocks_keep_table_none_beside_a_table() -> None:
    line, table = marker()
    lines = [
        raw("title", 72, 80, group=0),
        raw("x = 1", 72, 100, mono=True, group=1),
        line,
        raw("tail", 72, 300, group=2),
    ]
    blocks = form_blocks(1, lines, SHA, {line.group: table})
    assert [b["table"] is None for b in blocks] == [True, True, False, True]


def test_no_tables_and_an_empty_mapping_give_todays_result() -> None:
    lines = [
        raw("one", 72, 100, group=0),
        raw("a = 1", 72, 130, mono=True, group=1),
        raw("b = 2", 72, 142, mono=True, group=1),
        raw("two", 72, 300, group=2),
    ]
    expected = form_blocks(1, lines, SHA)
    assert form_blocks(1, lines, SHA, None) == expected
    assert form_blocks(1, lines, SHA, {}) == expected
    assert all(b["table"] is None for b in expected)


def test_a_mapping_for_other_groups_changes_nothing() -> None:
    _, table = marker()
    lines = [raw("one", 72, 100, group=0), raw("two", 72, 200, group=1)]
    assert form_blocks(1, lines, SHA, {-1: table}) == form_blocks(1, lines, SHA)
