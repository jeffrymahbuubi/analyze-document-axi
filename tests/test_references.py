"""Rule R (`pdf/references.py`) on hand-built blocks, and the invariants of both passes."""

import copy
from collections.abc import Sequence

import pytest

from analyze_document_axi.contracts import Block, Furniture, PageRecord
from analyze_document_axi.pdf.footnotes import add_footnotes
from analyze_document_axi.pdf.raw import RawMark
from analyze_document_axi.pdf.references import add_references
from helpers import make_block

WIDTH = 432.0


def pages(count: int = 2, width: float | None = WIDTH) -> list[PageRecord]:
    return [
        {"page": n, "label": None, "width": width, "height": 648.0, "rotation": 0, "blocks": 0}
        for n in range(1, count + 1)
    ]


def block(
    page: int,
    order: int,
    text: str,
    x: float = 72,
    *,
    kind: str = "text",
    furniture: Furniture | None = None,
    size: float = 10,
) -> Block:
    top = 100 + 14 * order
    lines = text.count("\n") + 1
    return make_block(
        page,
        order,
        text,
        kind=kind,  # pyright: ignore[reportArgumentType]
        bbox=(x, top, x + 200, top + 11 * lines),
        furniture=furniture,
        size=size,
    )


def head(page: int, order: int, text: str = "References", kind: str = "heading") -> Block:
    return block(page, order, text, kind=kind, size=14)


def starts(b: Block) -> list[tuple[int, int, str | None]]:
    info = b.get("reference")
    assert info is not None, b["text"]
    return [(s["line"], s["entry"], s["label"]) for s in info["starts"]]


def entry_of(b: Block) -> int:
    info = b.get("reference")
    assert info is not None, b["text"]
    return info["entry"]


def kinds(blocks: Sequence[Block]) -> list[str]:
    return [b["kind"] for b in blocks]


# --- Reference lists start at their heading ---------------------------------------------------


def test_heading_of_a_paper_ends_at_the_next_heading() -> None:
    blocks = [block(1, 0, "Body text.", 72), head(1, 1)]
    blocks += [
        block(1, 2 + n, f"Entry {n // 2}" if n % 2 == 0 else "rest", 72 + 10 * (n % 2))
        for n in range(64)
    ]
    blocks += [head(1, 70, "A Appendix"), block(1, 71, "Appendix text.")]
    add_references(pages(), blocks)
    assert kinds(blocks[2:66]) == ["reference"] * 64
    assert kinds(blocks[66:]) == ["heading", "text"]
    assert kinds(blocks[:2]) == ["text", "heading"]
    assert starts(blocks[2])[0][1] == 1 and starts(blocks[64])[0][1] == 32


def test_numbered_heading_starts_a_list() -> None:
    blocks = [head(1, 0, "7. Bibliography"), block(1, 1, "First entry.")]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["heading", "reference"]


@pytest.mark.parametrize(
    "title",
    [
        "REFERENCES",
        "references",
        "Works Cited",
        "Literature Cited",
        "7 References",
        "A.1 References",
        "References:",
    ],
)
def test_heading_forms(title: str) -> None:
    blocks = [head(1, 0, title), block(1, 1, "First entry.")]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["heading", "reference"]


@pytest.mark.parametrize("title", ["Reference", "Further reading", "Notes", "7.1.2.3 Referencesx"])
def test_other_headings_start_no_list(title: str) -> None:
    blocks = [head(1, 0, title), block(1, 1, "First entry.")]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["heading", "text"]


def test_plain_line_as_heading() -> None:
    blocks = [block(1, 0, "References", kind="text")]
    blocks += [block(1, n, f"[{n}] Entry {n}.") for n in range(1, 5)]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["text"] + ["reference"] * 4
    assert [starts(b) for b in blocks[1:]] == [[(0, n, str(n))] for n in range(1, 5)]


def test_sentence_that_names_references_starts_no_list() -> None:
    blocks = [block(1, 0, "References to earlier work are given below."), block(1, 1, "[1] A.")]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["text", "text"]


def test_a_two_line_block_is_no_head() -> None:
    blocks = [block(1, 0, "References\nand notes", kind="text"), block(1, 1, "[1] A.")]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["text", "text"]


def test_a_running_header_is_no_head() -> None:
    blocks = [block(1, 0, "References", kind="text", furniture="header"), block(1, 1, "[1] A.")]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["text", "text"]


def test_page_number_inside_the_list() -> None:
    footer = block(1, 3, "16", furniture="footer")
    blocks = [
        head(1, 0),
        block(1, 1, "[1] A."),
        block(1, 2, "[2] B."),
        footer,
        block(2, 0, "[3] C."),
    ]
    add_references(pages(), blocks)
    assert footer["kind"] == "text" and footer["furniture"] == "footer"
    assert "reference" not in footer
    assert kinds(blocks) == ["heading", "reference", "reference", "text", "reference"]
    assert starts(blocks[4]) == [(0, 3, "3")]


def test_a_furniture_block_that_is_the_heading_of_a_list_is_skipped() -> None:
    blocks = [
        head(1, 0),
        block(1, 1, "[1] A."),
        block(2, 0, "Header", kind="heading", furniture="header"),
    ]
    blocks.append(block(2, 1, "[2] B."))
    add_references(pages(), blocks)
    assert kinds(blocks) == ["heading", "reference", "heading", "reference"]


def test_list_ended_by_the_next_heading() -> None:
    blocks = [head(1, 0), block(1, 1, "[1] A."), head(1, 2, "Appendix"), block(1, 3, "[2] B.")]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["heading", "reference", "heading", "text"]


def test_caption_and_footnote_inside_the_region_stay() -> None:
    cap = block(1, 2, "Figure 1: A caption", kind="caption")
    note = block(1, 3, "1A note.", kind="footnote", size=8)
    note["footnote"] = {"markers": ["1"]}
    blocks = [head(1, 0), block(1, 1, "[1] A."), cap, note, block(1, 4, "[2] B.")]
    before = (copy.deepcopy(cap), copy.deepcopy(note))
    add_references(pages(), blocks)
    assert (cap, note) == before
    assert kinds(blocks) == ["heading", "reference", "caption", "footnote", "reference"]
    assert starts(blocks[4]) == [(0, 2, "2")]


def test_empty_region_makes_no_list() -> None:
    blocks = [head(1, 0), head(1, 1, "Appendix"), block(1, 2, "Text.")]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["heading", "heading", "text"]
    blocks = [head(1, 0)]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["heading"]


def test_a_heading_that_is_itself_the_next_list_head() -> None:
    blocks = [head(1, 0), head(1, 1, "Bibliography"), block(1, 2, "[1] A."), block(1, 3, "[2] B.")]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["heading", "heading", "reference", "reference"]
    assert starts(blocks[2]) == [(0, 1, "1")]


def test_a_text_head_inside_a_region_is_a_region_block() -> None:
    blocks = [head(1, 0), block(1, 1, "[1] A."), block(1, 2, "Bibliography", kind="text")]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["heading", "reference", "reference"]
    assert starts(blocks[2]) == []


def test_blocks_before_the_head_and_after_the_list_are_untouched() -> None:
    blocks = [
        block(1, 0, "[1] A looks like an entry."),
        head(1, 1),
        block(1, 2, "[1] B."),
        head(2, 0, "Index"),
    ]
    blocks.append(block(2, 1, "[2] C looks like an entry."))
    add_references(pages(), blocks)
    assert kinds(blocks) == ["text", "heading", "reference", "heading", "text"]


# --- Reference entries ------------------------------------------------------------------------


def test_two_lists_in_one_book_are_numbered_over_the_document() -> None:
    blocks = [head(1, 0, "Chapter 1"), head(1, 1)]
    blocks += [block(1, 2 + n, f"[{n + 1}] Entry.") for n in range(4)]
    blocks += [head(1, 6, "Chapter 2"), head(1, 7, "Bibliography")]
    blocks += [block(1, 8 + n, f"{n + 1}. Entry.") for n in range(3)]
    add_references(pages(), blocks)
    numbers = [s[1] for b in blocks if "reference" in b for s in starts(b)]
    assert numbers == [1, 2, 3, 4, 5, 6, 7]
    assert [s[2] for b in blocks if "reference" in b for s in starts(b)] == [
        "1",
        "2",
        "3",
        "4",
        "1",
        "2",
        "3",
    ]


def test_entry_in_two_blocks() -> None:
    blocks = [head(1, 0), block(1, 1, "[1] A."), block(1, 2, "[2] B.")]
    blocks += [block(1, 3, "[3] Short."), block(1, 4, "Continued text.")]
    add_references(pages(), blocks)
    assert kinds(blocks[1:]) == ["reference"] * 4
    assert starts(blocks[3]) == [(0, 3, "3")]
    assert starts(blocks[4]) == []
    assert entry_of(blocks[4]) == 3


def test_block_before_the_first_entry_stays_text() -> None:
    # unlabelled; the first block is set further in than a later block of its column
    blocks = [
        head(1, 0),
        block(1, 1, "Indented start.", 90),
        block(1, 2, "Entry one.", 72),
        block(1, 3, "rest", 90),
    ]
    add_references(pages(), blocks)
    assert kinds(blocks) == ["heading", "text", "reference", "reference"]
    assert starts(blocks[2]) == [(0, 1, None)]
    assert entry_of(blocks[3]) == 1


# --- Where a reference entry starts -----------------------------------------------------------


def test_hanging_indent() -> None:
    blocks = [head(1, 0)] + [block(1, 1 + n, f"Block {n}", 72 + 10 * (n % 2)) for n in range(4)]
    add_references(pages(), blocks)
    assert kinds(blocks[1:]) == ["reference"] * 4
    assert starts(blocks[1]) == [(0, 1, None)]
    assert starts(blocks[2]) == []
    assert starts(blocks[3]) == [(0, 2, None)]
    assert starts(blocks[4]) == []
    assert [entry_of(b) for b in blocks[1:]] == [1, 1, 2, 2]


def test_edge_tolerance_is_two_points() -> None:
    blocks = [head(1, 0), block(1, 1, "a", 72), block(1, 2, "b", 74), block(1, 3, "c", 74.1)]
    add_references(pages(), blocks)
    assert [len(starts(b)) for b in blocks[1:]] == [1, 1, 0]


def test_entry_continued_in_the_next_column() -> None:
    blocks = [head(1, 0), block(1, 1, "Entry A", 72), block(1, 2, "Entry B starts", 72)]
    blocks += [
        block(1, 3, "Entry C", 307),
        block(1, 4, "cont of C", 317),
        block(1, 5, "Entry D", 307),
    ]
    add_references(pages(), blocks)
    assert [len(starts(b)) for b in blocks[1:]] == [1, 1, 1, 0, 1]
    assert entry_of(blocks[4]) == 3
    assert starts(blocks[4]) == []


def test_continuation_block_at_the_top_of_the_right_column_records_the_entry_it_continues() -> None:
    blocks = [head(1, 0), block(1, 1, "Entry A", 72), block(1, 2, "Entry B starts at the foot", 72)]
    blocks += [block(2, 0, "and goes on in the right column.", 317), block(2, 1, "Entry C", 307)]
    # the right column's left edge is 307 (entry C): the continuation at 317 starts nothing
    add_references(pages(), blocks)
    assert starts(blocks[3]) == []
    assert entry_of(blocks[3]) == 2
    assert starts(blocks[4]) == [(0, 3, None)]


def test_left_edge_is_per_page_and_half() -> None:
    blocks = [head(1, 0), block(1, 1, "L1", 72), block(1, 2, "L1b", 82)]
    blocks += [block(2, 0, "R2", 300), block(2, 1, "R2b", 310), block(2, 2, "L2", 60)]
    add_references(pages(), blocks)
    assert [len(starts(b)) for b in blocks[1:]] == [1, 0, 1, 0, 1]


def test_bracket_labels_inside_one_block() -> None:
    text = "[10] I. Good.\nMaxout networks. 2013.\n[11] K. He.\nDeep nets. 2015."
    blocks = [head(1, 0), block(1, 1, text)]
    add_references(pages(), blocks)
    assert starts(blocks[1]) == [(0, 1, "10"), (2, 2, "11")]
    assert entry_of(blocks[1]) == 1


def test_a_block_that_starts_inside_an_entry_belongs_to_the_previous_one() -> None:
    blocks = [head(1, 0), block(1, 1, "[1] First."), block(1, 2, "tail of one\n[2] Second.")]
    add_references(pages(), blocks)
    assert starts(blocks[2]) == [(1, 2, "2")]
    assert entry_of(blocks[2]) == 1


def test_number_at_the_start_of_a_continuation_line() -> None:
    blocks = [
        head(1, 0),
        block(1, 1, "[3] C.\n[4] D."),
        block(1, 2, "More of D\n[2] E. 1999.\n[5] F."),
    ]
    add_references(pages(), blocks)
    assert starts(blocks[2]) == [(2, 3, "5")]
    assert entry_of(blocks[2]) == 2


def test_dotted_labels() -> None:
    blocks = [
        head(1, 0),
        block(1, 1, "11. First entry.\nwrapped\n12. Second.\n13.nospace"),
        block(1, 2, "12. again"),
    ]
    add_references(pages(), blocks)
    assert starts(blocks[1]) == [(0, 1, "11"), (2, 2, "12")]
    assert starts(blocks[2]) == []  # 12 is not 13
    assert entry_of(blocks[2]) == 2


def test_a_non_numeric_label() -> None:
    text = "[Knu84] D. Knuth. Book.\n[Lam86] L. Lamport. Book."
    blocks = [head(1, 0), block(1, 1, text), block(1, 2, "[3] Third.")]
    add_references(pages(), blocks)
    assert starts(blocks[1]) == [(0, 1, "Knu84"), (1, 2, "Lam86")]
    assert starts(blocks[2]) == [(0, 3, "3")]  # no numeric label before it


def test_label_forms_that_do_not_match() -> None:
    assert_text = [
        "[] empty",
        "[1 2] space",
        "[1234567890123] long",
        "1234. four digits",
        "1.5 not a label",
    ]
    blocks = [head(1, 0), block(1, 1, "[1] A.\n" + "\n".join(assert_text))]
    add_references(pages(), blocks)
    assert starts(blocks[1]) == [(0, 1, "1")]


def test_labelled_list_allows_leading_space_on_a_line() -> None:
    blocks = [head(1, 0), block(1, 1, "   [1] A."), block(1, 2, "  [2] B.")]
    add_references(pages(), blocks)
    assert [len(starts(b)) for b in blocks[1:]] == [1, 1]


def test_a_page_without_a_width_is_one_column() -> None:
    blocks = [head(1, 0), block(1, 1, "a", 72), block(1, 2, "b", 300)]
    add_references(pages(width=None), blocks)
    assert [len(starts(b)) for b in blocks[1:]] == [1, 0]


# --- Invariants of both passes ----------------------------------------------------------------


def _document() -> tuple[list[Block], list[list[RawMark]]]:
    big = "Body text of the paper goes on and on for a good while here. " * 4
    note = block(1, 2, "1A note at the foot.", kind="text", size=8)
    note["bbox"] = [72.0, 560.0, 272.0, 571.0]
    blocks = [
        block(1, 0, "Title", kind="heading", size=14),
        block(1, 1, big),
        note,
        block(1, 3, "Page 1", furniture="footer", size=8),
        head(2, 0),
        block(2, 1, "[1] A.\nwrapped\n[2] B."),
        block(2, 2, "tail of two"),
        head(2, 3, "Appendix"),
        block(2, 4, "Appendix text."),
    ]
    for n, b in enumerate(blocks):
        b["section"] = f"s{n % 2}"
        b["level"] = 1 if b["kind"] == "heading" else None
    page1 = [
        RawMark("1", (150.0, 116.0, 154.0, 122.0), False),
        RawMark("1", (72.0, 561.0, 76.0, 567.0), True),
    ]
    return blocks, [page1, []]


def test_only_kind_and_the_records_change() -> None:
    blocks, marks = _document()
    before = copy.deepcopy(blocks)
    add_footnotes(blocks, marks)
    add_references(pages(), blocks)
    assert [b["id"] for b in blocks] == [b["id"] for b in before]
    changed = {"kind", "footnote", "notes", "reference"}
    for new, old in zip(blocks, before, strict=True):
        assert {k: v for k, v in new.items() if k not in changed} == {
            k: v for k, v in old.items() if k not in changed
        }
    assert kinds(blocks) == [
        "heading",
        "text",
        "footnote",
        "text",
        "heading",
        "reference",
        "reference",
        "heading",
        "text",
    ]
    assert len(blocks[1].get("notes", [])) == 1
    assert blocks[3]["furniture"] == "footer"


def test_no_marks_and_no_list_head_returns_equal() -> None:
    blocks, _ = _document()
    blocks = [b for b in blocks if b["kind"] != "heading" or b["text"] != "References"]
    before = copy.deepcopy(blocks)
    add_footnotes(blocks, [[], []])
    add_references(pages(), blocks)
    assert blocks == before
