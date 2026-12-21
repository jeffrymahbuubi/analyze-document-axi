"""Rules U1 and U2 of `fix-unnumbered-outline-headings`: unnumbered heads and the closed zone.

Invented blocks only: bold sans heads of 9 points over a body of 10 points.
"""

import pytest

from analyze_document_axi.contracts import Block, PageRecord
from analyze_document_axi.pdf.references import add_references
from analyze_document_axi.structure.headings import (
    HeadWord,
    detect_headings,
    outline_levels,
    unnumbered_head,
)
from helpers import make_block

PARAGRAPH = "This is an ordinary paragraph of body text. " * 4
SANS = "FormataOTF-Bold"
ITALIC = "FormataOTF-Italic"
BODY = "TimesLTStd-Roman"


def styled(
    page: int,
    order: int,
    text: str,
    *,
    name: str = SANS,
    size: float = 9.0,
    bold: bool = True,
) -> Block:
    block = make_block(page, order, text, size=size, bold=bold)
    block["font"]["name"] = name
    return block


def paper(*middle: Block) -> list[Block]:
    """Body paragraphs first (indices 0 to 3), so that the body font and size are known."""
    body: list[Block] = []
    for i in range(4):
        block = make_block(5, 50 + i, PARAGRAPH, size=10)
        block["font"]["name"] = BODY
        body.append(block)
    return [*body, *middle]


def italic(page: int, order: int, text: str) -> Block:
    return styled(page, order, text, name=ITALIC, bold=False)


def gap() -> Block:
    """One body paragraph: the text that stands between two real headings."""
    block = make_block(1, 90, PARAGRAPH, size=10)
    block["font"]["name"] = BODY
    return block


def roman(*numerals: str) -> list[Block]:
    """Roman headings with one body paragraph between each two of them."""
    out: list[Block] = []
    for i, n in enumerate(numerals):
        if i:
            out.append(gap())
        out.append(styled(1, i, f"{n}. SECTION {n}"))
    return out


@pytest.mark.parametrize(
    ("text", "kind"),
    [
        ("REFERENCES", "references"),
        ("Bibliography.", "references"),
        ("references:", "references"),
        ("ACKNOWLEDGMENT", "word"),
        ("ACKNOWLEDGMENTS", "word"),
        ("Acknowledgement", "word"),
        ("ACKNOWLEDGEMENTS.", "word"),
        ("NOMENCLATURE", "word"),
        ("BIOGRAPHY", "word"),
        ("BIOGRAPHIES", "word"),
        ("APPENDIX", "appendix"),
        ("Appendices", "appendix"),
        ("APPENDIX A", "appendix"),
        ("APPENDIX II\nPROOF OF THE MAIN RESULT", "appendix"),
        ("APPENDIX B: ADDITIONAL RESULTS", "appendix"),
        ("APPENDIX 3  EXTRA\tTABLES", "appendix"),
    ],
)
def test_unnumbered_head_reads_the_known_words(text: str, kind: HeadWord) -> None:
    assert unnumbered_head(text) == kind


@pytest.mark.parametrize(
    "text",
    [
        "[1] A. Writer, B. Author,",
        "1https://example.org/models/demo",
        "AI. ANALYSIS OF PARAMETERS",
        "Appendix B of the report is online.",
        "REFERENCES\nA. Writer et al., Title,",
        "REFERENCES AND NOTES",
        "CONFLICT OF INTEREST",
        "IEEE, 2021.",
    ],
)
def test_unnumbered_head_rejects_everything_else(text: str) -> None:
    assert unnumbered_head(text) is None


def test_references_heading_is_level_one() -> None:
    blocks = paper(*roman("I", "II", "III"), styled(3, 0, "REFERENCES"))
    assert outline_levels(blocks, 10) == {4: 1, 6: 1, 8: 1, 9: 1}


def test_head_word_before_the_first_numbered_heading_is_no_heading() -> None:
    blocks = paper(styled(1, 0, "NOMENCLATURE"), *roman("I", "II"))
    levels = outline_levels(blocks, 10)
    assert 4 not in levels
    assert levels[5] == levels[7] == 1


def test_reference_entry_in_the_head_font_is_no_heading() -> None:
    heads = [
        styled(1, 0, "I. INTRODUCTION", size=8.0),
        gap(),
        styled(1, 1, "II. CONCLUSION", size=8.0),
        styled(2, 0, "REFERENCES", size=8.0),
        styled(2, 1, "[1] A. Writer, B. Author, and C. Example,", size=8.0),
    ]
    levels = outline_levels(paper(*heads), 10)
    assert set(levels) == {4, 6, 7}


def test_footnote_in_the_head_font_is_no_heading_and_keeps_the_letters() -> None:
    heads = [
        styled(1, 0, "I. INTRODUCTION"),
        gap(),
        styled(1, 1, "II. METHOD"),
        gap(),
        styled(1, 2, "III. DATA"),
        gap(),
        styled(1, 3, "IV. MODEL"),
        gap(),
        styled(1, 4, "V. EXPERIMENTS"),
        italic(1, 5, "A. Settings"),
        styled(1, 6, "1https://example.org/models/demo"),
        italic(1, 7, "B. Datasets"),
        gap(),
        styled(2, 0, "VI. CONCLUSION"),
    ]
    levels = outline_levels(paper(*heads), 10)
    positions = (4, 6, 8, 10, 12, 13, 14, 15, 17)
    assert [levels.get(i) for i in positions] == [1, 1, 1, 1, 1, 2, None, 2, 1]


@pytest.mark.parametrize("word", ["ACKNOWLEDGMENT", "Acknowledgements", "ACKNOWLEDGMENT."])
def test_acknowledgment_in_either_spelling(word: str) -> None:
    blocks = paper(*roman("I", "II"), styled(2, 0, word))
    assert outline_levels(blocks, 10)[7] == 1


def test_appendix_with_a_label_and_a_title_line() -> None:
    blocks = paper(*roman("I", "II"), styled(2, 0, "APPENDIX A\nPROOF OF THEOREM 1"))
    blocks[-1]["lines"] = 2
    assert outline_levels(blocks, 10)[7] == 1
    assert detect_headings(blocks) == 3
    assert blocks[7]["kind"] == "heading"


def test_appendix_with_a_title_on_the_same_line() -> None:
    blocks = paper(
        *roman("I", "II"),
        styled(2, 0, "APPENDIX B: ADDITIONAL RESULTS"),
        styled(2, 1, "Appendix B of the report is online."),
    )
    levels = outline_levels(blocks, 10)
    assert levels[7] == 1
    assert 8 not in levels


def test_another_appendix_label_stays_text() -> None:
    blocks = paper(*roman("I", "II"), styled(2, 0, "REFERENCES"), styled(3, 0, "AI. ANALYSIS"))
    detect_headings(blocks)
    assert blocks[7]["kind"] == "heading"
    assert blocks[8]["kind"] == "text"


def test_author_initial_after_the_references_is_no_heading() -> None:
    blocks = paper(
        *roman("I", "II"),
        styled(2, 0, "REFERENCES"),
        styled(2, 1, 'A. Writer et al., "A paper on edges,"', size=8.0, bold=False),
    )
    assert 8 not in outline_levels(blocks, 10)
    detect_headings(blocks)
    assert blocks[8]["kind"] == "text"


def test_series_member_inside_the_reference_list_is_no_heading() -> None:
    blocks = paper(
        *roman("I", "II", "III", "IV"),
        gap(),
        styled(2, 0, "REFERENCES"),
        styled(2, 1, 'V. Example and W. Writer, "Learning,"'),
    )
    levels = outline_levels(blocks, 10)
    assert sorted(levels) == [4, 6, 8, 10, 12]
    assert detect_headings(blocks) == 5
    assert blocks[13]["kind"] == "text"


def test_appendix_after_the_references_reopens_the_labels() -> None:
    blocks = paper(
        *roman("I", "II"),
        styled(2, 0, "REFERENCES"),
        styled(2, 1, "APPENDIX"),
        italic(2, 2, "A. Proof of Lemma 1"),
    )
    levels = outline_levels(blocks, 10)
    assert (levels[8], levels[9]) == (1, 2)


def test_acknowledgment_after_the_references_keeps_the_zone_closed() -> None:
    blocks = paper(
        *roman("I", "II"),
        styled(2, 0, "REFERENCES"),
        styled(2, 1, "ACKNOWLEDGMENT"),
        italic(2, 2, "A. Writer thanks the reviewers."),
    )
    levels = outline_levels(blocks, 10)
    assert levels[8] == 1
    assert 9 not in levels


def test_references_with_a_split_entry_line_stay_one_list() -> None:
    pages: list[PageRecord] = [
        {"page": n, "label": None, "width": 432.0, "height": 648.0, "rotation": 0, "blocks": 0}
        for n in (1, 2)
    ]
    entry = [
        styled(2, 1, '[1] A. Writer, B. Author, and C. Example, "One," 2020.', size=8.0),
        styled(2, 2, '[2] D. Person, "Two," 2021.', size=8.0),
        styled(2, 3, 'A. Writer et al., "Two, continued," 2022.', size=8.0, bold=False),
        styled(2, 4, '[3] E. Other, "Three," 2023.', size=8.0),
    ]
    blocks = paper(
        styled(1, 0, "I. INTRODUCTION", size=8.0), gap(), styled(1, 1, "II. METHOD", size=8.0)
    )
    blocks.append(styled(2, 0, "REFERENCES", size=8.0))
    blocks.extend(entry)
    detect_headings(blocks)
    assert [blocks[i]["kind"] for i in (4, 6, 7)] == ["heading"] * 3
    assert all(b["kind"] == "text" for b in blocks[8:])
    add_references(pages, blocks)
    assert [b["kind"] for b in blocks[8:]] == ["reference"] * 4
    assert [b.get("reference", {}).get("entry") for b in blocks[8:]] == [1, 2, 2, 3]
    assert not any(b["kind"] == "heading" for b in blocks[8:])
