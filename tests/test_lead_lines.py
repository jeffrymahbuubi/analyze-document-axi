"""Lead lines in another font form their own block (blocks.py rule 8, H1). Invented data only."""

from pathlib import Path

import pytest

from analyze_document_axi.pdf import extract_pdf
from analyze_document_axi.pdf.blocks import MAX_LEAD_LINES, OUTLINE_LABEL, form_blocks
from analyze_document_axi.pdf.reader import RawLine
from helpers import Text, make_pdf, make_table_block

SHA = "cd" * 32
BOLD_SANS = ("Sans-Bold", 9.0, True)
SERIF = ("Serif", 10.0, False)
ITALIC = ("Serif-Italic", 10.0, False)


def line(
    text: str,
    y: float,
    face: tuple[str, float, bool] = SERIF,
    *,
    group: int = 0,
    mono: bool = False,
) -> RawLine:
    font, size, bold = face
    return RawLine(text, (72.0, y, 72.0 + 5 * len(text), y + 12.0), font, size, bold, mono, group)


def body(first_y: float, count: int, group: int = 0) -> list[RawLine]:
    return [
        line(f"body line {i} of the paragraph", first_y + 12 * i, group=group) for i in range(count)
    ]


def texts(lines: list[RawLine]) -> list[str]:
    return [block["text"] for block in form_blocks(1, lines, SHA)]


def test_constants() -> None:
    assert MAX_LEAD_LINES == 3


@pytest.mark.parametrize("text", ["IV. Eval", "B. Setup", "12) Item", "a: Item", "a) Item"])
def test_outline_labels_match(text: str) -> None:
    assert OUTLINE_LABEL.match(text)


@pytest.mark.parametrize("text", ["1. Item", "(a) Item", "AB. Item", "A.Item", "12. Item", "IV."])
def test_not_outline_labels(text: str) -> None:
    assert OUTLINE_LABEL.match(text) is None


def test_heading_above_its_paragraph() -> None:
    lines = [line("I. INTRODUCTION", 100, BOLD_SANS), *body(112, 7)]
    out = texts(lines)
    assert len(out) == 2
    assert out[0] == "I. INTRODUCTION"
    assert out[1].count("\n") == 6


def test_heading_of_two_lines() -> None:
    lines = [
        line("A. CHALLENGES IN EXTRACTING", 100, ITALIC),
        line("KEY FIELDS", 112, ITALIC),
        *body(124, 3),
    ]
    out = texts(lines)
    assert out[0] == "A. CHALLENGES IN EXTRACTING\nKEY FIELDS"
    assert len(out) == 2


def test_two_headings_in_a_row() -> None:
    lines = [
        line("IV. EVALUATION", 100, BOLD_SANS),
        line("A. SETUP", 112, ITALIC),
        *body(124, 3),
    ]
    out = texts(lines)
    assert [o.split("\n")[0] for o in out] == [
        "IV. EVALUATION",
        "A. SETUP",
        "body line 0 of the paragraph",
    ]


def test_first_line_without_a_label_stays_one_block() -> None:
    lines = [line("JANE EXAMPLE received the Ph.D. degree", 100, BOLD_SANS), *body(112, 3)]
    assert len(texts(lines)) == 1


def test_label_in_the_body_font_stays_one_block() -> None:
    lines = [
        line("A. Author, B. Writer, and C. Third", 100),
        *body(112, 3),
    ]
    assert len(texts(lines)) == 1


def test_more_than_three_lines_stays_whole() -> None:
    lines = [
        *[line(f"1) First item {i}", 100 + 12 * i, ITALIC) for i in range(4)],
        *body(148, 3),
    ]
    assert len(texts(lines)) == 1


def test_three_lead_lines_split() -> None:
    lines = [
        *[line(f"A. Title part {i}", 100 + 12 * i, ITALIC) for i in range(3)],
        *body(136, 2),
    ]
    assert len(texts(lines)) == 2


def test_mono_line_never_splits() -> None:
    lines = [
        line("I. code", 100, ("Mono", 9.0, False), mono=True),
        line("more code", 112, ("Mono", 10.0, False), mono=True),
    ]
    assert len(texts(lines)) == 1


def test_table_marker_resets_the_lead_zone() -> None:
    # The italic line ends the lead zone of group 0; after the marker the zone is open again.
    marker = line("a\tb", 150, group=7)
    table = make_table_block(1, 0, [["a", "b"]])["table"]
    assert table is not None
    lines = [
        *body(100, 3),
        line("x", 140, ITALIC),
        marker,
        line("B. Setup", 170, ITALIC),
        *body(182, 2),
    ]
    out = [b["text"] for b in form_blocks(1, lines, SHA, {7: table})]
    assert "B. Setup" in out


def test_font_change_after_the_lead_zone_does_not_split() -> None:
    lines = [
        line("I. HEAD", 100, BOLD_SANS),
        line("I. HEAD", 112, BOLD_SANS),
        *body(124, 1),
        line("A. Late label in italics", 136, ITALIC),
        line("tail", 148),
    ]
    out = texts(lines)
    assert len(out) == 2  # heading, then everything else stays together
    assert out[1].splitlines()[-1] == "tail"


def test_new_group_starts_a_new_lead_zone() -> None:
    lines = [
        *body(100, 2, group=0),
        line("II. NEXT", 140, BOLD_SANS, group=1),
        *body(152, 2, group=1),
    ]
    out = texts(lines)
    assert out[1] == "II. NEXT"
    assert len(out) == 3


def test_through_a_real_pdf(tmp_path: Path) -> None:
    runs = [Text(72, 100, "I. INTRODUCTION", "hebo", 9)] + [
        Text(72, 112 + 11 * i, f"Body text line number {i} here.", "helv", 10) for i in range(4)
    ]
    ext = extract_pdf(make_pdf(tmp_path / "p.pdf", [runs]), SHA)
    assert ext.blocks[0]["text"] == "I. INTRODUCTION"
    assert len(ext.blocks) == 2
