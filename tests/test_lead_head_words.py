"""Head words as lead lines (blocks.py rule 8, rule S of `fix-outline-heading-followups`).

Invented data only: head lines in a bold sans type of 9 points over serif body lines of 10 points.
"""

from pathlib import Path

import pytest

from analyze_document_axi.pdf import extract_pdf
from analyze_document_axi.pdf.blocks import form_blocks
from analyze_document_axi.pdf.reader import RawLine
from analyze_document_axi.structure.headings import detect_headings
from helpers import Text, make_pdf

SHA = "ef" * 32
BOLD_SANS = ("Sans-Bold", 9.0, True)
SERIF = ("Serif", 10.0, False)
ITALIC = ("Serif-Italic", 10.0, False)
MONO = ("Mono", 9.0, False)

Face = tuple[str, float, bool]


def line(
    text: str,
    y: float,
    face: Face = SERIF,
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


def heads(texts_: list[str], first_y: float = 100.0, face: Face = BOLD_SANS) -> list[RawLine]:
    return [line(text, first_y + 12 * i, face) for i, text in enumerate(texts_)]


def texts(lines: list[RawLine]) -> list[str]:
    return [block["text"] for block in form_blocks(1, lines, SHA)]


def test_acknowledgment_above_its_paragraph() -> None:
    out = texts([*heads(["ACKNOWLEDGMENT"]), *body(112, 3)])
    assert len(out) == 2
    assert out[0] == "ACKNOWLEDGMENT"
    assert out[1].count("\n") == 2


def test_appendix_with_a_label_and_a_title_line() -> None:
    out = texts([*heads(["APPENDIX A", "EXAMPLE OF THE METRICS"]), *body(124, 3)])
    assert len(out) == 2
    assert out[0] == "APPENDIX A\nEXAMPLE OF THE METRICS"
    assert out[1].startswith("body line 0")


def test_appendix_with_two_title_lines_splits() -> None:
    out = texts([*heads(["APPENDIX", "PROOF OF THE", "MAIN RESULT"]), *body(136, 3)])
    assert len(out) == 2
    assert out[0] == "APPENDIX\nPROOF OF THE\nMAIN RESULT"


def test_appendix_with_three_title_lines_stays_whole() -> None:
    four = ["APPENDIX", "PROOF OF THE", "MAIN RESULT", "IN DETAIL"]
    assert len(texts([*heads(four), *body(148, 3)])) == 1


@pytest.mark.parametrize(
    "head",
    [
        "REFERENCES",
        "Bibliography.",
        "Acknowledgements",
        "NOMENCLATURE",
        "BIOGRAPHIES",
        "APPENDIX B: ADDITIONAL RESULTS",
    ],
)
def test_single_head_line_is_split_off(head: str) -> None:
    out = texts([*heads([head]), *body(112, 3)])
    assert len(out) == 2
    assert out[0] == head


def test_head_word_then_italic_label_then_body_gives_three_blocks() -> None:
    lines = [
        *heads(["APPENDIX A", "PROOFS"]),
        line("A. Proof of Lemma 1", 124, ITALIC),
        *body(136, 3),
    ]
    out = texts(lines)
    assert out[:2] == ["APPENDIX A\nPROOFS", "A. Proof of Lemma 1"]
    assert len(out) == 3


def test_head_word_in_the_font_of_its_paragraph_stays_one_block() -> None:
    lines = [line("Acknowledgment", 100), *body(112, 3)]
    assert len(texts(lines)) == 1


def test_sentence_that_starts_with_a_head_word_stays_one_block() -> None:
    lines = [line("References to earlier work are given below", 100, ITALIC), *body(112, 3)]
    assert len(texts(lines)) == 1


def test_appendix_sentence_stays_one_block() -> None:
    lines = [line("Appendix B of the report is online.", 100, ITALIC), *body(112, 3)]
    assert len(texts(lines)) == 1


def test_head_word_of_two_lines_stays_one_block() -> None:
    lines = [*heads(["ACKNOWLEDGMENT", "OF FUNDING"]), *body(124, 3)]
    assert len(texts(lines)) == 1


def test_head_word_after_the_lead_zone_does_not_split() -> None:
    lines = [
        *body(100, 2),
        line("a note in italics", 124, ITALIC),
        line("ACKNOWLEDGMENT", 136, BOLD_SANS),
        *body(148, 2),
    ]
    out = texts(lines)
    assert len(out) == 1
    assert "ACKNOWLEDGMENT" in out[0]


def test_fixed_pitch_head_word_never_splits() -> None:
    lines = [
        line("REFERENCES", 100, MONO, mono=True),
        line("code line one", 112, ("Mono", 10.0, False), mono=True),
        line("code line two", 124, ("Mono", 10.0, False), mono=True),
    ]
    assert len(texts(lines)) == 1


def test_chain_to_the_heading_pass() -> None:
    lines = [
        line("I. INTRODUCTION", 100, BOLD_SANS, group=0),
        *body(112, 4, group=0),
        line("II. METHOD", 200, BOLD_SANS, group=1),
        *body(212, 4, group=1),
        line("ACKNOWLEDGMENT", 300, BOLD_SANS, group=2),
        *body(312, 3, group=2),
        line("REFERENCES", 400, BOLD_SANS, group=3),
    ]
    blocks = form_blocks(1, lines, SHA)
    assert len(blocks) == 7
    detect_headings(blocks)
    kinds = [(b["text"].split("\n")[0], b["kind"], b["level"]) for b in blocks]
    heads_found = [k for k in kinds if k[1] == "heading"]
    assert heads_found == [
        ("I. INTRODUCTION", "heading", 1),
        ("II. METHOD", "heading", 1),
        ("ACKNOWLEDGMENT", "heading", 1),
        ("REFERENCES", "heading", 1),
    ]
    assert [b["kind"] for b in blocks if b["text"].startswith("body line")] == ["text"] * 3


def test_through_a_real_pdf(tmp_path: Path) -> None:
    runs = [Text(72, 100, "ACKNOWLEDGMENT", "hebo", 9)] + [
        Text(72, 112 + 11 * i, f"Body text line number {i} here.", "helv", 10) for i in range(3)
    ]
    ext = extract_pdf(make_pdf(tmp_path / "p.pdf", [runs]), SHA)
    assert ext.blocks[0]["text"] == "ACKNOWLEDGMENT"
    assert len(ext.blocks) == 2
    assert ext.blocks[1]["text"].startswith("Body text line number 0")
    assert ext.blocks[1]["text"].count("\n") == 2
