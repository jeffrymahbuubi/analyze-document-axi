from analyze_document_axi.contracts import Block
from analyze_document_axi.structure.headings import (
    body_font,
    detect_headings,
    outline_levels,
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
    mono: bool = False,
    furniture: str | None = None,
) -> Block:
    block = make_block(
        page,
        order,
        text,
        size=size,
        bold=bold,
        mono=mono,
        furniture=furniture,  # type: ignore[arg-type]
    )
    block["font"]["name"] = name
    return block


def body(count: int = 4, start: int = 50) -> list[Block]:
    out: list[Block] = []
    for i in range(count):
        block = make_block(5, start + i, PARAGRAPH, size=10)
        block["font"]["name"] = BODY
        out.append(block)
    return out


def gap() -> Block:
    """One body paragraph: the text that stands between two real headings."""
    block = make_block(1, 90, PARAGRAPH, size=10)
    block["font"]["name"] = BODY
    return block


def paper(*middle: Block) -> list[Block]:
    """Body paragraphs first, so that the body font and size are known."""
    return [*body(), *middle]


def kinds(blocks: list[Block]) -> list[tuple[str, int | None]]:
    return [(b["kind"], b["level"]) for b in blocks]


def test_body_font_is_the_name_with_most_characters_at_the_body_size() -> None:
    blocks = [*body(), styled(1, 0, PARAGRAPH * 20, name="Other", size=12, bold=False)]
    assert body_font(blocks, 10) == BODY
    assert body_font([make_block(1, 0, "x", kind="code", mono=True)], 10) is None


def test_roman_sections() -> None:
    heads = [
        styled(1, 0, "I. INTRODUCTION"),
        gap(),
        styled(1, 1, "II. RELATED WORK"),
        gap(),
        styled(2, 0, "III. METHOD"),
    ]
    blocks = paper(*heads)
    assert outline_levels(blocks, 10) == {4: 1, 6: 1, 8: 1}
    assert detect_headings(blocks) == 3
    assert kinds(blocks[4::2]) == [("heading", 1)] * 3


def test_a_lone_roman_numeral_is_no_heading() -> None:
    blocks = paper(styled(1, 0, "I. Overview", name=ITALIC, bold=False))
    assert outline_levels(blocks, 10) == {}
    assert detect_headings(blocks) == 0
    assert blocks[-1]["kind"] == "text"


def test_body_font_block_is_no_candidate() -> None:
    heads = [styled(1, 0, "I. INTRODUCTION"), styled(1, 1, "II. Second point of the list")]
    heads[1]["font"].update(name=BODY, size=10, bold=False)
    blocks = paper(*heads)
    assert outline_levels(blocks, 10) == {}  # no II. left: the series has one member


def test_roman_numeral_that_is_also_a_letter() -> None:
    heads = [
        styled(1, 0, "I. ONE"),
        gap(),
        styled(1, 1, "II. TWO"),
        gap(),
        styled(1, 2, "III. THREE"),
        gap(),
        styled(1, 3, "IV. EVALUATION"),
        styled(1, 4, "A. Setup", name=ITALIC, bold=False),
        styled(1, 5, "B. Data", name=ITALIC, bold=False),
        styled(1, 6, "C. Limits", name=ITALIC, bold=False),
        gap(),
        styled(2, 0, "V. RESULTS"),
    ]
    blocks = paper(*heads)
    levels = outline_levels(blocks, 10)
    assert [levels[i] for i in (4, 6, 8, 10, 11, 12, 13, 15)] == [1, 1, 1, 1, 2, 2, 2, 1]


def test_four_levels() -> None:
    heads = [
        styled(1, 0, "I. INTRO"),
        gap(),
        styled(1, 1, "II. METHOD"),
        gap(),
        styled(1, 2, "III. METHOD"),
        styled(1, 3, "A. SETUP", name="FormataOTFMdIt", bold=False),
        styled(1, 4, "1) DATA COLLECTION", name="FormataOTF-Reg", bold=False),
        styled(1, 5, "a: STOP WORDS", name=ITALIC, bold=False),
    ]
    blocks = paper(*heads)
    levels = outline_levels(blocks, 10)
    assert [levels[i] for i in range(9, 12)] == [2, 3, 4]
    detect_headings(blocks)
    assert [b["level"] for b in blocks[9:]] == [2, 3, 4]


def test_letters_start_again() -> None:
    heads = [
        styled(1, 0, "I. INTRO"),
        gap(),
        styled(1, 1, "II. RELATED WORK"),
        styled(1, 2, "A. DATASETS", name=ITALIC, bold=False),
        styled(1, 3, "B. LIMITS", name=ITALIC, bold=False),
        gap(),
        styled(2, 0, "III. METHOD"),
        styled(2, 1, "A. FRAMEWORK", name=ITALIC, bold=False),
    ]
    levels = outline_levels(paper(*heads), 10)
    assert [levels[i] for i in (4, 6, 7, 8, 10, 11)] == [1, 1, 2, 2, 1, 2]


def test_numbers_and_lower_letters_start_again() -> None:
    heads = [
        styled(1, 0, "I. INTRO"),
        gap(),
        styled(1, 1, "II. METHOD"),
        styled(1, 2, "A. FIRST", name=ITALIC, bold=False),
        styled(1, 3, "1) one", name=ITALIC, bold=False),
        styled(1, 4, "a: first", name=ITALIC, bold=False),
        styled(1, 5, "2) two", name=ITALIC, bold=False),
        styled(1, 6, "a) second", name=ITALIC, bold=False),
        styled(1, 7, "B. SECOND", name=ITALIC, bold=False),
        styled(1, 8, "1) one again", name=ITALIC, bold=False),
    ]
    levels = outline_levels(paper(*heads), 10)
    assert [levels[i] for i in (4, 6, 7, 8, 9, 10, 11, 12, 13)] == [1, 1, 2, 3, 4, 3, 4, 2, 3]


def test_out_of_order_label_stays_text() -> None:
    heads = [
        styled(1, 0, "I. INTRO"),
        gap(),
        styled(1, 1, "II. METHOD"),
        styled(1, 2, "A. SETUP", name=ITALIC, bold=False),
        styled(1, 3, "C. Wick and A. Writer", name=ITALIC, bold=False),
    ]
    blocks = paper(*heads)
    assert 8 not in outline_levels(blocks, 10)
    detect_headings(blocks)
    assert blocks[8]["kind"] == "text"


def test_references_heading_in_the_head_font() -> None:
    heads = [
        styled(1, 0, "I. INTRODUCTION"),
        gap(),
        styled(1, 1, "II. CONCLUSION"),
        styled(2, 0, "REFERENCES"),
    ]
    blocks = paper(*heads)
    assert outline_levels(blocks, 10)[7] == 1


def test_unnumbered_block_before_the_first_numbered_heading() -> None:
    heads = [
        styled(1, 0, "ABSTRACT"),
        styled(1, 1, "I. INTRODUCTION"),
        gap(),
        styled(1, 2, "II. CONCLUSION"),
    ]
    levels = outline_levels(paper(*heads), 10)
    assert 4 not in levels
    assert levels[5] == 1


def test_unnumbered_block_in_another_font_stays_text() -> None:
    heads = [
        styled(1, 0, "I. INTRODUCTION"),
        gap(),
        styled(1, 1, "II. CONCLUSION"),
        styled(2, 0, "Plain remark", name=ITALIC, bold=False),
        styled(2, 1, "ACKNOWLEDGMENT", size=8.0),  # same name, other size
    ]
    assert set(outline_levels(paper(*heads), 10)) == {4, 6}


def test_furniture_mono_and_long_blocks_are_no_candidates() -> None:
    heads = [
        styled(1, 0, "I. INTRODUCTION"),
        gap(),
        styled(1, 1, "II. RUNNING HEAD", furniture="header"),
        styled(1, 2, "II. FIXED PITCH", mono=True),
        styled(1, 3, "II. FOUR\nLINES\nOF\nHEADING"),
        styled(1, 4, "II. METHOD"),
    ]
    levels = outline_levels(paper(*heads), 10)
    assert set(levels) == {4, 9}


def test_block_typed_heading_by_size_can_join_the_series() -> None:
    heads = [
        styled(1, 0, "I. INTRODUCTION", name=ITALIC, size=14, bold=False),
        gap(),
        styled(1, 1, "II. METHOD", name=ITALIC, size=14, bold=False),
        styled(1, 2, "A. Setup", name=ITALIC, size=14, bold=False),
    ]
    blocks = paper(*heads)
    assert detect_headings(blocks) == 3  # each heading once, though both rules hit
    assert [blocks[i]["level"] for i in (4, 6, 7)] == [1, 1, 2]  # size rank would give 1, 1, 1


def test_a_second_run_gives_the_same_result() -> None:
    heads = [
        styled(1, 0, "I. INTRODUCTION"),
        gap(),
        styled(1, 1, "II. METHOD"),
        styled(1, 2, "A. SETUP", name=ITALIC, bold=False),
    ]
    blocks = paper(*heads)
    first = detect_headings(blocks)
    state = kinds(blocks)
    assert detect_headings(blocks) == first
    assert kinds(blocks) == state


def test_outline_levels_changes_nothing() -> None:
    blocks = paper(styled(1, 0, "I. ONE"), gap(), styled(1, 1, "II. TWO"))
    before = kinds(blocks)
    outline_levels(blocks, 10)
    assert kinds(blocks) == before
