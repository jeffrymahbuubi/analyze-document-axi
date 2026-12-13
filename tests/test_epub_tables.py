"""EPUB tables: the grid with spans, header rows, column names, text, small tables, captions."""

import pytest

from analyze_document_axi.contracts import (
    NO_FONT,
    Block,
    CaptionInfo,
    Locator,
    Table,
    column_keys,
)
from analyze_document_axi.epub.content import DocContext, DocResult, read_document
from analyze_document_axi.epub.tables import MAX_CELLS, MAX_SPAN, TableBuilder
from epub_helpers import xhtml

ROW_CD = "<tr><td>c</td><td>d</td></tr>"
SHA = "ab" * 32
HREF = "OEBPS/ch02.xhtml"


def read(body: str, label: str | None = None) -> DocResult:
    return read_document(xhtml(body), DocContext(SHA, 2, HREF, "/6/4", {}, {}), label)


def loc_of(block: Block) -> Locator:
    value = block.get("loc")
    assert value is not None
    return value


def caption_of(block: Block) -> CaptionInfo:
    value = block.get("caption")
    assert value is not None
    return value


def table_of(body: str) -> Table:
    table = next(b for b in read(body).blocks if b["kind"] == "table")["table"]
    assert table is not None
    return table


def cells(table: Table) -> list[tuple[int, int, int, str]]:
    return [(c["row"], c["col"], c["span"], c["text"]) for c in table["cells"]]


def rows(*lines: str, head: str = "") -> str:
    """`<table>` of rows; each line is the cells of one row, `|` between cells."""
    body = "".join(
        "<tr>" + "".join(f"<td>{c}</td>" for c in line.split("|")) + "</tr>" for line in lines
    )
    return f"<table>{head}{body}</table>"


SPANS = (
    "<table><thead><tr><th>Tool</th><th colspan='2'>Strength</th></tr></thead>"
    "<tbody><tr><td rowspan='2'>Beta</td><td>speed</td><td>size</td></tr>"
    "<tr><td>fast</td><td>small</td></tr></tbody></table>"
)


def test_spans_colspan_and_rowspan() -> None:
    table = table_of(SPANS)
    assert (table["rows"], table["cols"], table["header_rows"]) == (3, 3, 1)
    assert cells(table) == [
        (0, 0, 1, "Tool"),
        (0, 1, 2, "Strength"),
        (1, 0, 1, "Beta"),
        (1, 1, 1, "speed"),
        (1, 2, 1, "size"),
        (2, 1, 1, "fast"),
        (2, 2, 1, "small"),
    ]


def test_rowspan_cell_is_stored_in_its_first_row_only() -> None:
    table = table_of(SPANS)
    assert [c["row"] for c in table["cells"] if c["text"] == "Beta"] == [1]
    assert not [c for c in table["cells"] if c["row"] == 2 and c["col"] == 0]


def test_table_block_text_has_one_row_per_line_and_one_slot_per_column() -> None:
    block = next(b for b in read(SPANS).blocks if b["kind"] == "table")
    assert block["text"] == "Tool\tStrength\t\nBeta\tspeed\tsize\n\tfast\tsmall"
    assert block["lines"] == 3


def test_table_block_fields() -> None:
    result = read("<p>a</p>" + SPANS + "<p>b</p>", label="12")
    assert [b["kind"] for b in result.blocks] == ["text", "table", "text"]
    block = result.blocks[1]
    assert block["bbox"] == [] and block["font"] == NO_FONT
    assert loc_of(block) == {"href": HREF, "cfi": "/6/4!/4/4", "label": "12"}
    assert block["section"] is None and block["level"] is None and block["whitespace"] is None
    table = block["table"]
    assert table is not None
    assert table["source"] == "markup" and table["col_x"] == []
    assert all(c["bbox"] == [] for c in table["cells"])


def test_column_names_join_the_header_cells_over_each_column() -> None:
    table = table_of(SPANS)
    assert table["columns"] == ["Tool", "Strength", "Strength"]
    keys = column_keys(table)
    assert len(set(keys)) == 3 and all(keys)


def test_column_names_of_a_two_row_header() -> None:
    head = (
        "<thead><tr><th>Group</th><th>Group</th></tr><tr><th>Name</th><th>Value</th></tr></thead>"
    )
    table = table_of(rows("a|1", "b|2", head=head))
    assert table["header_rows"] == 2
    assert table["columns"] == ["Group Name", "Group Value"]
    assert len(set(column_keys(table))) == 2


def test_columns_without_a_header_have_empty_names_and_unique_keys() -> None:
    table = table_of(rows("a|b", "c|d"))
    assert table["header_rows"] == 0
    assert table["columns"] == ["", ""]
    assert column_keys(table) == ["c1", "c2"]


def test_header_rows_from_leading_th_rows_without_thead() -> None:
    body = "<table><tr><th>A</th><th>B</th></tr><tr><td>1</td><td>2</td></tr></table>"
    table = table_of(body)
    assert (table["header_rows"], table["columns"]) == (1, ["A", "B"])


def test_th_in_the_first_column_only_is_no_header_row() -> None:
    body = "<table><tr><th>r1</th><td>1</td></tr><tr><th>r2</th><td>2</td></tr></table>"
    assert table_of(body)["header_rows"] == 0


def test_a_table_of_th_cells_only_has_no_header_rows() -> None:
    assert (
        table_of("<table><tr><th>a</th><th>b</th></tr><tr><th>c</th><th>d</th></tr></table>")[
            "header_rows"
        ]
        == 0
    )


def test_thead_of_two_rows_gives_header_rows_two() -> None:
    head = "<thead><tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr></thead>"
    assert table_of(rows("1|2", head=head))["header_rows"] == 2


def test_tbody_tfoot_and_rows_outside_a_section_are_read() -> None:
    body = (
        "<table><tbody><tr><td>a</td><td>b</td></tr></tbody><tr><td>c</td><td>d</td></tr>"
        "<tfoot><tr><td>e</td><td>f</td></tr></tfoot></table>"
    )
    table = table_of(body)
    assert table["rows"] == 3
    assert [c["text"] for c in table["cells"]] == list("abcdef")


def test_rowspan_blocks_the_column_in_the_rows_below() -> None:
    body = (
        "<table><tr><td rowspan='3'>L</td><td>a</td></tr><tr><td>b</td></tr>"
        "<tr><td>c</td></tr><tr><td>x</td><td>d</td></tr></table>"
    )
    table = table_of(body)
    assert cells(table) == [
        (0, 0, 1, "L"),
        (0, 1, 1, "a"),
        (1, 1, 1, "b"),
        (2, 1, 1, "c"),
        (3, 0, 1, "x"),
        (3, 1, 1, "d"),
    ]
    assert table["cols"] == 2


def test_colspan_and_rowspan_together() -> None:
    body = (
        "<table><tr><td colspan='2' rowspan='2'>big</td><td>r</td></tr>"
        "<tr><td>s</td></tr><tr><td>1</td><td>2</td><td>3</td></tr></table>"
    )
    table = table_of(body)
    assert cells(table)[:3] == [(0, 0, 2, "big"), (0, 2, 1, "r"), (1, 2, 1, "s")]
    assert table["cols"] == 3


@pytest.mark.parametrize("value", ["0", "-2", "x", "", "1.5"])
def test_an_invalid_span_is_one(value: str) -> None:
    table = table_of(f"<table><tr><td colspan='{value}'>a</td><td>b</td></tr>{ROW_CD}</table>")
    assert [c["span"] for c in table["cells"]] == [1, 1, 1, 1]


def test_a_huge_span_is_clamped() -> None:
    table = table_of(
        "<table><tr><td colspan='99999'>a</td><td>b</td></tr><tr><td>c</td></tr></table>"
    )
    assert table["cells"][0]["span"] == MAX_SPAN
    assert table["cols"] == MAX_SPAN + 1


def test_cell_text_is_one_line_without_tabs() -> None:
    first = "<td>a\tb\n c<br/>d</td><td><p>one</p><p>two</p><ul><li>x</li></ul></td>"
    table = table_of(f"<table><tr>{first}</tr><tr><td> </td><td>z</td></tr></table>")
    assert [c["text"] for c in table["cells"]] == ["a b c d", "one two x", "", "z"]
    assert all("\t" not in c["text"] and "\n" not in c["text"] for c in table["cells"])


def test_cell_with_image_markup_and_links_keeps_visible_text() -> None:
    first = "<td><a href='x'>link</a> <img src='i.png' alt='icon'/> <b>b</b></td><td>2</td>"
    assert table_of(f"<table><tr>{first}</tr>{ROW_CD}</table>")["cells"][0]["text"] == "link icon b"


def test_hidden_content_in_a_cell_is_left_out() -> None:
    first = "<td>a<span hidden=''>X</span></td><td>b</td>"
    assert table_of(f"<table><tr>{first}</tr>{ROW_CD}</table>")["cells"][0]["text"] == "a"


def test_block_content_in_a_cell_is_flattened_with_spaces() -> None:
    first = "<td>pre<div>mid</div>post</td><td><h3>H</h3><p>p</p></td>"
    table = table_of(f"<table><tr>{first}</tr>{ROW_CD}</table>")
    assert [c["text"] for c in table["cells"][:2]] == ["pre mid post", "H p"]


def test_nested_table_is_cell_text() -> None:
    body = (
        "<table><tr><td>outer<table><tr><td>in1</td><td>in2</td></tr><tr><td>in3</td><td>in4</td></tr>"
        "</table></td><td>x</td></tr><tr><td>y</td><td>z</td></tr></table>"
    )
    result = read(body)
    assert [b["kind"] for b in result.blocks] == ["table"]
    table = result.blocks[0]["table"]
    assert table is not None
    assert (table["rows"], table["cols"]) == (2, 2)
    assert table["cells"][0]["text"] == "outer in1 in2 in3 in4"


def test_layout_table_with_one_cell_is_a_text_block() -> None:
    result = read("<table><tr><td>Just text in a layout</td></tr></table>")
    assert [(b["kind"], b["text"]) for b in result.blocks] == [("text", "Just text in a layout")]
    assert result.blocks[0]["table"] is None


@pytest.mark.parametrize(
    ("body", "expected"),
    [
        (rows("a|b|c"), ["a b c"]),
        (rows("a", "b", "c"), ["a", "b", "c"]),
        ("<table><tr><td>a</td><td></td></tr></table>", ["a"]),
        ("<table><tr><td> </td></tr></table>", []),
        ("<table></table><table><tr></tr></table>", []),
    ],
)
def test_a_table_under_2x2_is_text_blocks_one_per_row(body: str, expected: list[str]) -> None:
    result = read(body)
    assert [b["text"] for b in result.blocks] == expected
    assert {b["kind"] for b in result.blocks} <= {"text"}


def test_small_table_rows_take_the_row_cfi() -> None:
    result = read(rows("a", "b"))
    assert [loc_of(b)["cfi"] for b in result.blocks] == ["/6/4!/4/2/2", "/6/4!/4/2/4"]


def test_a_2x2_table_is_a_table_block() -> None:
    table = table_of(rows("a|b", "c|d"))
    assert (table["rows"], table["cols"]) == (2, 2)


def test_a_two_row_table_with_one_column_is_text() -> None:
    assert {b["kind"] for b in read(rows("a", "b")).blocks} == {"text"}


def test_too_many_cells_or_slots_fall_back_to_text_rows() -> None:
    wide = "<tr>" + "<td>x</td>" * 450 + "</tr>" + "<tr><td>y</td></tr>" * 450
    result = read(f"<table>{wide}</table>")
    assert {b["kind"] for b in result.blocks} == {"text"}
    assert len(result.blocks) == 451


def test_builder_cell_limit_falls_back_to_text_rows() -> None:
    builder = TableBuilder("/6/2!/4/2", None)
    for row in range(2):
        builder.start_row(f"/6/2!/4/2/{row}")
        for _ in range(MAX_CELLS // 2 + 1):
            builder.start_cell(header=False, colspan=None, rowspan=None)
            builder.add("x")
            builder.end_cell()
    built = builder.build()
    assert built.table is None and len(built.rows) == 2


def test_builder_cell_without_a_row_opens_one() -> None:
    builder = TableBuilder("/6/2!/4/2", None)
    builder.start_cell(header=False, colspan=None, rowspan=None)
    builder.add("a")
    builder.start_cell(header=False, colspan=None, rowspan=None)
    builder.add("b")
    built = builder.build()
    assert built.rows == [("/6/2!/4/2", "a b")]


def test_builder_text_outside_a_cell_is_ignored() -> None:
    builder = TableBuilder("/6/2!/4/2", None)
    builder.add("lost")
    assert not builder.in_cell
    assert builder.build().rows == []


def test_caption_block_comes_first_and_names_the_table() -> None:
    body = (
        "<table><caption>Table 2.1. Speeds</caption>"
        "<tr><th>a</th><th>b</th></tr><tr><td>1</td><td>2</td></tr></table>"
    )
    caption, table = read(body).blocks
    assert (caption["kind"], table["kind"]) == ("caption", "table")
    assert caption_of(caption) == {
        "type": "table",
        "name": "Table 2.1",
        "number": "2.1",
        "target": table["id"],
        "target_page": 2,
    }


def test_table_caption_without_a_label_has_an_empty_name() -> None:
    caption, table = read("<table><caption>Speeds</caption>" + rows("a|b", "c|d")[7:]).blocks
    assert caption_of(caption)["name"] == "" and caption_of(caption)["number"] == ""
    assert caption_of(caption)["type"] == "table"
    assert caption_of(caption)["target"] == table["id"]


def test_caption_of_a_small_table_names_no_table() -> None:
    result = read("<table><caption>Table 1. One</caption><tr><td>only</td></tr></table>")
    assert [b["kind"] for b in result.blocks] == ["caption", "text"]
    assert caption_of(result.blocks[0])["target"] is None


def test_two_tables_with_captions_link_separately() -> None:
    one = "<table><caption>Table 1. a</caption>" + rows("a|b", "c|d")[7:]
    two = "<table><caption>Table 2. b</caption>" + rows("e|f", "g|h")[7:]
    c1, t1, c2, t2 = read(one + two).blocks
    assert caption_of(c1)["target"] == t1["id"] and caption_of(c2)["target"] == t2["id"]


def test_caption_text_is_a_caption_block_with_no_tab() -> None:
    caption = read("<table><caption>Table 3.\tTabs</caption>" + rows("a|b", "c|d")[7:]).blocks[0]
    assert caption["text"] == "Table 3. Tabs"


def test_table_id_anchors_to_the_table_block() -> None:
    result = read('<p>a</p><table id="t1">' + rows("a|b", "c|d")[7:] + '<p id="z">b</p>')
    assert result.anchors == {"t1": 1, "z": 2}


def test_ids_inside_cells_anchor_to_the_table_block() -> None:
    result = read(
        "<table><tr><td id='c1'>a</td><td>b</td></tr><tr><td>c</td><td>d</td></tr></table>"
    )
    assert result.anchors == {"c1": 0}


def test_hidden_table_is_dropped_and_counted() -> None:
    result = read('<table hidden="">' + rows("a|b", "c|d")[7:] + "<p>after</p>")
    assert [b["text"] for b in result.blocks] == ["after"]
    assert result.hidden == 1


def test_text_after_a_table_is_a_new_block() -> None:
    result = read("<div>before" + rows("a|b", "c|d") + "after</div>")
    assert [b["kind"] for b in result.blocks] == ["text", "table", "text"]
    assert result.blocks[0]["text"] == "before" and result.blocks[2]["text"] == "after"


def test_table_in_a_list_item_and_section() -> None:
    result = read("<section><ul><li>item" + rows("a|b", "c|d") + "</li></ul></section>")
    assert [b["kind"] for b in result.blocks] == ["text", "table"]
    assert result.blocks[0]["text"] == "- item"


def test_unclosed_table_is_still_built() -> None:
    result = read("<table><tr><td>a</td><td>b</td></tr><tr><td>c</td><td>d</td>")
    assert [b["kind"] for b in result.blocks] == ["table"]


def test_two_reads_of_a_table_are_equal() -> None:
    first, second = read(SPANS), read(SPANS)
    assert first.blocks == second.blocks


def test_table_block_is_a_valid_block_for_the_stored_shape() -> None:
    block: Block = next(b for b in read(SPANS).blocks if b["kind"] == "table")
    table = block["table"]
    assert table is not None
    assert len(table["columns"]) == table["cols"] == 3
    assert all(
        0 <= c["col"] < table["cols"] and 0 <= c["row"] < table["rows"] for c in table["cells"]
    )
