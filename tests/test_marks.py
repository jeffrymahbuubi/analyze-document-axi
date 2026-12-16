"""Rule M (`pdf/marks.py`): raised marks from span dictionaries and from drawn PDFs."""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from pathlib import Path
from typing import Any

import pymupdf

from analyze_document_axi.pdf.marks import MAX_MARK, RAISED_RISE, RAISED_SIZE, line_marks
from analyze_document_axi.pdf.raw import RawMark
from analyze_document_axi.pdf.reader import read_pdf
from helpers import Text, make_pdf, note_line, raised


def span(
    text: str, size: float, base: float, x0: float = 0.0, width: float = 20.0
) -> dict[str, Any]:
    """A MuPDF span: `base` is the baseline (origin y), the box reaches 0.8 size above it."""
    return {
        "text": text,
        "size": size,
        "origin": (x0, base),
        "bbox": (x0, base - 0.8 * size, x0 + width, base + 0.2 * size),
        "font": "Helvetica",
        "flags": 0,
    }


def test_constants_are_the_frozen_ones() -> None:
    assert (RAISED_SIZE, RAISED_RISE, MAX_MARK) == (0.85, 0.5, 4)


def test_mark_after_a_word() -> None:
    spans = [span("per million tokens.", 10, 100), span("1", 7, 96.5, x0=90, width=3.4)]
    assert line_marks(spans) == [RawMark("1", (90.0, 90.9, 93.4, 97.9), False)]


def test_mark_at_the_start_of_a_note_is_lead() -> None:
    spans = [span("1", 6, 97.6, width=3), span("Code is available.", 8, 100, x0=4)]
    marks = line_marks(spans)
    assert [(m.text, m.lead) for m in marks] == [("1", True)]


def test_same_baseline_is_no_mark() -> None:
    assert line_marks([span("H", 10, 100), span("2", 7, 100, x0=8)]) == []


def test_rise_below_the_limit_is_no_mark() -> None:
    assert line_marks([span("word", 10, 100), span("2", 7, 99.6, x0=30)]) == []
    assert len(line_marks([span("word", 10, 100), span("2", 7, 99.5, x0=30)])) == 1


def test_size_above_the_limit_is_no_mark() -> None:
    assert line_marks([span("word", 10, 100), span("2", 8.6, 96, x0=30)]) == []
    assert len(line_marks([span("word", 10, 100), span("2", 8.5, 96, x0=30)])) == 1


def test_one_span_line_has_no_mark() -> None:
    assert line_marks([span("1", 7, 96)]) == []
    assert line_marks([]) == []


def test_blank_spans_are_not_inked() -> None:
    spans = [span("  ", 7, 96), span("word", 10, 100, x0=5)]
    assert line_marks(spans) == []
    spans = [span("word", 10, 100), span(" ", 7, 96, x0=30), span("1", 7, 96, x0=32)]
    assert [(m.text, m.lead) for m in line_marks(spans)] == [("1", False)]


def test_a_piece_of_five_characters_is_no_mark() -> None:
    long = [span("word is long", 10, 100), span("12345", 7, 96, x0=60)]
    assert line_marks(long) == []
    assert [
        m.text for m in line_marks([span("word is long", 10, 100), span("1234", 7, 96, x0=60)])
    ] == ["1234"]


def test_the_longest_piece_is_never_a_mark() -> None:
    # the small raised piece is the longest, so the large one is the reference and is not raised
    spans = [span("ab", 10, 100), span("abcd", 6, 96, x0=20)]
    assert line_marks(spans) == []


def test_tie_goes_to_the_first_span() -> None:
    spans = [span("ab", 10, 100), span("cd", 7, 96, x0=20)]
    assert [m.text for m in line_marks(spans)] == ["cd"]
    spans = [span("ab", 7, 96), span("cd", 10, 100, x0=20)]
    assert line_marks(spans) == []


def test_text_is_stripped_and_cleaned() -> None:
    spans = [span("word", 10, 100), span(" 1 ", 7, 96, x0=30), span("\ud800", 7, 96, x0=40)]
    assert [m.text for m in line_marks(spans)] == ["1", "�"]


def test_two_marks_in_one_line_keep_order() -> None:
    spans = [
        span("word", 10, 100),
        span("8", 7, 96, x0=30),
        span(",", 7, 96, x0=34),
        span("9", 7, 96, x0=36),
    ]
    assert [m.text for m in line_marks(spans)] == ["8", ",", "9"]


def test_read_pdf_reads_a_mark_and_a_note(tmp_path: Path) -> None:
    runs = raised(72, 100, "per million tokens.", "1", after=" Next words.")
    runs += note_line(72, 560, "1", "Code is available online.")
    page = read_pdf(make_pdf(tmp_path / "m.pdf", [runs])).pages[0]
    assert [(m.text, m.lead) for m in page.marks] == [("1", False), ("1", True)]
    body, note = page.marks
    assert body.bbox[1] < 100 - 2 and body.bbox[0] > 72
    assert note.bbox[1] > 550
    assert page.lines[0].text.startswith("per million tokens.1")  # text is unchanged
    assert [line.text for line in page.lines] == [
        "per million tokens.1 Next words.",
        "1Code is available online.",
    ]


def test_read_pdf_exponent_is_a_mark_without_a_note(tmp_path: Path) -> None:
    runs = raised(72, 100, "x", "2", after=" is large.")
    page = read_pdf(make_pdf(tmp_path / "m.pdf", [runs])).pages[0]
    assert [m.text for m in page.marks] == ["2"]


def test_read_pdf_plain_text_has_no_marks(tmp_path: Path) -> None:
    runs = [Text(72, 100, "Plain text line."), Text(72, 112, "Another line.", size=8)]
    assert read_pdf(make_pdf(tmp_path / "m.pdf", [runs])).pages[0].marks == []


def test_read_pdf_marks_are_per_page(tmp_path: Path) -> None:
    pages = [[Text(72, 100, "No marks.")], raised(72, 100, "A claim.", "3")]
    pdf = read_pdf(make_pdf(tmp_path / "m.pdf", pages))
    assert [len(p.marks) for p in pdf.pages] == [0, 1]


def test_read_pdf_rotated_page_has_no_marks(tmp_path: Path) -> None:
    doc = pymupdf.open()
    page = doc.new_page(width=432, height=648)
    for run in raised(72, 100, "per million tokens.", "1"):
        page.insert_text((run.x, run.y), run.text, fontname=run.font, fontsize=run.size)
    page.set_rotation(90)
    path = tmp_path / "rotated.pdf"
    path.write_bytes(doc.tobytes())
    doc.close()
    raw = read_pdf(path).pages[0]
    assert raw.rotation == 90
    assert raw.marks == []
    assert raw.lines[0].text == "per million tokens.1"
