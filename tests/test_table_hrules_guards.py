"""Framed regions that are not tables, and the refusals of rule B (`specs/pdf-indexing`).

One test per scenario of "Framed regions that are not tables", one per refusal of B1 to B7, and
the frames of one page in two columns. Where a refusal is the point, a control with one detail
changed shows that the table is found otherwise, so a test cannot pass for another reason. A
refused frame returns nothing and leaves the page's fragments to the text rules. Invented data
only.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from collections.abc import Sequence
from pathlib import Path

import pymupdf

from analyze_document_axi.pdf.table_emit import Found
from analyze_document_axi.pdf.table_hrules import find_hruled
from helpers import Stroke, Text
from test_table_hrules import (
    CAPTION_BELOW,
    PARAGRAPHS,
    TOOLS,
    TOOLS_RULES,
    framed,
    grid_of,
    hlines,
    only,
    page_of,
    pieces_of,
    stacked,
    tools_page,
    wrap,
)

RULES = hlines([100, 124, 192], 60, 300)


def only_rows(found: list[Found]) -> int:
    return only(found)["rows"]


def two_columns(left: Sequence[str], right: Sequence[str], top: float = 144) -> list[Text]:
    """A header row and the lines of two columns, 18 pt apart, from `top`."""
    runs = [Text(66, 116, "Name", "hebo"), Text(146, 116, "Note", "hebo")]
    for i, (a, b) in enumerate(zip(left, right, strict=False)):
        runs += [Text(66, top + 18 * i, a), Text(146, top + 18 * i, b)]
    for i, a in enumerate(left[len(right) :], start=len(right)):
        runs.append(Text(66, top + 18 * i, a))
    for i, b in enumerate(right[len(left) :], start=len(left)):
        runs.append(Text(146, top + 18 * i, b))
    return runs


# ---- Framed regions that are not tables -------------------------------------------------------


def test_frame_without_a_caption(tmp_path: Path) -> None:
    assert framed(tools_page(tmp_path, [])) == []
    assert len(framed(tools_page(tmp_path))) == 1  # the control: the caption makes it a table


def test_a_caption_must_start_with_table_and_a_number(tmp_path: Path) -> None:
    for text in ("Tables of tools", "See Table 2: Local tools", "Table: Local tools", "Figure 2"):
        assert framed(tools_page(tmp_path, [Text(60, 212, text)])) == [], text


def test_algorithm_box(tmp_path: Path) -> None:
    steps = [
        Text(66, 116, "Step", "hebo"),
        Text(106, 116, "Action", "hebo"),
        Text(66, 144, "1"),
        Text(106, 144, "Read the input"),
        Text(66, 162, "2"),
        Text(106, 162, "Sort the items"),
        Text(66, 180, "3"),
        Text(106, 180, "Return the first"),
    ]
    box = page_of(tmp_path, [*steps, Text(60, 212, "Algorithm 1: Search")], RULES)
    assert framed(box) == []
    same = page_of(tmp_path, [*steps, Text(60, 212, "Table 1: Search")], RULES, name="same.pdf")
    assert len(framed(same)) == 1  # the control: only the caption differs


def test_note_between_two_lines(tmp_path: Path) -> None:
    lines = wrap("This note says that the numbers below were made by hand and may be off", 220)
    runs = [*stacked(66, 116, lines), Text(60, 212, "Table 1: Note")]
    assert framed(page_of(tmp_path, runs, hlines([100, 190], 60, 300))) == []


def test_listing_between_lines(tmp_path: Path) -> None:
    def listing(font: str, head: str) -> list[Text]:
        runs = [Text(66, 116, "code", head), Text(166, 116, "note", head)]
        for i, (a, b) in enumerate(
            [("x = 1", "# one"), ("y = 22", "# two"), ("z = 333", "# three")]
        ):
            runs += [Text(66, 144 + 18 * i, a, font), Text(166, 144 + 18 * i, b, font)]
        return [*runs, CAPTION_BELOW]

    mono = page_of(tmp_path, listing("cour", "cour"), TOOLS_RULES)
    assert all(ln.mono for ln in mono.lines[:-1]) and framed(mono) == []
    # the control: the same words in a proportional font are a table
    plain = page_of(tmp_path, listing("helv", "hebo"), TOOLS_RULES, name="plain.pdf")
    assert len(framed(plain)) == 1


def test_paragraph_between_the_lines(tmp_path: Path) -> None:
    text = (
        "We ran the test on the new set and it was fine for all of the small cases we had in "
        "hand, and then we ran it once more on the old set with a new seed to be sure"
    )
    lines = wrap(text, 220)
    assert len(lines) >= 4
    runs = [*stacked(66, 116, lines), Text(60, 212, "Table 3: Remarks")]
    assert framed(page_of(tmp_path, runs, hlines([100, 124, 192], 60, 300))) == []


def test_columns_of_unequal_length_without_numbers(tmp_path: Path) -> None:
    unequal = two_columns(["Alpha", "Beta", "Gamma"], ["Open", "Closed"])
    assert framed(page_of(tmp_path, [*unequal, CAPTION_BELOW], RULES)) == []
    equal = two_columns(["Alpha", "Beta", "Gamma"], ["Open", "Closed", "Both"])
    assert len(framed(page_of(tmp_path, [*equal, CAPTION_BELOW], RULES, name="e.pdf"))) == 1


def test_a_frame_whose_text_is_taken(tmp_path: Path) -> None:
    page = tools_page(tmp_path)
    for index in range(len(TOOLS)):
        assert framed(page, {index}) == []  # any one fragment of it is enough
    assert len(framed(page, {len(TOOLS)})) == 1  # the caption is no part of the frame


# ---- B1: what makes a frame -------------------------------------------------------------------


def test_a_vertical_line_touching_the_lines_gives_no_frame(tmp_path: Path) -> None:
    runs = [*TOOLS, CAPTION_BELOW]
    assert len(framed(page_of(tmp_path, runs, TOOLS_RULES))) == 1
    walled = [*TOOLS_RULES, (60, 100, 60, 192)]
    assert framed(page_of(tmp_path, runs, walled, name="w.pdf")) == []
    # a vertical line two points short of the line still touches it
    near = [*TOOLS_RULES, (60, 102, 60, 190)]
    assert framed(page_of(tmp_path, runs, near, name="n.pdf")) == []
    # a vertical line elsewhere does not
    apart = [*TOOLS_RULES, (340, 100, 340, 192)]
    assert len(framed(page_of(tmp_path, runs, apart, name="a.pdf"))) == 1


def test_a_vertical_line_touching_one_line_leaves_two_lines(tmp_path: Path) -> None:
    runs = [*TOOLS, CAPTION_BELOW]
    one = [*TOOLS_RULES, (150, 80, 150, 100)]  # a tick above the top line, touching it
    assert framed(page_of(tmp_path, runs, one)) == []


def test_lines_of_different_extents(tmp_path: Path) -> None:
    runs = [*TOOLS, CAPTION_BELOW]
    for x1 in (303.0, 304.0):  # within the tolerance of 4 pt
        near = [(60, 100, 300, 100), (60, 124, x1, 124), (60, 192, 300, 192)]
        assert len(framed(page_of(tmp_path, runs, near, name=f"{x1}.pdf"))) == 1
    far = [(60, 100, 300, 100), (60, 124, 305, 124), (60, 192, 300, 192)]
    assert framed(page_of(tmp_path, runs, far, name="far.pdf")) == []
    shifted = [(60, 100, 300, 100), (66, 124, 300, 124), (60, 192, 300, 192)]
    assert framed(page_of(tmp_path, runs, shifted, name="shifted.pdf")) == []


def test_two_lines_are_no_frame_and_short_lines_are_no_frame(tmp_path: Path) -> None:
    runs = [
        Text(62, 116, "Ab", "hebo"),
        Text(92, 116, "Cd", "hebo"),
        Text(62, 144, "ef"),
        Text(92, 144, "gh"),
        Text(62, 162, "ij"),
        Text(92, 162, "kl"),
        Text(60, 212, "Table 1: Short"),
    ]
    assert framed(page_of(tmp_path, runs, [(60, 100, 121, 100), (60, 192, 121, 192)])) == []
    short = hlines([100, 124, 192], 60, 118)  # 58 pt: a rule under a heading
    assert framed(page_of(tmp_path, runs, short, name="short.pdf")) == []
    ok = hlines([100, 124, 192], 60, 121)  # 61 pt
    assert len(framed(page_of(tmp_path, runs, ok, name="ok.pdf"))) == 1


def test_a_double_line_counts_once(tmp_path: Path) -> None:
    runs = [*TOOLS, CAPTION_BELOW]
    doubled = [(60, 100, 300, 100), (60, 101.5, 300, 101.5), (60, 192, 300, 192)]
    assert framed(page_of(tmp_path, runs, doubled)) == []  # two lines, not three


# ---- B3: the caption --------------------------------------------------------------------------


def test_a_caption_fifty_points_away(tmp_path: Path) -> None:
    for y in (252, 292):
        assert framed(tools_page(tmp_path, [Text(60, y, "Table 2: Local tools")])) == []


def test_a_caption_beside_the_frame_is_no_caption(tmp_path: Path) -> None:
    beside = [Text(310, 212, "Table 2: Local tools")]  # right of the frame's x range
    assert framed(tools_page(tmp_path, beside)) == []
    inside = [Text(60, 150, "Table 2: Local tools")]  # on a line of the frame, not near it
    assert framed(tools_page(tmp_path, inside)) == []


def test_the_caption_of_one_frame_does_not_serve_its_neighbour(tmp_path: Path) -> None:
    runs = [
        Text(46, 116, "Name", "hebo"),
        Text(116, 116, "Role", "hebo"),
        Text(46, 144, "Ada"),
        Text(116, 144, "Lead"),
        Text(46, 162, "Bo"),
        Text(116, 162, "Test"),
        Text(40, 214, "Table 1: Team"),
        Text(246, 116, "Month", "hebo"),
        Text(316, 116, "Cost", "hebo"),
        Text(246, 144, "June"),
        Text(316, 144, "Low"),
        Text(246, 162, "July"),
        Text(316, 162, "High"),
    ]
    rules = [*hlines([100, 124, 180], 40, 200), *hlines([100, 124, 180], 232, 392)]
    found = framed(page_of(tmp_path, runs, rules))
    assert [f.table["columns"] for f in found] == [["Name", "Role"]]


# ---- B4: columns and cells --------------------------------------------------------------------


def test_one_column_is_no_table(tmp_path: Path) -> None:
    runs = [Text(66, 116, "Name", "hebo")] + [
        Text(66, 144 + 18 * i, w) for i, w in enumerate("ABC")
    ]
    assert framed(page_of(tmp_path, [*runs, CAPTION_BELOW], RULES)) == []


def test_a_fragment_across_two_columns_that_its_cell_does_not_cover(tmp_path: Path) -> None:
    label = "A rather long label"
    end = 66 + pymupdf.get_text_length(label, fontname="helv", fontsize=10)

    def table(first: str) -> list[Text]:
        return [
            Text(66, 116, "Name", "hebo"),
            Text(end - 8, 116, "Note", "hebo"),
            Text(66, 144, "Ada"),
            Text(end + 8, 144, "Lead"),
            Text(66, 162, first),
            Text(end + 8, 162, "Test"),
            Text(66, 180, "Cy"),
            Text(end + 8, 180, "Docs"),
            CAPTION_BELOW,
        ]

    assert framed(page_of(tmp_path, table(label), RULES)) == []
    found = framed(page_of(tmp_path, table("Short"), RULES, name="short.pdf"))
    assert len(found) == 1  # the control: the same table without the long label


def test_a_fragment_outside_every_column_is_a_cut(tmp_path: Path) -> None:
    runs = two_columns(["Alpha", "Beta", "Gamma"], ["Open", "Closed", "Both"])
    rules = hlines([100, 124, 196], 60, 300)
    assert len(framed(page_of(tmp_path, [*runs, CAPTION_BELOW], rules))) == 1  # the control
    stray = [*runs, Text(106, 191, "x"), CAPTION_BELOW]  # in the gap between the columns
    assert framed(page_of(tmp_path, stray, rules, name="stray.pdf")) == []


def test_a_wide_frame_across_the_gap_of_two_text_columns(tmp_path: Path) -> None:
    left = wrap(
        "The first column holds a long run of plain text that a reader would call a note", 150
    )
    right = wrap(
        "The second column holds more plain text that goes on for about as long again", 150
    )
    runs = [Text(46, 116, "Left", "hebo"), Text(236, 116, "Right", "hebo")]
    runs += stacked(46, 144, left) + stacked(236, 144, right)
    runs.append(Text(40, 250, "Table 1: Notes"))
    page = page_of(tmp_path, runs, hlines([100, 124, 226], 40, 392))
    assert framed(page) == []  # one body row: the whole text would become one row of two cells


# ---- B5: bands --------------------------------------------------------------------------------


def test_a_band_without_evidence_refuses_the_whole_frame(tmp_path: Path) -> None:
    runs = [Text(66, 116, "Name", "hebo"), Text(146, 116, "Note", "hebo")]
    runs += [
        Text(66, 144, "Red"),
        Text(146, 144, "Warm"),
        Text(66, 162, "Blue"),
        Text(146, 162, "Cold"),
    ]
    runs += [Text(66, 192, "Pine"), Text(146, 192, "Tall"), Text(66, 210, "Oak")]  # a cell short
    runs.append(Text(60, 240, "Table 8: Trees"))
    page = page_of(tmp_path, runs, hlines([100, 124, 172, 220], 60, 260))
    assert framed(page) == []
    good = [*runs, Text(146, 210, "Wide")]
    assert (
        len(framed(page_of(tmp_path, good, hlines([100, 124, 172, 220], 60, 260), name="g.pdf")))
        == 1
    )


def test_a_label_without_a_partner_in_a_band_refuses_the_frame(tmp_path: Path) -> None:
    runs = [Text(66, 116, "Name", "hebo"), Text(146, 116, "Note", "hebo")]
    runs += [Text(66, 144, "Red"), Text(146, 144, "Warm"), Text(66, 162, "Blue")]
    runs += [
        Text(66, 192, "Pine"),
        Text(146, 192, "Tall"),
        Text(66, 210, "Oak"),
        Text(146, 210, "Hard"),
    ]
    runs.append(Text(60, 240, "Table 8: Trees"))
    assert framed(page_of(tmp_path, runs, hlines([100, 124, 172, 220], 60, 260))) == []


def test_lines_that_do_not_sit_side_by_side_refuse_the_frame(tmp_path: Path) -> None:
    def table(shift: float) -> list[Text]:
        runs = [Text(66, 116, "Name", "hebo"), Text(146, 116, "Note", "hebo")]
        runs += [Text(66, 144, "Red"), Text(146, 144, "Warm"), Text(66, 162, "Blue")]
        runs += [Text(146, 162, "Cold"), Text(66, 192, "Pine"), Text(66, 210, "Oak")]
        runs += [Text(66, 228, "Fir"), Text(146, 192 + shift, "Tall")]
        runs += [Text(146, 210 + shift, "Hard"), Text(146, 228 + shift, "Soft")]
        return [*runs, Text(60, 258, "Table 8: Trees")]

    rules = hlines([100, 124, 172, 240], 60, 260)
    assert len(framed(page_of(tmp_path, table(0), rules))) == 1  # the control
    assert framed(page_of(tmp_path, table(9), rules, name="off.pdf")) == []


def test_entries_of_several_words_are_rows(tmp_path: Path) -> None:
    entries = ["Open the file", "Reads every line of the file", "Then closes it again"]
    runs = [Text(66, 116, "Step", "hebo"), Text(176, 116, "Does", "hebo")]
    runs += [Text(66, 144 + 18 * i, f"S{i}") for i in range(3)]
    runs += [Text(176, 144 + 18 * i, e) for i, e in enumerate(entries)]
    runs.append(Text(60, 212, "Table 9: Steps"))
    page = page_of(tmp_path, runs, hlines([100, 124, 196], 60, 340))
    assert only_rows(framed(page)) == 4  # every break leaves room: the lines are entries


# ---- B7: accept -------------------------------------------------------------------------------


def test_a_header_and_one_row_is_too_little(tmp_path: Path) -> None:
    runs = [*two_columns(["Alpha"], ["Open"]), Text(60, 190, "Table 9: Tiny")]
    assert framed(page_of(tmp_path, runs, hlines([100, 124, 160], 60, 300))) == []
    more = [*two_columns(["Alpha", "Beta"], ["Open", "Closed"]), Text(60, 190, "Table 9: Tiny")]
    assert len(framed(page_of(tmp_path, more, hlines([100, 124, 178], 60, 300), name="m.pdf"))) == 1


def test_rows_that_do_not_fill_the_columns_are_no_table(tmp_path: Path) -> None:
    runs = [
        Text(66, 116, "A", "hebo"),
        Text(146, 116, "B", "hebo"),
        Text(226, 116, "C", "hebo"),
    ]
    runs += [Text(66, 144, "x"), Text(146, 144, "y"), Text(66, 162, "z"), Text(226, 162, "w")]
    runs += [Text(146, 180, "u"), Text(226, 180, "v")]
    runs.append(Text(60, 212, "Table 9: Gaps"))
    assert framed(page_of(tmp_path, runs, hlines([100, 124, 192], 60, 300))) == []


# ---- the page as a whole ----------------------------------------------------------------------


def test_a_refused_frame_leaves_the_next_frame_alone(tmp_path: Path) -> None:
    bad = two_columns(["Alpha", "Beta", "Gamma"], ["Open", "Closed"])
    good = [Text(66, 316, "Id", "hebo"), Text(176, 316, "Size", "hebo")]
    good += [Text(66, 344, "x"), Text(176, 344, "10"), Text(66, 362, "y"), Text(176, 362, "20")]
    runs = [*bad, Text(60, 212, "Table 1: Bad"), *good, Text(60, 398, "Table 2: Good")]
    rules: list[Stroke] = [*hlines([100, 124, 192], 60, 300), *hlines([300, 324, 374], 60, 300)]
    page = page_of(tmp_path, runs, rules)
    pieces = pieces_of(page)
    before = list(pieces)
    found = find_hruled(pieces, page.rules, set())
    assert pieces == before
    assert [f.table["columns"] for f in found] == [["Id", "Size"]]
    assert grid_of(found[0].table) == [["Id", "Size"], ["x", "10"], ["y", "20"]]
    used = {p.index for p in found[0].pieces}
    assert used == {
        i for i, p in enumerate(pieces) if p.line.text in {"Id", "Size", "x", "10", "y", "20"}
    }


# ---- Several frames on one page ----------------------------------------------------------------


def small_table(top: float, tag: str) -> list[Text]:
    """A header and two rows, 100 pt tall from `top`; its lines go at `top`, +24 and +74."""
    return [
        Text(66, top + 16, "Id", "hebo"),
        Text(176, top + 16, "Size", "hebo"),
        Text(66, top + 44, f"x{tag}"),
        Text(176, top + 44, "10"),
        Text(66, top + 62, f"y{tag}"),
        Text(176, top + 62, "20"),
    ]


def test_two_tables_of_one_width_one_above_the_other_are_two_frames(tmp_path: Path) -> None:
    """Their lines have one extent; a caption between two lines cuts the group."""
    rules = [*hlines([100, 124, 174], 60, 260), *hlines([240, 264, 314], 60, 260)]
    above = [*small_table(100, "1"), Text(66, 232, "Table 2: Sizes"), Text(66, 92, "Table 1: Keys")]
    below = [*small_table(100, "1"), *small_table(240, "2")]
    below += [Text(66, 192, "Table 1: Keys"), Text(66, 332, "Table 2: Sizes")]
    for name, texts in (("above", above + small_table(240, "2")), ("below", below)):
        found = framed(page_of(tmp_path, texts, rules, name=f"{name}.pdf"))
        assert [grid_of(f.table) for f in found] == [
            [["Id", "Size"], ["x1", "10"], ["y1", "20"]],
            [["Id", "Size"], ["x2", "10"], ["y2", "20"]],
        ], name
        assert all(f.table["source"] == "hrules" and f.table["header_rows"] == 1 for f in found)


def test_a_paragraph_between_two_tables_of_one_width_stays_text(tmp_path: Path) -> None:
    rules = [*hlines([100, 124, 174], 60, 260), *hlines([300, 324, 374], 60, 260)]
    para = wrap(
        "Between the two tables stands a paragraph of plain text that is no part of either", 190
    )
    runs = [*small_table(100, "1"), Text(66, 92, "Table 1: Keys")]
    runs += [*stacked(66, 200, para), Text(66, 292, "Table 2: Sizes"), *small_table(300, "2")]
    page = page_of(tmp_path, runs, rules)
    found = framed(page)
    assert len(found) == 2
    used = {p.line.text for f in found for p in f.pieces}
    assert not used & set(para) and "Between the two tables stands a" not in used


def test_a_caption_in_the_other_column_does_not_cut_the_frame(tmp_path: Path) -> None:
    page = page_of(
        tmp_path,
        [*TOOLS, CAPTION_BELOW, Text(320, 150, "Table 7: Elsewhere")],
        [*TOOLS_RULES, *hlines([300, 324], 320, 420)],
        width=480,
    )
    assert only(framed(page))["rows"] == 4


def test_two_frames_side_by_side_on_a_page_of_two_text_columns(tmp_path: Path) -> None:
    body = "The text of the page runs in two columns and the tables stand in them as one each"
    lines = wrap(body * 3, 160)
    runs = stacked(40, 40, lines[:3]) + stacked(232, 40, lines[3:6])
    runs += [
        Text(46, 116, "Name", "hebo"),
        Text(116, 116, "Role", "hebo"),
        Text(46, 144, "Ada"),
        Text(116, 144, "Lead"),
        Text(46, 162, "Bo"),
        Text(116, 162, "Test"),
        Text(40, 214, "Table 1: Team"),
        Text(246, 116, "Month", "hebo"),
        Text(316, 116, "Cost", "hebo"),
        Text(246, 144, "June"),
        Text(316, 144, "120"),
        Text(246, 162, "July"),
        Text(316, 162, "95"),
        Text(240, 214, "Table 2: Costs"),
    ]
    runs += stacked(40, 250, lines[6:9]) + stacked(232, 250, lines[9:12])
    rules = [*hlines([100, 124, 180], 40, 200), *hlines([100, 124, 180], 232, 392)]
    page = page_of(tmp_path, runs, rules)
    found = framed(page)
    assert [f.table["columns"] for f in found] == [["Name", "Role"], ["Month", "Cost"]]
    used = {p.line.text for f in found for p in f.pieces}
    assert used == {
        "Name",
        "Role",
        "Ada",
        "Lead",
        "Bo",
        "Test",
        "Month",
        "Cost",
        "June",
        "120",
        "July",
        "95",
    }


def test_a_frame_that_crosses_the_gap_of_two_text_columns_as_a_table(tmp_path: Path) -> None:
    """Five bands of two paragraphs each across both columns: a table of running text."""
    runs = [Text(46, 116, "Left", "hebo"), Text(236, 116, "Right", "hebo")]
    rules, top = [100.0, 124.0], 124.0
    for left, right in PARAGRAPHS[:3]:
        a, b = wrap(left, 150), wrap(right, 150)
        runs += stacked(46, top + 14, a) + stacked(236, top + 14, b)
        top += 14 + 12 * max(len(a), len(b)) + 4
        rules.append(top)
    runs.append(Text(40, top + 18, "Table 3: Two columns"))
    found = framed(page_of(tmp_path, runs, hlines(rules, 40, 392)))
    table = only(found)
    assert (table["rows"], table["cols"], table["header_rows"]) == (4, 2, 1)
    assert grid_of(table)[1][0] == " ".join(wrap(PARAGRAPHS[0][0], 150))
