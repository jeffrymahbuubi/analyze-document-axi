"""Rules N and L (`pdf/footnotes.py`) on hand-built blocks and marks."""

from collections.abc import Sequence

from analyze_document_axi.contracts import Block, Furniture
from analyze_document_axi.pdf.footnotes import add_footnotes
from analyze_document_axi.pdf.raw import RawMark
from helpers import make_block

BODY = "Body text of the paper goes on and on for a good while here. " * 4
NOTE_BOX = (72, 560, 360, 580)


def body(
    page: int,
    order: int,
    text: str = BODY,
    bbox: Sequence[float] = (72, 100, 360, 148),
    furniture: Furniture | None = None,
) -> Block:
    return make_block(page, order, text, bbox=bbox, furniture=furniture)


def small(
    page: int,
    order: int,
    text: str,
    bbox: Sequence[float] = NOTE_BOX,
    furniture: Furniture | None = None,
) -> Block:
    return make_block(page, order, text, bbox=bbox, size=8, furniture=furniture)


def mark(text: str, x: float, y: float, lead: bool = False) -> RawMark:
    return RawMark(text, (x, y, x + 4, y + 6), lead)


def in_body(text: str, x: float = 200, lead: bool = False) -> RawMark:
    return mark(text, x, 103, lead)


def in_note(text: str, y: float = 561) -> RawMark:
    return mark(text, 72, y, True)


def markers(block: Block) -> list[str] | None:
    info = block.get("footnote")
    return None if info is None else info["markers"]


def links(block: Block) -> list[tuple[str, str, int]]:
    return [(n["marker"], n["target"], n["target_page"]) for n in block.get("notes", [])]


# --- Footnote blocks -----------------------------------------------------------------------------


def test_one_note() -> None:
    para, note = body(1, 0), small(1, 1, "1Code is available at the site.")
    add_footnotes([para, note], [[in_note("1")]])
    assert note["kind"] == "footnote"
    assert markers(note) == ["1"]
    assert note["text"].startswith("1")
    assert para["kind"] == "text"


def test_two_notes_in_one_block() -> None:
    note = small(1, 1, "6https://a.example\n7https://b.example", bbox=(72, 560, 360, 592))
    add_footnotes([body(1, 0), note], [[in_note("6"), in_note("7", 572)]])
    assert note["kind"] == "footnote"
    assert markers(note) == ["6", "7"]


def test_a_sign_is_a_mark() -> None:
    note = small(1, 1, "†Equal contribution of both authors.")
    add_footnotes([body(1, 0), note], [[in_note("†")]])
    assert note["kind"] == "footnote"
    assert markers(note) == ["†"]


def test_marker_forms() -> None:
    for text, ok in (("123", True), ("1234", False), ("\u2217", True), ("*†", True), ("a", False)):
        note = small(1, 1, f"{text}Some note text.")
        add_footnotes([body(1, 0), note], [[in_note(text)]])
        assert (note["kind"] == "footnote") is ok, text


def test_body_size_paragraph_with_a_mark_stays_text() -> None:
    para = body(1, 1, "2Starts with a raised two but is set like the body.", bbox=NOTE_BOX)
    add_footnotes([body(1, 0), para], [[in_note("2")]])
    assert para["kind"] == "text"
    assert "footnote" not in para


def test_small_paragraph_without_a_mark_stays_text() -> None:
    note = small(1, 1, "Source: annual report of the year.")
    add_footnotes([body(1, 0), note], [[]])
    assert note["kind"] == "text"


def test_the_mark_must_be_first_of_its_line() -> None:
    note = small(1, 1, "1Code is available at the site.")
    add_footnotes([body(1, 0), note], [[mark("1", 72, 561, lead=False)]])
    assert note["kind"] == "text"


def test_the_mark_must_start_a_line_of_the_text() -> None:
    note = small(1, 1, "Code 1 is available at the site.")
    add_footnotes([body(1, 0), note], [[in_note("1")]])
    assert note["kind"] == "text"


def test_the_first_line_must_start_with_the_first_mark() -> None:
    note = small(1, 1, "1First note\n2Second note", bbox=(72, 560, 360, 592))
    add_footnotes([body(1, 0), note], [[in_note("2", 572), in_note("1")]])
    assert note["kind"] == "text"
    note = small(1, 1, "1First note\n2Second note", bbox=(72, 560, 360, 592))
    add_footnotes([body(1, 0), note], [[in_note("1"), in_note("2", 572)]])
    assert markers(note) == ["1", "2"]


def test_a_mark_outside_the_block_does_not_count() -> None:
    note = small(1, 1, "1Code is available at the site.")
    add_footnotes([body(1, 0), note], [[mark("1", 72, 400, lead=True)]])
    assert note["kind"] == "text"


def test_marker_of_a_text_line_that_is_not_a_mark_text() -> None:
    note = small(1, 1, "1Code is available at the site.")
    add_footnotes([body(1, 0), note], [[in_note("x")]])
    assert note["kind"] == "text"


def test_two_marks_with_one_text_are_one_marker() -> None:
    note = small(1, 1, "1Code is here.\n1Again here.", bbox=(72, 560, 360, 592))
    add_footnotes([body(1, 0), note], [[in_note("1"), in_note("1", 572)]])
    assert markers(note) == ["1"]


def test_a_footnote_keeps_everything_but_its_kind() -> None:
    note = small(2, 1, "1Code is available at the site.")
    before = dict(note)
    add_footnotes([body(2, 0), note], [[], [in_note("1")]])
    assert {k: v for k, v in note.items() if k not in ("kind", "footnote")} == {
        k: v for k, v in before.items() if k != "kind"
    }


# --- Footnote marks link to their note ------------------------------------------------------------


def test_mark_and_note_on_one_page() -> None:
    para, note = body(1, 0), small(1, 1, "1Code is available at the site.")
    add_footnotes([para, note], [[in_body("1"), in_note("1")]])
    assert links(para) == [("1", note["id"], 1)]
    assert "notes" not in note


def test_two_marks_in_one_paragraph_to_one_block() -> None:
    para = body(1, 0)
    note = small(1, 1, "8Eight is here.\n9Nine is here.", bbox=(72, 560, 360, 592))
    marks = [in_body("8", 150), in_body("9", 250), in_note("8"), in_note("9", 572)]
    add_footnotes([para, note], [marks])
    assert links(para) == [("8", note["id"], 1), ("9", note["id"], 1)]


def test_links_keep_the_order_of_the_marks() -> None:
    para = body(1, 0)
    n1, n2 = small(1, 1, "1One."), small(1, 2, "2Two.", bbox=(72, 590, 360, 600))
    marks = [in_body("2", 150), in_body("1", 250), in_note("1"), mark("2", 72, 591, True)]
    add_footnotes([para, n1, n2], [marks])
    assert links(para) == [("2", n2["id"], 1), ("1", n1["id"], 1)]


def test_the_same_mark_twice_is_one_link() -> None:
    para, note = body(1, 0), small(1, 1, "1Code is available at the site.")
    add_footnotes([para, note], [[in_body("1", 150), in_body("1", 250), in_note("1")]])
    assert links(para) == [("1", note["id"], 1)]


def test_exponent_without_a_note_leaves_no_record() -> None:
    para, note = body(1, 0), small(1, 1, "1Code is available at the site.")
    add_footnotes([para, note], [[in_body("2"), in_note("1")]])
    assert "notes" not in para
    assert para["kind"] == "text"


def test_mark_in_a_table_leaves_no_record() -> None:
    table = make_block(1, 0, "a\tb", kind="table", bbox=(72, 100, 360, 148), size=8)
    add_footnotes([body(1, 1, bbox=(72, 200, 360, 248)), table], [[in_body("2")]])
    assert "notes" not in table


def test_a_table_is_never_a_host() -> None:
    table = make_block(1, 0, "a\tb", kind="table", bbox=(72, 100, 360, 148), size=8)
    note = small(1, 2, "1Code is available at the site.")
    add_footnotes(
        [body(1, 1, bbox=(72, 200, 360, 248)), table, note], [[in_body("1"), in_note("1")]]
    )
    assert "notes" not in table


def test_note_on_another_page_is_not_linked() -> None:
    para, note = body(4, 0), small(5, 0, "3Code is available at the site.")
    add_footnotes([para, note], [[], [], [], [in_body("3")], [in_note("3")]])
    assert "notes" not in para
    assert markers(note) == ["3"]


def test_heading_and_caption_are_hosts() -> None:
    head = make_block(1, 0, "Title", kind="heading", bbox=(72, 100, 360, 112), size=14)
    cap = make_block(1, 1, "Figure 1: A caption", kind="caption", bbox=(72, 300, 360, 312))
    note = small(1, 2, "1Code is available at the site.")
    marks = [mark("1", 150, 102), mark("1", 150, 302), in_note("1")]
    add_footnotes([body(1, 3, bbox=(72, 400, 360, 448)), head, cap, note], [marks])
    assert links(head) == [("1", note["id"], 1)]
    assert links(cap) == [("1", note["id"], 1)]


def test_a_lead_mark_in_a_body_paragraph_is_no_link() -> None:
    para, note = body(1, 0), small(1, 1, "1Code is available at the site.")
    add_footnotes([para, note], [[in_body("1", lead=True), in_note("1")]])
    assert "notes" not in para


def test_two_footnotes_with_one_marker_first_is_the_target() -> None:
    para = body(1, 0)
    first, second = (
        small(1, 1, "1First note."),
        small(1, 2, "1Second note.", bbox=(72, 590, 360, 600)),
    )
    marks = [in_body("1"), in_note("1"), mark("1", 72, 591, True)]
    add_footnotes([para, first, second], [marks])
    assert first["kind"] == second["kind"] == "footnote"
    assert links(para) == [("1", first["id"], 1)]


def test_a_mark_between_two_blocks_links_every_host_it_is_inside() -> None:
    a = body(1, 0, bbox=(72, 100, 360, 148))
    b = body(1, 1, bbox=(72, 148.5, 360, 190))
    note = small(1, 2, "1Code is available at the site.")
    add_footnotes([a, b, note], [[mark("1", 150, 146, False), in_note("1")]])
    assert links(a) == links(b) == [("1", note["id"], 1)]


# --- Furniture and the body size ------------------------------------------------------------------


def test_a_furniture_block_is_never_footnote_or_host() -> None:
    foot = small(1, 1, "1Code is available at the site.", furniture="footer")
    head = body(1, 2, "Header text", bbox=(72, 20, 360, 32), furniture="header")
    para = body(1, 0)
    add_footnotes([para, foot, head], [[in_note("1"), in_body("1"), mark("1", 100, 22)]])
    assert foot["kind"] == "text" and "footnote" not in foot
    assert "notes" not in para and "notes" not in head


def test_a_furniture_block_is_no_target_and_no_host_beside_a_real_note() -> None:
    host = body(1, 0, "Running header here", bbox=(72, 100, 360, 148), furniture="header")
    para = body(1, 1, bbox=(72, 100, 360, 148))
    note = small(1, 2, "1Code is available at the site.")
    add_footnotes([host, para, note], [[in_body("1"), in_note("1")]])
    assert "notes" not in host
    assert links(para) == [("1", note["id"], 1)]


def test_no_body_size_changes_nothing() -> None:
    note = small(1, 0, "1Code is available at the site.", furniture="footer")
    blocks = [note]
    add_footnotes(blocks, [[in_note("1")]])
    assert note["kind"] == "text" and "footnote" not in note and "notes" not in note
    empty: list[Block] = []
    add_footnotes(empty, [])
    assert empty == []


def test_no_marks_changes_nothing() -> None:
    blocks = [body(1, 0), small(1, 1, "1Code is available at the site.")]
    before = [dict(b) for b in blocks]
    add_footnotes(blocks, [[]])
    assert blocks == before
    add_footnotes(blocks, [])
    assert blocks == before


def test_a_page_past_the_marks_is_left_alone() -> None:
    note = small(3, 1, "1Code is available at the site.")
    add_footnotes([body(3, 0), note], [[in_note("1")]])
    assert note["kind"] == "text"
