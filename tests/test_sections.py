import ast
from pathlib import Path

import analyze_document_axi.structure as structure_pkg
from analyze_document_axi.contracts import Block, OutlineEntry, PageRecord
from analyze_document_axi.structure import build_structure
from analyze_document_axi.structure.sections import build_sections, normalise_title
from helpers import make_block

PARAGRAPH = "This is an ordinary paragraph of body text. " * 4


def make_pages(count: int, labels: list[str | None] | None = None) -> list[PageRecord]:
    return [
        {
            "page": n,
            "label": labels[n - 1] if labels else None,
            "width": 432.0,
            "height": 648.0,
            "rotation": 0,
            "blocks": 0,
        }
        for n in range(1, count + 1)
    ]


def make_page_blocks(page: int, texts: list[str]) -> list[Block]:
    return [
        make_block(page, i, text, bbox=(72, 100 + 30 * i, 360, 112 + 30 * i))
        for i, text in enumerate(texts)
    ]


def numbered(blocks_per_page: list[list[Block]]) -> list[Block]:
    return [b for page in blocks_per_page for b in page]


def outline(*rows: tuple[int, str, int]) -> list[OutlineEntry]:
    return [{"level": level, "title": title, "page": page} for level, title, page in rows]


def test_normalise_title() -> None:
    assert normalise_title("1.1  Scope.") == "scope"
    assert normalise_title("Chapter 3: Storage") == "storage"
    assert normalise_title("CHAPTER IV - The End") == "the end"
    assert normalise_title("Appendix A. Tables") == "tables"
    assert normalise_title("3D graphics") == "3d graphics"
    assert normalise_title("Part of the story") == "part of the story"
    assert normalise_title("1.1") == ""
    assert normalise_title("1_Large_Language_Models") == "large language models"
    assert normalise_title("Large__Language  Models") == "large language models"


def test_file_name_bookmark_is_matched_to_the_heading() -> None:
    blocks = make_page_blocks(1, [PARAGRAPH, "1 Large Language Models", PARAGRAPH])
    sections, source, _ = build_sections(
        make_pages(1), blocks, outline((1, "1_Large_Language_Models", 1))
    )
    assert source == "bookmarks"
    assert sections[0]["anchor"] == "matched"
    assert sections[0]["start"] == 1
    assert sections[0]["title"] == "1_Large_Language_Models"  # the PDF's title is kept (D11)
    assert blocks[1]["kind"] == "heading"


# --- bookmarks -----------------------------------------------------------------------------------


def test_title_matched_mid_page() -> None:
    blocks = numbered(
        [
            make_page_blocks(1, ["Preface", "Preface text two"]),
            make_page_blocks(2, [PARAGRAPH, "1.1 Scope", PARAGRAPH]),
        ]
    )
    sections, source, dropped = build_sections(
        make_pages(2, ["i", "1"]), blocks, outline((1, "Preface", 1), (2, "Scope", 2))
    )
    assert (source, dropped) == ("bookmarks", 0)
    preface, scope = sections
    assert preface["anchor"] == "matched"
    assert scope["anchor"] == "matched"
    assert scope["start"] == 3
    assert scope["label"] == "1"
    assert scope["source"] == "bookmark"
    assert blocks[3]["kind"] == "heading"
    assert blocks[3]["level"] == 2
    # blocks above the match on the same page stay in the previous section
    assert blocks[2]["section"] == preface["id"]
    assert blocks[3]["section"] == scope["id"]
    assert blocks[4]["section"] == scope["id"]


def test_unmatched_title_is_anchored_to_the_page() -> None:
    blocks = numbered(
        [make_page_blocks(1, [PARAGRAPH]), make_page_blocks(2, [PARAGRAPH, PARAGRAPH])]
    )
    sections, source, _ = build_sections(
        make_pages(2), blocks, outline((1, "Nowhere to be found", 2))
    )
    assert source == "bookmarks"
    assert sections[0]["anchor"] == "page"
    assert sections[0]["start"] == 1
    assert sections[0]["page"] == 2
    assert blocks[1]["kind"] == "text"  # nothing was promoted to a heading
    assert blocks[0]["section"] is None
    assert blocks[1]["section"] == "s1"


def test_heading_candidate_wins_over_a_text_block_with_the_same_title() -> None:
    blocks = make_page_blocks(1, ["Storage", "Storage"])
    blocks[1]["kind"] = "heading"
    blocks[1]["level"] = 1
    sections, _, _ = build_sections(make_pages(1), blocks, outline((1, "Storage", 1)))
    assert sections[0]["start"] == 1


def test_equal_match_wins_over_ends_with_match() -> None:
    blocks = make_page_blocks(1, ["Intro to storage", "Storage"])
    sections, _, _ = build_sections(make_pages(1), blocks, outline((1, "Storage", 1)))
    assert sections[0]["start"] == 1


def test_furniture_and_code_never_match() -> None:
    blocks = [
        make_block(1, 0, "Chapter 3. Storage", furniture="header", bbox=(72, 20, 360, 30)),
        make_block(1, 1, "storage_engine = 1", kind="code", mono=True),
        make_block(1, 2, PARAGRAPH),
    ]
    sections, _, _ = build_sections(make_pages(1), blocks, outline((1, "Storage", 1)))
    assert sections[0]["anchor"] == "page"
    assert sections[0]["start"] == 1  # the page anchor skips the header (D6)


def test_long_paragraph_ending_in_the_title_does_not_match() -> None:
    blocks = make_page_blocks(1, [PARAGRAPH * 2 + "Scope", "Other"])
    sections, _, _ = build_sections(make_pages(1), blocks, outline((1, "Scope", 1)))
    assert sections[0]["anchor"] == "page"


def test_chapter_label_and_number_are_ignored_when_matching_titles() -> None:
    heading = make_block(2, 1, "2 Parsing", kind="heading")
    blocks = [
        make_block(1, 0, "Opening text"),
        make_block(2, 0, PARAGRAPH),
        heading,
        make_block(2, 2, PARAGRAPH),
    ]
    sections, source, dropped = build_sections(
        make_pages(2), blocks, outline((1, "Chapter 2: Parsing", 2))
    )
    assert (source, dropped) == ("bookmarks", 0)
    assert sections[0]["anchor"] == "matched"
    assert sections[0]["start"] == 2
    assert blocks[2]["level"] == 1


def test_furniture_and_code_never_match_a_title() -> None:
    blocks = [
        make_block(1, 0, "Parsing", furniture="header"),
        make_block(1, 1, "Parsing", kind="code"),
        make_block(1, 2, PARAGRAPH),
    ]
    sections, _, _ = build_sections(make_pages(1), blocks, outline((1, "Parsing", 1)))
    assert sections[0]["anchor"] == "page"


def test_bookmark_without_target_is_dropped_and_counted() -> None:
    blocks = numbered([make_page_blocks(1, ["A heading"]), make_page_blocks(2, [PARAGRAPH])])
    sections, source, dropped = build_sections(
        make_pages(2),
        blocks,
        outline((1, "A heading", 1), (1, "Dead link", 0), (1, "Past the end", 9), (1, "Neg", -1)),
    )
    assert source == "bookmarks"
    assert dropped == 3
    assert [s["title"] for s in sections] == ["A heading"]
    assert sections[0]["id"] == "s1"


def test_blank_bookmark_title_is_dropped() -> None:
    blocks = make_page_blocks(1, [PARAGRAPH])
    sections, source, dropped = build_sections(make_pages(1), blocks, outline((1, "   ", 1)))
    assert (sections, source, dropped) == ([], "none", 1)


def test_all_bookmarks_dropped_falls_back_to_headings() -> None:
    blocks = make_page_blocks(1, [PARAGRAPH, "Real heading"])
    blocks[1]["kind"] = "heading"
    blocks[1]["level"] = 1
    sections, source, dropped = build_sections(make_pages(1), blocks, outline((1, "Dead", 0)))
    assert (source, dropped) == ("heuristic", 1)
    assert sections[0]["source"] == "heuristic"
    assert sections[0]["anchor"] == "heading"


def test_start_is_clamped_to_the_previous_start() -> None:
    blocks = numbered(
        [
            make_page_blocks(1, [PARAGRAPH, "Second", PARAGRAPH, "First thing"]),
            make_page_blocks(2, [PARAGRAPH]),
        ]
    )
    # The outline lists "First thing" (block 3) before "Second" (block 1) on the same page.
    sections, _, _ = build_sections(
        make_pages(2), blocks, outline((1, "First thing", 1), (1, "Second", 1))
    )
    assert [s["start"] for s in sections] == [3, 3]
    assert sections[1]["anchor"] == "matched"
    assert [b["section"] for b in blocks] == [None, None, None, "s2", "s2"]


def test_page_anchor_on_a_page_without_blocks_borrows_the_next_page() -> None:
    blocks = numbered([make_page_blocks(1, [PARAGRAPH]), make_page_blocks(3, [PARAGRAPH])])
    sections, _, _ = build_sections(make_pages(3), blocks, outline((1, "Picture chapter", 2)))
    assert sections[0]["anchor"] == "page"
    assert sections[0]["start"] == 1
    assert sections[0]["page"] == 2


def test_page_anchor_after_the_last_block_starts_at_the_end() -> None:
    blocks = make_page_blocks(1, [PARAGRAPH])
    sections, _, _ = build_sections(make_pages(2), blocks, outline((1, "Empty tail", 2)))
    assert (sections[0]["start"], sections[0]["end"]) == (1, 1)


def test_parent_end_and_block_sections() -> None:
    blocks = numbered(
        [
            make_page_blocks(1, ["Front matter", PARAGRAPH]),
            make_page_blocks(2, ["Chapter One", PARAGRAPH, "Alpha", PARAGRAPH, "Beta", PARAGRAPH]),
            make_page_blocks(3, ["Chapter Two", PARAGRAPH, "Gamma", PARAGRAPH]),
        ]
    )
    sections, source, _ = build_sections(
        make_pages(3),
        blocks,
        outline(
            (1, "Chapter One", 2),
            (2, "Alpha", 2),
            (2, "Beta", 2),
            (1, "Chapter Two", 3),
            (2, "Gamma", 3),
        ),
    )
    assert source == "bookmarks"
    assert [s["id"] for s in sections] == ["s1", "s2", "s3", "s4", "s5"]
    assert [s["parent"] for s in sections] == [None, "s1", "s1", None, "s4"]
    assert [(s["start"], s["end"]) for s in sections] == [(2, 8), (4, 6), (6, 8), (8, 12), (10, 12)]
    sections_of_blocks = [b["section"] for b in blocks]
    assert sections_of_blocks[:2] == [None, None]  # before the first section
    assert sections_of_blocks[2:4] == ["s1", "s1"]
    assert sections_of_blocks[4:6] == ["s2", "s2"]
    assert sections_of_blocks[6:8] == ["s3", "s3"]
    assert sections_of_blocks[8:10] == ["s4", "s4"]
    assert sections_of_blocks[10:] == ["s5", "s5"]


def test_subtree_end_spans_nested_levels() -> None:
    blocks = make_page_blocks(1, ["Top", "Mid", "Low", PARAGRAPH, "Next top"])
    sections, _, _ = build_sections(
        make_pages(1),
        blocks,
        outline((1, "Top", 1), (2, "Mid", 1), (3, "Low", 1), (1, "Next top", 1)),
    )
    assert [(s["id"], s["start"], s["end"]) for s in sections] == [
        ("s1", 0, 4),
        ("s2", 1, 4),
        ("s3", 2, 4),
        ("s4", 4, 5),
    ]
    assert sections[2]["parent"] == "s2"


def test_skipped_outline_level_still_has_a_parent() -> None:
    blocks = make_page_blocks(1, ["Top", "Deep", PARAGRAPH])
    sections, _, _ = build_sections(make_pages(1), blocks, outline((1, "Top", 1), (3, "Deep", 1)))
    assert sections[1]["parent"] == "s1"
    assert sections[1]["level"] == 3


# --- heuristic and none --------------------------------------------------------------------------


def test_heuristic_sections_from_headings() -> None:
    blocks = make_page_blocks(1, [PARAGRAPH, "1 Introduction", PARAGRAPH, "1.1 Scope", PARAGRAPH])
    blocks[1]["kind"], blocks[1]["level"] = "heading", 1
    blocks[3]["kind"], blocks[3]["level"] = "heading", 2
    sections, source, dropped = build_sections(make_pages(1, ["7"]), blocks, [])
    assert (source, dropped) == ("heuristic", 0)
    assert [(s["title"], s["level"], s["parent"], s["start"], s["end"]) for s in sections] == [
        ("1 Introduction", 1, None, 1, 5),
        ("1.1 Scope", 2, "s1", 3, 5),
    ]
    assert {s["source"] for s in sections} == {"heuristic"}
    assert {s["anchor"] for s in sections} == {"heading"}
    assert sections[0]["label"] == "7"
    assert [b["section"] for b in blocks] == [None, "s1", "s1", "s2", "s2"]


def test_source_none_without_bookmarks_or_headings() -> None:
    blocks = make_page_blocks(1, [PARAGRAPH, PARAGRAPH])
    sections, source, dropped = build_sections(make_pages(1), blocks, [])
    assert (sections, source, dropped) == ([], "none", 0)
    assert [b["section"] for b in blocks] == [None, None]


def test_empty_document() -> None:
    assert build_sections([], [], []) == ([], "none", 0)


# --- build_structure -----------------------------------------------------------------------------


def structure_blocks() -> list[Block]:
    """Six pages with a repeating header, body text and two headings."""
    blocks: list[Block] = []
    for page in range(1, 7):
        blocks.append(make_block(page, 0, "Running title", bbox=(72, 20, 360, 30), size=8))
        if page == 2:
            blocks.append(
                make_block(page, 1, "1 Introduction", bbox=(72, 100, 360, 120), size=10, bold=True)
            )
        if page == 4:
            blocks.append(
                make_block(page, 1, "1.1 Scope", bbox=(72, 100, 360, 120), size=10, bold=True)
            )
        blocks.append(make_block(page, 2, PARAGRAPH, bbox=(72, 200, 360, 300), size=10))
    return blocks


def test_build_structure_with_bookmarks_returns_bookmarks() -> None:
    blocks = structure_blocks()
    pages = make_pages(6)
    sections, source, dropped = build_structure(
        pages, blocks, outline((1, "Introduction", 2), (2, "Scope", 4), (1, "Dead", 0))
    )
    assert (source, dropped) == ("bookmarks", 1)
    assert [s["title"] for s in sections] == ["Introduction", "Scope"]
    assert [s["anchor"] for s in sections] == ["matched", "matched"]
    assert sum(1 for b in blocks if b["furniture"] == "header") == 6
    assert sum(1 for b in blocks if b["kind"] == "heading") == 2


def test_large_top_of_page_chapter_titles_stay_headings_and_are_anchored() -> None:
    chapters = {
        3: "1 Chapter title number 1",
        8: "2 Chapter title number 2",
        13: "3 Chapter title number 3",
    }
    blocks: list[Block] = []
    for page in range(1, 17):
        blocks.append(make_block(page, 0, "Running header", bbox=(72, 20, 360, 30), size=8))
        if page in chapters:
            blocks.append(
                make_block(page, 1, chapters[page], bbox=(72, 62.8, 360, 84.8), size=16, bold=True)
            )
        blocks.append(make_block(page, 2, PARAGRAPH, bbox=(72, 200, 360, 300), size=10))
    marks = outline(
        (1, "Chapter title number 1", 3),
        (1, "Chapter title number 2", 8),
        (1, "Chapter title number 3", 13),
    )
    sections, source, dropped = build_structure(make_pages(16), blocks, marks)
    assert (source, dropped) == ("bookmarks", 0)
    assert [s["anchor"] for s in sections] == ["matched"] * 3
    big = [b for b in blocks if b["font"]["size"] == 16]
    assert [b["kind"] for b in big] == ["heading"] * 3
    assert [b["furniture"] for b in big] == [None] * 3
    assert sum(1 for b in blocks if b["furniture"] == "header") == 16


def test_build_structure_without_bookmarks_returns_heuristic() -> None:
    blocks = structure_blocks()
    sections, source, dropped = build_structure(make_pages(6), blocks, [])
    assert (source, dropped) == ("heuristic", 0)
    assert [(s["title"], s["level"]) for s in sections] == [("1 Introduction", 1), ("1.1 Scope", 2)]
    assert [b["kind"] for b in blocks if b["kind"] == "heading"] == ["heading", "heading"]


def test_build_structure_on_plain_text_gives_none() -> None:
    blocks = [make_block(p, 0, PARAGRAPH) for p in range(1, 4)]
    assert build_structure(make_pages(3), blocks, []) == ([], "none", 0)


def test_no_structure_module_imports_pymupdf() -> None:
    for path in Path(structure_pkg.__file__).parent.glob("*.py"):
        tree = ast.parse(path.read_text(encoding="utf-8"))
        for node in ast.walk(tree):
            names: list[str] = []
            if isinstance(node, ast.Import):
                names = [alias.name for alias in node.names]
            elif isinstance(node, ast.ImportFrom) and node.module:
                names = [node.module]
            assert not any(n.split(".")[0] in ("pymupdf", "fitz") for n in names), path.name


# --- page anchors skip furniture (D6); running heads never anchor (finding f) ---------------------


def test_page_anchor_skips_a_leading_header() -> None:
    blocks = [
        make_block(1, 0, PARAGRAPH),
        make_block(2, 0, "Running head 2", furniture="header", bbox=(72, 20, 360, 30)),
        make_block(2, 1, PARAGRAPH),
        make_block(2, 2, PARAGRAPH),
    ]
    sections, _, _ = build_sections(make_pages(2), blocks, outline((1, "Nowhere", 2)))
    assert sections[0]["anchor"] == "page"
    assert sections[0]["start"] == 2
    assert blocks[1]["section"] is None  # the head above the start belongs to the previous section


def test_page_anchor_on_a_page_of_furniture_only_borrows_the_next_page() -> None:
    blocks = [
        make_block(2, 0, "Running head", furniture="header", bbox=(72, 20, 360, 30)),
        make_block(2, 1, "2", furniture="footer", bbox=(200, 620, 210, 630)),
        make_block(3, 0, "Running head", furniture="header", bbox=(72, 20, 360, 30)),
        make_block(3, 1, PARAGRAPH),
    ]
    sections, _, _ = build_sections(make_pages(3), blocks, outline((1, "Nowhere", 2)))
    assert sections[0]["start"] == 3


def test_page_anchor_with_furniture_only_after_the_target_starts_at_the_end() -> None:
    blocks = [make_block(1, 0, PARAGRAPH), make_block(2, 0, "2", furniture="footer")]
    sections, _, _ = build_sections(make_pages(2), blocks, outline((1, "Nowhere", 2)))
    assert sections[0]["start"] == 2


def test_running_head_with_the_bookmark_title_never_anchors_it() -> None:
    blocks = [
        make_block(1, 0, "1.3. The first program 3", furniture="header", bbox=(72, 20, 360, 30)),
        make_block(1, 1, "1.3 The first program", kind="heading", bbox=(72, 60, 360, 80), size=14),
        make_block(1, 2, PARAGRAPH),
    ]
    sections, _, _ = build_sections(make_pages(1), blocks, outline((1, "The first program", 1)))
    assert sections[0]["anchor"] == "matched"
    assert sections[0]["start"] == 1
    assert blocks[0]["kind"] == "text"  # the head was not promoted


def test_running_head_alone_leaves_the_bookmark_on_the_page() -> None:
    blocks = [
        make_block(1, 0, "The first program", furniture="header", bbox=(72, 20, 360, 30)),
        make_block(1, 1, PARAGRAPH),
    ]
    sections, _, _ = build_sections(make_pages(1), blocks, outline((1, "The first program", 1)))
    assert sections[0]["anchor"] == "page"
    assert sections[0]["start"] == 1
    assert blocks[0]["kind"] == "text"


def test_large_heading_in_the_top_band_still_anchors() -> None:
    blocks = [
        make_block(1, 0, "Running head", bbox=(72, 20, 360, 30), size=8),
        make_block(1, 1, "2 Methods", bbox=(72, 50, 360, 72), size=16, bold=True),
        make_block(1, 2, PARAGRAPH, bbox=(72, 200, 360, 300)),
    ]
    sections, _, _ = build_structure(make_pages(1), blocks, outline((1, "Methods", 1)))
    assert sections[0]["anchor"] == "matched"
    assert sections[0]["start"] == 1
    assert blocks[1]["furniture"] is None
