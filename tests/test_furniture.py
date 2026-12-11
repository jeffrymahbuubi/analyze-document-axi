from collections.abc import Sequence

from analyze_document_axi.contracts import Block, PageRecord
from analyze_document_axi.structure.furniture import (
    Y_TOLERANCE,
    carries_own_number,
    mark_furniture,
    signature,
)
from helpers import make_block

TOP = (72, 20, 360, 30)
BOTTOM = (200, 610, 232, 620)
BODY = (72, 100, 360, 112)


def make_pages(count: int, *, rotation: int = 0) -> list[PageRecord]:
    return [
        {
            "page": n,
            "label": None,
            "width": 432.0,
            "height": 648.0,
            "rotation": rotation,
            "blocks": 0,
        }
        for n in range(1, count + 1)
    ]


def furniture_of(blocks: list[Block]) -> list[str | None]:
    return [b["furniture"] for b in blocks]


def test_header_on_twelve_pages_is_marked() -> None:
    blocks: list[Block] = []
    for page in range(1, 13):
        blocks.append(make_block(page, 0, "Chapter 3. Storage", bbox=TOP))
        blocks.append(make_block(page, 1, f"Body text of page {page}.", bbox=BODY))
    marked = mark_furniture(make_pages(12), blocks)
    assert marked == 12
    assert furniture_of(blocks[0::2]) == ["header"] * 12
    assert furniture_of(blocks[1::2]) == [None] * 12


def test_changing_digits_do_not_break_the_signature() -> None:
    blocks = [make_block(p, 0, f"Chapter {p}. Storage", bbox=TOP) for p in range(1, 6)]
    mark_furniture(make_pages(5), blocks)
    assert furniture_of(blocks) == ["header"] * 5


def test_arabic_page_numbers_are_footers() -> None:
    blocks = [make_block(p, 1, str(p), bbox=BOTTOM) for p in range(1, 9)]
    assert mark_furniture(make_pages(8), blocks) == 8
    assert furniture_of(blocks) == ["footer"] * 8


def test_roman_and_arabic_page_numbers_share_a_signature() -> None:
    romans = ["i", "ii", "iii", "iv", "v"]
    blocks = [make_block(p, 1, r, bbox=BOTTOM) for p, r in enumerate(romans, start=1)]
    blocks += [make_block(p, 1, str(p - 5), bbox=BOTTOM) for p in range(6, 10)]
    mark_furniture(make_pages(9), blocks)
    assert furniture_of(blocks) == ["footer"] * 9


def test_two_page_document_has_no_furniture() -> None:
    blocks = [make_block(p, 0, "Running title", bbox=TOP) for p in (1, 2)]
    blocks += [make_block(p, 1, str(p), bbox=BOTTOM) for p in (1, 2)]
    assert mark_furniture(make_pages(2), blocks) == 0
    assert furniture_of(blocks) == [None] * 4


def test_rotated_pages_are_skipped() -> None:
    blocks = [make_block(p, 0, "Running title", bbox=TOP) for p in range(1, 6)]
    assert mark_furniture(make_pages(5, rotation=90), blocks) == 0
    assert furniture_of(blocks) == [None] * 5


def test_rotated_pages_do_not_count_towards_the_threshold() -> None:
    pages = make_pages(4)
    pages[2]["rotation"] = 90
    pages[3]["rotation"] = 270
    blocks = [make_block(p, 0, "Running title", bbox=TOP) for p in range(1, 5)]
    assert mark_furniture(pages, blocks) == 0


def test_body_paragraph_near_the_margin_that_does_not_repeat_stays_body() -> None:
    near_top = make_block(5, 0, "Footnote-like sentence that appears once.", bbox=(72, 40, 360, 52))
    near_bottom = make_block(
        6, 1, "Another one-off line near the bottom.", bbox=(72, 590, 360, 602)
    )
    blocks = [near_top, near_bottom]
    blocks += [make_block(p, 2, f"Body {p}", bbox=BODY) for p in range(1, 9)]
    assert mark_furniture(make_pages(8), blocks) == 0
    assert furniture_of(blocks) == [None] * len(blocks)


def test_repeating_text_in_the_middle_of_the_page_is_not_furniture() -> None:
    blocks = [make_block(p, 0, "Note", bbox=BODY) for p in range(1, 8)]
    assert mark_furniture(make_pages(7), blocks) == 0


def test_long_or_multi_line_blocks_are_not_candidates() -> None:
    long_text = "word " * 30  # 150 characters
    blocks = [make_block(p, 0, long_text.strip(), bbox=TOP) for p in range(1, 6)]
    blocks += [make_block(p, 1, "a\nb\nc", bbox=BOTTOM) for p in range(1, 6)]
    assert mark_furniture(make_pages(5), blocks) == 0


def test_same_text_in_header_and_footer_bands_is_counted_per_band() -> None:
    blocks = [make_block(p, 0, "Title", bbox=TOP) for p in (1, 2)]
    blocks += [make_block(p, 1, "Title", bbox=BOTTOM) for p in (3, 4)]
    assert mark_furniture(make_pages(4), blocks) == 0


def test_two_blocks_on_one_page_count_as_one_page() -> None:
    blocks = [
        make_block(1, 0, "Title", bbox=TOP),
        make_block(1, 1, "Title", bbox=(72, 31, 360, 41)),
    ]
    blocks.append(make_block(2, 0, "Title", bbox=TOP))
    assert mark_furniture(make_pages(2), blocks) == 0


def test_signature_normalises_digits_roman_numerals_and_whitespace() -> None:
    assert signature("Page  12\nof 300") == "page # of #"
    assert signature("- iv -") == "- # -"
    assert signature("Chapter XII  Storage") == "chapter # storage"
    assert signature("Civil") == "civil"


# --- size guard: chapter titles near the top of a page are larger than body text ---------------

CHAPTER_TOP = (72, 62.8, 360, 84.8)
LONG_BODY = (72, 200, 360, 300)
BODY_TEXT = "This is an ordinary paragraph of body text. " * 4


def book_pages(pages: int, chapter_pages: tuple[int, ...] = ()) -> list[Block]:
    """Body text at 10 pt on every page, a running header at 8 pt, chapter titles at 16 pt."""
    blocks: list[Block] = []
    for page in range(1, pages + 1):
        blocks.append(make_block(page, 0, "Running header", bbox=TOP, size=8))
        if page in chapter_pages:
            n = chapter_pages.index(page) + 1
            blocks.append(
                make_block(page, 1, f"{n} Chapter title number {n}", bbox=CHAPTER_TOP, size=16)
            )
        blocks.append(make_block(page, 2, BODY_TEXT, bbox=LONG_BODY, size=10))
    return blocks


def test_large_numbered_chapter_headings_at_the_top_are_not_furniture() -> None:
    blocks = book_pages(16, (3, 8, 13))
    mark_furniture(make_pages(16), blocks)
    chapters = [b for b in blocks if b["font"]["size"] == 16]
    assert len(chapters) == 3
    assert furniture_of(chapters) == [None] * 3


def test_small_running_header_on_twelve_pages_is_still_furniture() -> None:
    blocks = book_pages(12)
    mark_furniture(make_pages(12), blocks)
    headers = [b for b in blocks if b["font"]["size"] == 8]
    assert furniture_of(headers) == ["header"] * 12


def test_small_chapter_n_running_header_with_changing_n_is_still_furniture() -> None:
    blocks: list[Block] = []
    for page in range(1, 10):
        blocks.append(make_block(page, 0, f"Chapter {page // 3 + 1} Parsing", bbox=TOP, size=8))
        blocks.append(make_block(page, 1, BODY_TEXT, bbox=LONG_BODY, size=10))
    mark_furniture(make_pages(9), blocks)
    assert furniture_of(blocks[0::2]) == ["header"] * 9


def test_size_guard_is_a_threshold_at_the_heading_ratio() -> None:
    # 11 pt is below 1.15 x 10 pt, so a repeating 11 pt block can still be furniture; 12 pt is not.
    for size, expected in ((11, "header"), (12, None)):
        blocks: list[Block] = []
        for page in range(1, 6):
            blocks.append(make_block(page, 0, "Repeating", bbox=TOP, size=size))
            blocks.append(make_block(page, 1, BODY_TEXT, bbox=LONG_BODY, size=10))
        mark_furniture(make_pages(5), blocks)
        assert furniture_of(blocks[0::2]) == [expected] * 5


# --- running heads that carry their own page number or label ------------------------------------

HEAD = (72, 60, 360, 72)
# Distinct words so the signature rule cannot mark a block that the own-number rule must decide.
WORDS = ["Alpha", "Beta", "Gamma", "Delta", "Epsilon", "Zeta"]


def labelled_pages(labels: Sequence[str | None]) -> list[PageRecord]:
    pages = make_pages(len(labels))
    for page, label in zip(pages, labels, strict=True):
        page["label"] = label
    return pages


def body_block(page: int, order: int = 5) -> Block:
    return make_block(page, order, BODY_TEXT, bbox=LONG_BODY, size=10)


def page_record(number: int, label: str | None) -> PageRecord:
    page = make_pages(number)[number - 1]
    page["label"] = label
    return page


def test_y_tolerance_is_three_points() -> None:
    assert Y_TOLERANCE == 3.0


def test_carries_own_number_table() -> None:
    page3 = page_record(3, "3")
    assert carries_own_number("1.3. The first program 3", page3)
    assert carries_own_number("3 Storage", page3)
    assert carries_own_number("1.3. The first program\n3", page3)
    assert carries_own_number("- 3 -", page3)
    assert carries_own_number("Preface v", page_record(9, "v"))
    assert carries_own_number("Preface V", page_record(9, "v"))
    assert carries_own_number("5 Storage", page_record(5, None))
    assert not carries_own_number("The total is 5.", page_record(5, "5"))
    assert not carries_own_number("1.3. Title", page_record(1, "1"))
    assert not carries_own_number("3.1 Storage 17", page_record(12, "12"))
    assert not carries_own_number("- - -", page_record(3, "3"))
    assert not carries_own_number("", page_record(3, "3"))
    assert not carries_own_number("Title 3", page_record(4, None))


def test_two_line_head_with_page_label_is_marked() -> None:
    labels = [str(n) for n in range(1, 41)]
    blocks: list[Block] = []
    for page, label in enumerate(labels, start=1):
        blocks.append(
            make_block(page, 0, f"1.{page}. {WORDS[page % 6]}{'x' * page}\n{label}", bbox=HEAD)
        )
        blocks.append(body_block(page, 1))
    marked = mark_furniture(labelled_pages(list(labels)), blocks)
    assert marked == 40
    assert furniture_of(blocks[0::2]) == ["header"] * 40
    assert furniture_of(blocks[1::2]) == [None] * 40


def test_single_line_head_with_title_and_label_is_marked() -> None:
    blocks: list[Block] = []
    for page in range(1, 6):
        blocks.append(make_block(page, 0, f"{WORDS[page - 1]} {page}", bbox=HEAD))
        blocks.append(body_block(page, 1))
    assert mark_furniture(labelled_pages([str(n) for n in range(1, 6)]), blocks) == 5
    assert furniture_of(blocks[0::2]) == ["header"] * 5


def test_label_before_the_title_is_marked() -> None:
    blocks = [make_block(p, 0, f"{p} {WORDS[p - 1]}", bbox=HEAD) for p in range(1, 5)]
    blocks += [body_block(p, 1) for p in range(1, 5)]
    mark_furniture(labelled_pages(["1", "2", "3", "4"]), blocks)
    assert furniture_of(blocks[:4]) == ["header"] * 4


def test_roman_label_front_matter_is_marked() -> None:
    texts = ["Preface v", "Preface vii", "Contents ix"]
    labels = ["v", "vii", "ix"]
    blocks = [make_block(p, 0, t, bbox=HEAD) for p, t in enumerate(texts, start=1)]
    blocks += [body_block(p, 1) for p in range(1, 4)]
    assert mark_furniture(labelled_pages(labels), blocks) == 3
    assert furniture_of(blocks[:3]) == ["header"] * 3


def test_physical_page_number_without_labels_is_marked() -> None:
    texts = ["5 Storage", "6 Indexes", "7 Queries"]
    pages = make_pages(7)
    blocks = [make_block(p, 0, t, bbox=HEAD) for p, t in zip((5, 6, 7), texts, strict=True)]
    blocks += [body_block(p, 1) for p in (5, 6, 7)]
    assert mark_furniture(pages, blocks) == 3
    assert furniture_of(blocks[:3]) == ["header"] * 3


def test_own_number_foot_is_a_footer() -> None:
    foot = (72, 600, 360, 612)
    blocks = [make_block(p, 0, f"{WORDS[p - 1]} {p}", bbox=foot) for p in range(1, 5)]
    blocks += [body_block(p, 1) for p in range(1, 5)]
    mark_furniture(make_pages(4), blocks)
    assert furniture_of(blocks[:4]) == ["footer"] * 4


def test_block_caught_by_both_rules_is_counted_once() -> None:
    # "Chapter 3. Storage 3" repeats by signature and carries its own number on every page.
    blocks = [make_block(p, 0, f"Chapter {p}. Storage {p}", bbox=HEAD) for p in range(1, 6)]
    blocks += [body_block(p, 1) for p in range(1, 6)]
    assert mark_furniture(make_pages(5), blocks) == 5
    assert furniture_of(blocks[:5]) == ["header"] * 5


def test_two_pages_only_are_not_enough() -> None:
    blocks = [make_block(p, 0, f"{WORDS[p - 1]} {p}", bbox=HEAD) for p in (1, 2)]
    blocks += [body_block(p, 1) for p in (1, 2)]
    assert mark_furniture(make_pages(2), blocks) == 0
    assert furniture_of(blocks[:2]) == [None] * 2


def test_heights_more_than_three_points_apart_are_not_marked() -> None:
    # Tops 60, 64, 68: no block has two peers within 3 pt, so none reaches three pages.
    blocks = [
        make_block(p, 0, f"{WORDS[p - 1]} {p}", bbox=(72, 60 + 4 * (p - 1), 360, 72 + 4 * (p - 1)))
        for p in (1, 2, 3)
    ]
    blocks += [body_block(p, 1) for p in (1, 2, 3)]
    assert mark_furniture(make_pages(3), blocks) == 0


def test_heights_within_tolerance_are_marked() -> None:
    blocks = [
        make_block(p, 0, f"{WORDS[p - 1]} {p}", bbox=(72, 60 + (p - 1), 360, 72 + (p - 1)))
        for p in (1, 2, 3)
    ]
    blocks += [body_block(p, 1) for p in (1, 2, 3)]
    assert mark_furniture(make_pages(3), blocks) == 3


def test_another_pages_number_is_not_a_candidate() -> None:
    # Page labelled 12 holds a head ending in 17; the other pages hold their own numbers.
    labels = ["1", "2", "12"]
    texts = ["Title 1", "Title 2", "Storage 17"]
    blocks = [make_block(p, 0, t, bbox=HEAD) for p, t in enumerate(texts, start=1)]
    blocks += [body_block(p, 1) for p in range(1, 4)]
    assert mark_furniture(labelled_pages(labels), blocks) == 0
    assert furniture_of(blocks[:3]) == [None] * 3


def test_large_heading_starting_with_the_page_number_is_not_marked() -> None:
    blocks: list[Block] = []
    for page in range(1, 6):
        blocks.append(make_block(page, 0, f"{page} Methods", bbox=HEAD, size=14, kind="heading"))
        blocks.append(body_block(page, 1))
    assert mark_furniture(make_pages(5), blocks) == 0
    assert furniture_of(blocks[0::2]) == [None] * 5
    assert [b["kind"] for b in blocks[0::2]] == ["heading"] * 5


def test_own_number_heads_on_rotated_pages_are_skipped() -> None:
    blocks = [make_block(p, 0, f"{WORDS[p - 1]} {p}", bbox=HEAD) for p in range(1, 5)]
    assert mark_furniture(make_pages(4, rotation=90), blocks) == 0


def test_body_line_ending_in_the_page_number_at_other_heights_stays_body() -> None:
    blocks = [
        make_block(p, 0, f"{WORDS[p - 1]} on page {p}", bbox=(72, 20 + 12 * p, 360, 30 + 12 * p))
        for p in range(1, 5)
    ]
    blocks += [body_block(p, 1) for p in range(1, 5)]
    assert mark_furniture(make_pages(4), blocks) == 0
