"""Numbered headings below bookmarks (D2-D4) and `section_number`."""

from analyze_document_axi.contracts import Block, OutlineEntry, PageRecord
from analyze_document_axi.structure import build_structure
from analyze_document_axi.structure.sections import build_sections, section_number
from helpers import make_block

PARAGRAPH = "This is an ordinary paragraph of body text. " * 4


def pages(count: int) -> list[PageRecord]:
    return [
        {"page": n, "label": None, "width": 432.0, "height": 648.0, "rotation": 0, "blocks": 0}
        for n in range(1, count + 1)
    ]


def outline(*rows: tuple[int, str, int]) -> list[OutlineEntry]:
    return [{"level": level, "title": title, "page": page} for level, title, page in rows]


def head(page: int, order: int, text: str, size: float = 14) -> Block:
    return make_block(
        page,
        order,
        text,
        kind="heading",
        bold=True,
        size=size,
        bbox=(72, 100 + 30 * order, 360, 112 + 30 * order),
    )


def body(page: int, order: int) -> Block:
    return make_block(page, order, PARAGRAPH, bbox=(72, 100 + 30 * order, 360, 112 + 30 * order))


def chapter_book() -> list[Block]:
    """Chapter 1 with 1.1, 1.2 and 1.2.1; chapter 2 with a heading of its own number."""
    return [
        head(1, 0, "1 Basics", 18),
        body(1, 1),
        head(1, 2, "1.1 Setup"),
        body(1, 3),
        head(2, 0, "1.2 Usage"),
        body(2, 1),
        head(2, 2, "1.2.1 Flags", 12),
        body(2, 3),
        head(3, 0, "2 Tools", 18),
        body(3, 1),
    ]


def test_section_number_table() -> None:
    assert section_number("1.7 Foo") == (1, 7)
    assert section_number("1_Basics") == (1,)
    assert section_number("Chapter 3: Parsing") == (3,)
    assert section_number("CHAPTER 12 Storage") == (12,)
    assert section_number("Basics") is None
    assert section_number("3D graphics") is None
    assert section_number("7.2.2 X") == (7, 2, 2)
    assert section_number("1.3. Title") == (1, 3)
    assert section_number("1\nIntroduction") == (1,)  # label on its own first line
    assert section_number("7.4") is None
    assert section_number("") is None


def test_chapter_only_bookmarks_get_numbered_subsections() -> None:
    blocks = chapter_book()
    sections, source, dropped = build_sections(
        pages(3), blocks, outline((1, "1_Basics", 1), (1, "2_Tools", 3))
    )
    assert (source, dropped) == ("bookmarks+headings", 0)
    assert [(s["id"], s["level"], s["title"], s["parent"]) for s in sections] == [
        ("s1", 1, "1_Basics", None),
        ("s2", 2, "1.1 Setup", "s1"),
        ("s3", 2, "1.2 Usage", "s1"),
        ("s4", 3, "1.2.1 Flags", "s3"),
        ("s5", 1, "2_Tools", None),
    ]
    assert [(s["source"], s["anchor"]) for s in sections] == [
        ("bookmark", "matched"),
        ("heuristic", "heading"),
        ("heuristic", "heading"),
        ("heuristic", "heading"),
        ("bookmark", "matched"),
    ]
    assert [s["page"] for s in sections] == [1, 1, 2, 2, 3]


def test_added_sections_have_ranges_and_block_membership() -> None:
    blocks = chapter_book()
    sections, _, _ = build_sections(
        pages(3), blocks, outline((1, "1_Basics", 1), (1, "2_Tools", 3))
    )
    assert [(s["start"], s["end"]) for s in sections] == [(0, 8), (2, 4), (4, 8), (6, 8), (8, 10)]
    assert [b["section"] for b in blocks] == [
        "s1",
        "s1",
        "s2",
        "s2",
        "s3",
        "s3",
        "s4",
        "s4",
        "s5",
        "s5",
    ]
    assert [blocks[i]["level"] for i in (0, 2, 4, 6, 8)] == [1, 2, 2, 3, 1]


def test_number_comes_from_the_anchored_heading() -> None:
    blocks = [head(1, 0, "1 Basics", 18), body(1, 1), head(1, 2, "1.1 Setup"), body(1, 3)]
    sections, source, _ = build_sections(pages(1), blocks, outline((1, "Basics", 1)))
    assert source == "bookmarks+headings"
    assert [s["title"] for s in sections] == ["Basics", "1.1 Setup"]
    assert sections[1]["parent"] == "s1"


def test_label_on_its_own_line_still_counts() -> None:
    blocks = [head(1, 0, "1\nBasics", 18), head(1, 1, "1.1\nSetup"), body(1, 2)]
    sections, _, _ = build_sections(pages(1), blocks, outline((1, "Basics", 1)))
    assert [s["title"] for s in sections] == ["Basics", "1.1 Setup"]


def test_level_adds_the_extra_number_parts_to_the_bookmark_level() -> None:
    blocks = [head(1, 0, "1 Basics", 18), head(1, 1, "1.1.1 Deep"), body(1, 2)]
    sections, _, _ = build_sections(pages(1), blocks, outline((2, "1_Basics", 1)))
    assert [s["level"] for s in sections] == [2, 4]
    assert blocks[1]["level"] == 4


def test_bookmarks_that_already_cover_the_level_add_nothing() -> None:
    blocks = [head(1, 0, "1 Basics", 18), head(1, 1, "1.1 Setup"), body(1, 2)]
    sections, source, _ = build_sections(
        pages(1), blocks, outline((1, "1 Basics", 1), (2, "1.1 Setup", 1))
    )
    assert source == "bookmarks"
    assert [s["anchor"] for s in sections] == ["matched", "matched"]
    assert [s["source"] for s in sections] == ["bookmark", "bookmark"]


def test_number_that_does_not_extend_the_bookmark_is_not_added() -> None:
    blocks = [
        head(1, 0, "3 Storage", 18),
        head(1, 1, "1. Open the file"),
        head(1, 2, "4.2 Other"),
        head(1, 3, "31.1 Lookalike"),  # a prefix of digits is not a prefix of parts
        body(1, 4),
    ]
    sections, source, _ = build_sections(pages(1), blocks, outline((1, "3_Storage", 1)))
    assert source == "bookmarks"
    assert len(sections) == 1


def test_bookmark_without_a_number_adds_nothing() -> None:
    blocks = [
        make_block(1, 0, PARAGRAPH),
        head(1, 1, "1.1 Setup"),
        head(1, 2, "1.2 Usage"),
        body(1, 3),
    ]
    sections, source, _ = build_sections(pages(1), blocks, outline((1, "Contents", 1)))
    assert sections[0]["anchor"] == "page"
    assert source == "bookmarks"
    assert len(sections) == 1


def test_same_number_twice_keeps_the_largest_font() -> None:
    blocks = [
        head(1, 0, "1 Basics", 18),
        head(1, 1, "1.1 Setup", 12),
        body(1, 2),
        head(2, 0, "1.1 Setup", 16),
        body(2, 1),
    ]
    sections, source, _ = build_sections(pages(2), blocks, outline((1, "1_Basics", 1)))
    assert source == "bookmarks+headings"
    assert [(s["title"], s["start"]) for s in sections] == [("1_Basics", 0), ("1.1 Setup", 3)]


def test_same_number_twice_with_equal_size_keeps_the_first() -> None:
    blocks = [
        head(1, 0, "1 Basics", 18),
        head(1, 1, "1.1 Setup"),
        body(1, 2),
        head(2, 0, "1.1 Setup"),
    ]
    sections, _, _ = build_sections(pages(2), blocks, outline((1, "1_Basics", 1)))
    assert [s["start"] for s in sections] == [0, 1]


def test_same_number_in_two_chapters_is_kept_in_both() -> None:
    blocks = [
        head(1, 0, "1 Basics", 18),
        head(1, 1, "1.1 Setup"),
        head(2, 0, "2 Tools", 18),
        head(2, 1, "2.1 Setup"),
    ]
    sections, _, _ = build_sections(
        pages(2), blocks, outline((1, "1_Basics", 1), (1, "2_Tools", 2))
    )
    assert [s["title"] for s in sections] == ["1_Basics", "1.1 Setup", "2_Tools", "2.1 Setup"]
    assert [s["parent"] for s in sections] == [None, "s1", None, "s3"]


def test_ids_follow_document_order_across_mixed_sources() -> None:
    blocks = [
        head(1, 0, "1 One", 18),
        head(1, 1, "1.1 First"),
        head(1, 2, "1.2 Second"),
        head(2, 0, "2 Two", 18),
    ]
    sections, _, _ = build_sections(pages(2), blocks, outline((1, "1_One", 1), (1, "2_Two", 2)))
    assert [(s["id"], s["title"]) for s in sections] == [
        ("s1", "1_One"),
        ("s2", "1.1 First"),
        ("s3", "1.2 Second"),
        ("s4", "2_Two"),
    ]


def test_equal_start_puts_the_bookmark_first() -> None:
    # The bookmark is anchored to the page, so the heading at its start is a separate section.
    blocks = [head(1, 0, "1.1 Setup"), body(1, 1)]
    sections, source, _ = build_sections(pages(1), blocks, outline((1, "1_Unfindable", 1)))
    assert source == "bookmarks+headings"
    assert [s["anchor"] for s in sections] == ["page", "heading"]
    assert [s["start"] for s in sections] == [0, 0]
    assert sections[1]["parent"] == "s1"
    assert blocks[0]["section"] == "s2"


def test_headings_outside_any_bookmark_or_of_other_kinds_are_not_added() -> None:
    blocks = [
        head(1, 0, "1.1 Before the first bookmark"),
        head(2, 0, "1 Basics", 18),
        make_block(2, 1, "1.1 Plain numbered text", bbox=(72, 130, 360, 142)),  # kind text
        make_block(2, 2, "1.2 Header", kind="heading", furniture="header"),
        head(2, 3, "no number here"),
        body(2, 4),
    ]
    sections, source, _ = build_sections(pages(2), blocks, outline((1, "1_Basics", 2)))
    assert source == "bookmarks"
    assert len(sections) == 1


def test_a_heading_inside_a_deeper_bookmark_uses_that_bookmark_number() -> None:
    blocks = [
        head(1, 0, "1 Basics", 18),
        head(1, 1, "1.1 Setup"),
        head(1, 2, "1.1.1 Prerequisites", 12),
        head(1, 3, "1.2 Usage"),  # not below the bookmark 1.1: no number 1.1.x
        body(1, 4),
    ]
    sections, _, _ = build_sections(
        pages(1), blocks, outline((1, "1_Basics", 1), (2, "1.1 Setup", 1))
    )
    assert [(s["title"], s["level"], s["anchor"]) for s in sections] == [
        ("1_Basics", 1, "matched"),
        ("1.1 Setup", 2, "matched"),
        ("1.1.1 Prerequisites", 3, "heading"),
    ]


def test_build_structure_adds_subsections_to_a_chapter_only_outline() -> None:
    blocks = [
        make_block(1, 0, "1 Basics", bbox=(72, 60, 360, 82), size=18, bold=True),
        make_block(1, 1, PARAGRAPH * 3, bbox=(72, 100, 360, 300)),
        make_block(1, 2, "1.1 Setup", bbox=(72, 320, 360, 336), size=14, bold=True),
        make_block(1, 3, PARAGRAPH * 3, bbox=(72, 350, 360, 500)),
    ]
    sections, source, _ = build_structure(pages(1), blocks, outline((1, "1_Basics", 1)))
    assert source == "bookmarks+headings"
    assert [(s["title"], s["anchor"]) for s in sections] == [
        ("1_Basics", "matched"),
        ("1.1 Setup", "heading"),
    ]


def test_build_sections_is_deterministic() -> None:
    marks = outline((1, "1_Basics", 1), (1, "2_Tools", 3))
    first = build_sections(pages(3), chapter_book(), marks)
    second = build_sections(pages(3), chapter_book(), marks)
    assert first == second
