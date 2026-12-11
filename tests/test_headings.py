import pytest

from analyze_document_axi.contracts import Block, OutlineEntry, PageRecord
from analyze_document_axi.structure import build_structure
from analyze_document_axi.structure.headings import (
    LABEL_LINE,
    MIN_SINGLE_TOKENS,
    body_size,
    detect_headings,
    heading_depth,
    is_heading_text,
    join_heading_labels,
    join_label_line,
)
from helpers import make_block

PARAGRAPH = "This is an ordinary paragraph of body text. " * 4


def body_blocks(count: int = 6) -> list[Block]:
    return [make_block(1 + i // 3, i, PARAGRAPH, size=10) for i in range(count)]


def test_body_size_is_the_size_with_most_characters() -> None:
    blocks = [*body_blocks(), make_block(1, 9, "Large title", size=20)]
    assert body_size(blocks) == 10


def test_body_size_ignores_code_and_furniture() -> None:
    blocks = [
        make_block(1, 0, "x" * 500, kind="code", size=8, mono=True),
        make_block(1, 1, "y" * 500, size=7, furniture="footer"),
        make_block(1, 2, "z" * 50, size=11),
    ]
    assert body_size(blocks) == 11


def test_body_size_without_text_is_none() -> None:
    assert body_size([make_block(1, 0, "x", kind="code", mono=True)]) is None


def test_larger_size_heading() -> None:
    blocks = [*body_blocks(), make_block(2, 7, "Storage engines", size=14)]
    assert detect_headings(blocks) == 1
    assert blocks[-1]["kind"] == "heading"
    assert blocks[-1]["level"] == 1
    assert all(b["kind"] == "text" for b in blocks[:-1])


def test_size_at_the_ratio_boundary() -> None:
    blocks = [*body_blocks(), make_block(2, 7, "Just large enough", size=11.5)]
    blocks.append(make_block(2, 8, "Slightly too small", size=11))
    detect_headings(blocks)
    assert blocks[-2]["kind"] == "heading"
    assert blocks[-1]["kind"] == "text"


def test_bold_numbered_heading_at_body_size() -> None:
    blocks = [*body_blocks(), make_block(2, 7, "1.2 Scope of this book", size=10, bold=True)]
    detect_headings(blocks)
    assert blocks[-1]["kind"] == "heading"
    assert blocks[-1]["level"] == 2


def test_bold_without_number_at_body_size_is_not_a_heading() -> None:
    blocks = [*body_blocks(), make_block(2, 7, "Warning", size=10, bold=True)]
    assert detect_headings(blocks) == 0


def test_numbered_but_not_bold_at_body_size_is_not_a_heading() -> None:
    blocks = [*body_blocks(), make_block(2, 7, "1 Introduction", size=10)]
    assert detect_headings(blocks) == 0


def test_bold_numbered_below_body_size_is_not_a_heading() -> None:
    blocks = [*body_blocks(), make_block(2, 7, "1 Introduction", size=8, bold=True)]
    assert detect_headings(blocks) == 0


def test_level_from_number_pattern() -> None:
    assert heading_depth("1 Introduction") == 1
    assert heading_depth("1. Introduction") == 1
    assert heading_depth("1.2 Scope") == 2
    assert heading_depth("1.2.3 Detail") == 3
    assert heading_depth("Chapter 3") == 1
    assert heading_depth("Chapter 3. Storage") == 1
    assert heading_depth("CHAPTER IV") == 1
    assert heading_depth("Appendix A Tables") == 1
    assert heading_depth("Part II") == 1
    assert heading_depth("12") is None
    assert heading_depth("2024 was a good year") == 1  # needs bold + size to count at all
    assert heading_depth("Part of the story") is None
    assert heading_depth("Introduction") is None


def test_level_from_number_pattern_wins_over_size() -> None:
    blocks = [
        *body_blocks(),
        make_block(2, 7, "2 Models", size=18, bold=True),
        make_block(2, 8, "2.1 Linear models", size=12, bold=True),
        make_block(2, 9, "2.1.1 Ridge", size=12, bold=True),
        make_block(2, 10, "Chapter 7 Trees", size=18),
    ]
    detect_headings(blocks)
    assert [b["level"] for b in blocks[-4:]] == [1, 2, 3, 1]


def test_level_from_size_rank() -> None:
    blocks = [
        *body_blocks(),
        make_block(2, 7, "Part title", size=24),
        make_block(2, 8, "Chapter title", size=18),
        make_block(2, 9, "Section title", size=14),
        make_block(2, 10, "Another chapter title", size=18.2),  # rounds to the same 0.5 step
    ]
    detect_headings(blocks)
    levels = {b["text"]: b["level"] for b in blocks if b["kind"] == "heading"}
    assert levels == {
        "Part title": 1,
        "Chapter title": 2,
        "Another chapter title": 2,
        "Section title": 3,
    }


def test_level_is_capped_at_six() -> None:
    sizes = [30, 28, 26, 24, 22, 20, 18, 16]
    blocks = [
        *body_blocks(),
        *[make_block(2, 7 + i, f"Title {i}", size=s) for i, s in enumerate(sizes)],
    ]
    detect_headings(blocks)
    levels = [b["level"] for b in blocks if b["kind"] == "heading"]
    assert levels == [1, 2, 3, 4, 5, 6, 6, 6]
    deep = [*body_blocks(), make_block(2, 7, "1.2.3.4.5.6.7 Deep", size=10, bold=True)]
    detect_headings(deep)
    assert deep[-1]["level"] == 6


def test_code_is_never_a_heading() -> None:
    blocks = [
        *body_blocks(),
        make_block(2, 7, "BIG_CONSTANT = 1", kind="code", size=16, mono=True),
        make_block(2, 8, "1 Not code but mono", size=16, mono=True, bold=True),
    ]
    assert detect_headings(blocks) == 0


def test_furniture_is_never_a_heading() -> None:
    blocks = [*body_blocks(), make_block(2, 7, "RUNNING TITLE", size=16, furniture="header")]
    assert detect_headings(blocks) == 0


def test_long_paragraphs_are_never_headings() -> None:
    long_text = "word " * 50  # 250 characters
    many_lines = "a\nb\nc\nd"
    blocks = [
        *body_blocks(),
        make_block(2, 7, long_text.strip(), size=14),
        make_block(2, 8, many_lines, size=14),
    ]
    assert detect_headings(blocks) == 0


def test_second_run_gives_the_same_result() -> None:
    blocks = [*body_blocks(), make_block(2, 7, "Title", size=14)]
    detect_headings(blocks)
    first = [(b["kind"], b["level"]) for b in blocks]
    detect_headings(blocks)
    assert [(b["kind"], b["level"]) for b in blocks] == first


def test_no_text_blocks_gives_no_headings() -> None:
    assert detect_headings([]) == 0


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("A B C . D E .\nA _ B . C .", False),  # labels inside a figure
        ("7.4", False),  # a number without a title
        ("x + y = z", False),  # no word of two letters
        ("5.2 A / B testing", True),  # single letters, but not the majority
        ("Appendix A", True),
        ("A Tour of C", True),  # 2 of 4 tokens are single characters
        ("Introduction", True),
        ("1 Introduction", True),
        ("a b c d ef", False),  # 4 single tokens, more than half of 5
        ("a b c ef gh ij", True),  # 3 single tokens only
        ("a b c d ef gh ij kl", True),  # 4 single tokens, exactly half of 8
        ("a b c d e fg", False),
        ("\ufffd\ufffd 12", False),  # no letters
        ("\u00e9t\u00e9", True),  # accented letters count
        ("", False),
    ],
)
def test_is_heading_text(text: str, expected: bool) -> None:
    assert is_heading_text(text) is expected


def test_min_single_tokens_is_four() -> None:
    assert MIN_SINGLE_TOKENS == 4


def test_large_figure_label_block_stays_text() -> None:
    figure = make_block(2, 7, "A B C . D E .\nA _ B . C .", size=14)
    number = make_block(2, 8, "7.4", size=14)
    title = make_block(2, 9, "5.2 A / B testing", size=14)
    blocks = [*body_blocks(), figure, number, title]
    assert detect_headings(blocks) == 1
    assert (figure["kind"], number["kind"], title["kind"]) == ("text", "text", "heading")


def test_bold_numbered_figure_labels_stay_text() -> None:
    blocks = [*body_blocks(), make_block(2, 7, "1 2 3 4 5", size=10, bold=True)]
    assert detect_headings(blocks) == 0


def test_label_line_pattern() -> None:
    for line in ["1", "1.3", "1.3.", "A", "A.2", "12.4.1"]:
        assert LABEL_LINE.fullmatch(line), line
    for line in ["", "1.3 Title", "Intro", "a", "AB", "1..3", "A.B"]:
        assert not LABEL_LINE.fullmatch(line), line


@pytest.mark.parametrize(
    ("text", "expected"),
    [
        ("1\nIntroduction", "1 Introduction"),
        ("1.3.\nThe first program", "1.3. The first program"),
        ("A.2\nDetails", "A.2 Details"),
        ("  3  \nStorage", "3 Storage"),
        ("1\nA long title\nthat wraps", "1 A long title\nthat wraps"),
        ("Introduction to\nDatabases", "Introduction to\nDatabases"),
        ("1 Introduction", "1 Introduction"),
        ("1.3. The first program\nwraps here", "1.3. The first program\nwraps here"),
        ("Introduction", "Introduction"),
        ("7.4", "7.4"),
    ],
)
def test_join_label_line(text: str, expected: str) -> None:
    assert join_label_line(text) == expected
    assert join_label_line(expected) == expected  # a second run changes nothing


def test_join_heading_labels_touches_heading_blocks_only() -> None:
    heading = make_block(1, 0, "1.3.\nThe first program\nwraps", kind="heading")
    text = make_block(1, 1, "2\nNot a heading", kind="text")
    code = make_block(1, 2, "3\nprint(1)", kind="code", mono=True)
    plain = make_block(1, 3, "Warning\nNote", kind="heading")
    bbox, block_id = list(heading["bbox"]), heading["id"]
    assert join_heading_labels([heading, text, code, plain]) == 1
    assert heading["text"] == "1.3. The first program\nwraps"
    assert heading["lines"] == 2
    assert (heading["bbox"], heading["id"]) == (bbox, block_id)
    assert text["text"] == "2\nNot a heading" and text["lines"] == 2
    assert code["text"] == "3\nprint(1)"
    assert plain["text"] == "Warning\nNote"
    assert join_heading_labels([heading, text, code, plain]) == 0


def make_pages(count: int) -> list[PageRecord]:
    return [
        {"page": n, "label": None, "width": 432.0, "height": 648.0, "rotation": 0, "blocks": 0}
        for n in range(1, count + 1)
    ]


def paragraph_blocks(page: int, count: int = 3) -> list[Block]:
    return [
        make_block(page, i, PARAGRAPH, bbox=(72, 100 + 60 * i, 360, 150 + 60 * i))
        for i in range(count)
    ]


def test_build_structure_joins_a_bookmark_matched_block() -> None:
    target = make_block(2, 3, "1\nIntroduction", bbox=(72, 400, 200, 424))
    blocks = [*paragraph_blocks(1), *paragraph_blocks(2), target]
    blocks.sort(key=lambda b: (b["page"], b["bbox"][1]))
    outline: list[OutlineEntry] = [{"level": 1, "title": "Introduction", "page": 2}]
    bbox, block_id = list(target["bbox"]), target["id"]
    sections, source, _ = build_structure(make_pages(2), blocks, outline)
    assert source == "bookmarks"
    assert target["kind"] == "heading"
    assert target["text"] == "1 Introduction"
    assert target["lines"] == 1
    assert (target["bbox"], target["id"]) == (bbox, block_id)
    assert [s["title"] for s in sections] == ["Introduction"]


def test_build_structure_heuristic_heading_gives_joined_title() -> None:
    heading = make_block(2, 3, "1\nIntroduction", bbox=(72, 400, 200, 440), size=16)
    blocks = [*paragraph_blocks(1), *paragraph_blocks(2), heading]
    sections, source, _ = build_structure(make_pages(2), blocks, [])
    assert source == "heuristic"
    assert [s["title"] for s in sections] == ["1 Introduction"]
    assert heading["text"] == "1 Introduction"
    assert heading["lines"] == 1
