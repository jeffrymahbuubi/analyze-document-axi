"""Rule K of link-tables-across-pages: which table blocks continue each other over a page break.

Blocks are built by hand with invented data; nothing runs the PDF reader.
"""

import copy
from collections.abc import Sequence
from typing import cast

import pytest

from analyze_document_axi.contracts import Block, CaptionInfo, Edge, Furniture
from analyze_document_axi.pdf.table_chains import MIN_COLUMN_OVERLAP, link_chains
from helpers import make_block, make_table_block

HEADER = ["Tanggal", "Keterangan", "No. Rekening Tujuan", "Jumlah"]


def data(first: int, count: int) -> list[list[str]]:
    return [
        [f"{(n % 28) + 1:02d}/05", f"Transfer {n}", f"88{n:06d}", f"{n * 1000}"]
        for n in range(first, first + count)
    ]


def part(
    page: int,
    order: int,
    rows: Sequence[Sequence[str]],
    *,
    header_rows: int = 0,
    open_edges: Sequence[Edge] = (),
    source: str | None = None,
    **kwargs: float,
) -> Block:
    block = make_table_block(page, order, rows, header_rows=header_rows, **kwargs)
    table = block["table"]
    assert table is not None
    if open_edges:
        table["open"] = list(open_edges)
    if source is not None:
        table["source"] = cast("str", source)  # type: ignore[typeddict-item]
    return block


def first_part(page: int = 1, order: int = 2, **kwargs: object) -> Block:
    return part(page, order, [HEADER, *data(1, 50)], header_rows=1, **kwargs)  # type: ignore[arg-type]


def second_part(page: int = 2, order: int = 1, **kwargs: object) -> Block:
    return part(page, order, data(51, 6), **kwargs)  # type: ignore[arg-type]


def text(page: int, order: int, line: str) -> Block:
    return make_block(page, order, line)


def furniture(page: int, order: int, line: str, kind: Furniture = "footer") -> Block:
    return make_block(page, order, line, furniture=kind)


def footnote(page: int, order: int, line: str) -> Block:
    return make_block(page, order, line, kind="footnote")


def caption(page: int, order: int, line: str, target: Block | None, number: str) -> Block:
    block = make_block(page, order, line, kind="caption")
    info: CaptionInfo = {
        "type": "table",
        "name": f"Table {number}",
        "number": number,
        "target": target["id"] if target else None,
        "target_page": target["page"] if target else None,
    }
    block["caption"] = info
    return block


def chain_of(block: Block) -> dict[str, object] | None:
    table = block["table"]
    assert table is not None
    return cast("dict[str, object] | None", table.get("chain"))


def no_chain(*blocks: Block) -> None:
    for block in blocks:
        assert chain_of(block) is None


def test_statement_table_over_two_pages() -> None:
    one, two = first_part(), second_part()
    assert link_chains([text(1, 0, "Statement"), one, two]) == 1
    assert chain_of(one) == {
        "head": one["id"],
        "part": 1,
        "parts": 2,
        "before": None,
        "after": two["id"],
        "split_row": False,
        "repeated_header": 0,
    }
    second = chain_of(two) or {}
    assert (second["head"], second["part"], second["parts"]) == (one["id"], 2, 2)
    assert (second["before"], second["after"]) == (one["id"], None)


def test_table_over_three_pages_shares_the_first_part() -> None:
    a = part(1, 1, data(1, 20), open_edges=["bottom"])
    b = part(2, 0, data(21, 40), open_edges=["top", "bottom"])
    c = part(3, 0, data(61, 5), open_edges=["top"])
    assert link_chains([a, b, c]) == 1
    records = [chain_of(x) for x in (a, b, c)]
    assert [r["part"] for r in records if r] == [1, 2, 3]
    assert {r["parts"] for r in records if r} == {3}
    assert {r["head"] for r in records if r} == {a["id"]}
    assert [r["before"] for r in records if r] == [None, a["id"], b["id"]]
    assert [r["after"] for r in records if r] == [b["id"], c["id"], None]


def test_a_chain_of_four_pages_and_a_second_chain_count_separately() -> None:
    pages = [part(n, 0, data(n * 10, 5)) for n in (1, 2, 3, 4)]
    other = [
        part(6, 0, [["A", "B"], ["1", "2"]], header_rows=1),
        part(7, 0, [["3", "4"]]),
    ]
    assert link_chains([*pages, *other]) == 2
    assert [(r or {}).get("part") for r in map(chain_of, pages)] == [1, 2, 3, 4]
    assert [(r or {}).get("parts") for r in map(chain_of, other)] == [2, 2]


def test_table_on_one_page_has_no_chain() -> None:
    one = first_part()
    assert link_chains([text(1, 0, "Intro"), one, text(1, 3, "Closing")]) == 0
    no_chain(one)


def test_blocks_stay_as_they_are() -> None:
    blocks = [
        text(1, 0, "Statement"),
        first_part(),
        furniture(1, 3, "page 1"),
        furniture(2, 0, "Account", "header"),
        second_part(order=1),
        text(2, 2, "Thanks"),
    ]
    before = copy.deepcopy(blocks)
    assert link_chains(blocks) == 1
    assert len(blocks) == len(before)
    for now, then in zip(blocks, before, strict=True):
        for block in (now, then):
            table = block["table"]
            if table is not None:  # the record and the copied names are all that may differ
                table.pop("chain", None)
                table["columns"] = []
        assert now == then


# Which tables continue each other


def test_two_tables_that_merely_follow_each_other() -> None:
    holdings = part(1, 1, [["Saham", "Lot", "Nilai", "Harga"], *data(1, 5)], header_rows=1)
    moved = part(2, 0, data(1, 5), left=300, col_width=40)
    link_chains([holdings, moved])
    no_chain(holdings, moved)


def test_two_unrelated_statement_tables_with_the_same_columns_but_other_header() -> None:
    a = part(1, 1, [HEADER, *data(1, 5)], header_rows=1)
    b = part(2, 0, [["Tgl", "Uraian", "Rekening", "Saldo"], *data(6, 5)], header_rows=1)
    link_chains([a, b])
    no_chain(a, b)


def test_paragraph_after_the_first_part_stops_the_link() -> None:
    one, two = first_part(), second_part()
    link_chains([one, text(1, 3, "A paragraph after the table."), two])
    no_chain(one, two)


def test_heading_above_the_second_part_stops_the_link() -> None:
    one, two = first_part(), second_part(order=1)
    heading = make_block(2, 0, "New section", kind="heading")
    link_chains([one, heading, two])
    no_chain(one, two)


def test_running_head_and_footnote_between_the_parts() -> None:
    one, two = first_part(), second_part(order=2)
    blocks = [
        one,
        footnote(1, 3, "1 A footnote."),
        furniture(1, 4, "page 1"),
        furniture(2, 0, "Account 123", "header"),
        footnote(2, 1, "2 Another one."),
        two,
    ]
    assert link_chains(blocks) == 1
    assert chain_of(two) is not None


def test_different_numbers_of_columns() -> None:
    one = first_part()
    five = part(2, 0, [[*row, "x"] for row in data(51, 3)])
    link_chains([one, five])
    no_chain(one, five)


def test_different_way_of_finding_the_table() -> None:
    one = first_part(source="rulings")
    two = second_part(source="geometry")
    link_chains([one, two])
    no_chain(one, two)
    ruled_a, ruled_b = first_part(source="rulings"), second_part(source="rulings")
    assert link_chains([ruled_a, ruled_b]) == 1


def test_page_in_between_stops_the_link() -> None:
    one, three = first_part(), second_part(page=3)
    link_chains([one, text(2, 0, "A page with words only."), three])
    no_chain(one, three)


def test_page_in_between_with_a_table_links_it_to_both_sides_only() -> None:
    one = part(1, 0, data(1, 5))
    middle = part(2, 0, data(6, 5))
    last = part(4, 0, data(11, 5))
    assert link_chains([one, middle, last]) == 1
    assert chain_of(one) is not None and chain_of(middle) is not None
    no_chain(last)


def test_two_tables_on_one_page_only_the_edge_ones_link() -> None:
    top = part(1, 0, [["A", "B"], ["1", "2"]], header_rows=1, top=100)
    bottom = part(1, 3, data(1, 4), top=400)
    upper = part(2, 0, data(5, 3), top=100)
    lower = part(2, 4, [["C", "D"], ["3", "4"]], header_rows=1, top=300)
    assert link_chains([top, bottom, upper, lower]) == 1
    no_chain(top, lower)
    assert chain_of(bottom) is not None and chain_of(upper) is not None


def test_two_tables_on_page_two_with_text_between_first_links() -> None:
    one = first_part()
    first = second_part(order=0)
    other = part(2, 2, data(60, 3), top=400)
    assert link_chains([one, first, text(2, 1, "x"), other]) == 1
    no_chain(other)


def test_column_overlap_has_a_floor() -> None:
    one = first_part()
    near = second_part(left=72 + 3)
    assert link_chains([one, near]) == 1
    far = second_part(left=72 + 80 * (1 - MIN_COLUMN_OVERLAP) + 5)
    other = first_part()
    link_chains([other, far])
    no_chain(other, far)


# Header rows of a continued table


def test_columns_are_compared_with_the_part_before() -> None:
    parts = [part(page, 0, data(page, 9)) for page in (1, 2, 3)]
    for shift, block in zip((0.0, 8.0, 16.0), parts, strict=True):  # 16 of 20 misses the head
        assert block["table"] is not None
        block["table"]["col_x"] = [[x + shift, x + shift + 20] for x in (50.0, 150.0, 250.0, 350.0)]
    assert link_chains(parts) == 1
    assert [(chain_of(b) or {}).get("parts") for b in parts] == [3, 3, 3]


def test_same_header_again_is_a_repeated_header() -> None:
    one = first_part()
    two = part(2, 0, [HEADER, *data(51, 6)], header_rows=1)
    assert link_chains([one, two]) == 1
    record = chain_of(two)
    assert record is not None
    assert record["repeated_header"] == 1
    assert record["part"] == 2
    two_table = two["table"]
    assert two_table is not None
    assert two_table["header_rows"] == 1
    assert two_table["rows"] == 7


def test_other_header_text_in_the_same_columns() -> None:
    one = first_part()
    two = part(2, 0, [["Tgl", "Uraian", "Rekening", "Saldo"], *data(51, 6)], header_rows=1)
    link_chains([one, two])
    no_chain(one, two)


def test_header_on_the_later_part_but_none_on_the_first() -> None:
    one = part(1, 0, data(1, 5))
    two = part(2, 0, [HEADER, *data(6, 3)], header_rows=1)
    link_chains([one, two])
    no_chain(one, two)


def test_more_header_rows_than_the_first_part() -> None:
    one = first_part()
    two = part(2, 0, [HEADER, ["", "", "", "(Rp)"], *data(51, 3)], header_rows=2)
    link_chains([one, two])
    no_chain(one, two)


def test_header_is_checked_against_the_first_part_of_the_chain() -> None:
    one = first_part()
    middle = part(2, 0, data(51, 5))
    other_header = part(3, 0, [["Tgl", "Uraian", "Rekening", "Saldo"], *data(56, 2)], header_rows=1)
    repeated = part(3, 0, [HEADER, *data(58, 2)], header_rows=1)
    assert link_chains([one, middle, other_header]) == 1
    assert chain_of(middle) is not None
    no_chain(other_header)
    assert link_chains([one, middle, repeated]) == 1
    assert (chain_of(repeated) or {}).get("repeated_header") == 1


# A caption can start a new table


def test_caption_of_a_new_table_stops_the_link() -> None:
    one = first_part()
    two = second_part(order=1)
    blocks = [
        caption(1, 0, "Table 3: Transfers", one, "3"),
        one,
        caption(2, 0, "Table 4: Other transfers", two, "4"),
        two,
    ]
    link_chains(blocks)
    no_chain(one, two)


def test_continued_caption_links() -> None:
    one = first_part()
    two = second_part(order=1)
    blocks = [
        caption(1, 0, "Table 3: Transfers", one, "3"),
        one,
        caption(2, 0, "Table 3 (continued)", two, "3"),
        two,
    ]
    assert link_chains(blocks) == 1


@pytest.mark.parametrize(
    "line",
    [
        "Table 4 (continued)",
        "Table 4 cont.",
        "Table 4 (cont'd)",
        "Table 4 (cont\u2019d)",
        "Tabel 4 (lanjutan)",
    ],
)
def test_words_for_continued_override_another_number(line: str) -> None:
    one = first_part()
    two = second_part(order=1)
    assert link_chains([one, caption(2, 0, line, two, "4"), two]) == 1


def test_discontinued_is_no_word_for_continued() -> None:
    one = first_part()
    two = second_part(order=1)
    link_chains([one, caption(2, 0, "Table 4: Discontinued products", two, "4"), two])
    no_chain(one, two)


def test_same_number_without_the_word_links() -> None:
    one = first_part()
    two = second_part(order=1)
    # the caption of page 1 follows its table; it stays skippable beside the table
    blocks = [
        one,
        caption(1, 3, "Table 3: Transfers", one, "3"),
        caption(2, 0, "Table 3", two, "3"),
        two,
    ]
    assert link_chains(blocks) == 1


def test_a_caption_with_a_number_but_no_caption_on_the_first_part() -> None:
    one = first_part()
    two = second_part(order=1)
    link_chains([one, caption(2, 0, "Table 3: Transfers", two, "3"), two])
    no_chain(one, two)


def test_caption_of_another_table_between_stops_the_link() -> None:
    one = first_part()
    two = second_part(order=1)
    stray = caption(2, 0, "Table 9: Elsewhere", None, "9")
    link_chains([one, stray, two])
    no_chain(one, two)


def test_caption_below_the_first_part_is_skippable() -> None:
    one = first_part()
    two = second_part()
    assert link_chains([one, caption(1, 3, "Table 3: Transfers", one, "3"), two]) == 1


# Column names and cut rows


def test_later_part_takes_the_column_names_of_the_first() -> None:
    one = first_part()
    two = second_part()
    two_table = two["table"]
    assert two_table is not None and two_table["columns"] == ["", "", "", ""]
    link_chains([one, two])
    assert two_table["columns"] == HEADER
    assert two_table["header_rows"] == 0
    assert two_table["rows"] == 6
    first_cell = two_table["cells"][0]
    assert first_cell["row"] == 0 and first_cell["text"] == data(51, 1)[0][0]
    third = part(3, 0, data(57, 2))
    link_chains([one, two, third])
    third_table = third["table"]
    assert third_table is not None and third_table["columns"] == HEADER


def test_first_part_without_header_rows_leaves_the_names_empty() -> None:
    one = part(1, 0, data(1, 5))
    two = part(2, 0, data(6, 5))
    assert link_chains([one, two]) == 1
    for block in (one, two):
        table = block["table"]
        assert table is not None
        assert table["columns"] == ["", "", "", ""]


@pytest.mark.parametrize(
    ("first_open", "second_open", "split"),
    [
        (["bottom"], ["top"], True),
        (["top", "bottom"], ["top", "bottom"], True),
        (["bottom"], [], False),
        ([], ["top"], False),
        (["top"], ["bottom"], False),
        ([], [], False),
    ],
)
def test_a_cut_row_needs_both_facing_edges_open(
    first_open: list[Edge], second_open: list[Edge], split: bool
) -> None:
    one = part(1, 0, data(1, 5), open_edges=first_open)
    two = part(2, 0, data(6, 3), open_edges=second_open)
    assert link_chains([one, two]) == 1
    first_record, second_record = chain_of(one), chain_of(two)
    assert first_record is not None and second_record is not None
    assert first_record["split_row"] is False
    assert second_record["split_row"] is split
    # the text of both halves stays where it is printed
    one_table, two_table = one["table"], two["table"]
    assert one_table is not None and two_table is not None
    assert one_table["rows"] == 5 and two_table["rows"] == 3


def test_break_between_two_rows_in_a_three_part_chain() -> None:
    a = part(1, 0, data(1, 5), open_edges=["bottom"])
    b = part(2, 0, data(6, 5), open_edges=["top"])
    c = part(3, 0, data(11, 5))
    assert link_chains([a, b, c]) == 1
    flags = [(chain_of(x) or {}).get("split_row") for x in (a, b, c)]
    assert flags == [False, True, False]


# Running twice


def snapshot(blocks: Sequence[Block]) -> list[object]:
    return copy.deepcopy([b["table"] for b in blocks])


def test_running_twice_gives_the_same_blocks_and_count() -> None:
    blocks = [
        text(1, 0, "Statement"),
        first_part(),
        furniture(1, 3, "page 1"),
        second_part(),
        part(3, 0, data(60, 2)),
        text(5, 0, "end"),
        part(6, 0, [["A", "B"], ["1", "2"]], header_rows=1),
    ]
    first = link_chains(blocks)
    state = snapshot(blocks)
    assert link_chains(blocks) == first == 1
    assert snapshot(blocks) == state


def test_running_twice_with_a_changed_input_drops_stale_links() -> None:
    one, two = first_part(), second_part()
    blocks = [one, two]
    assert link_chains(blocks) == 1
    blocks.insert(1, text(1, 3, "A paragraph appeared."))
    assert link_chains(blocks) == 0
    no_chain(one, two)
