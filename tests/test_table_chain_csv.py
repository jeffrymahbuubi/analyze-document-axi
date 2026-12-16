"""A chain as rows and as one CSV file: `table_chain`, `grid_csv` and `table --csv --chain`."""

import csv
from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi.contracts import Block, Table
from analyze_document_axi.table_chain import chain_fields, chain_parts, logical_rows
from analyze_document_axi.table_csv import csv_bytes, grid_csv, table_grid
from helpers import make_block, make_table_block, run_cli
from test_cmd_table_chain import JOB, chain_of, help_of, link, store

HEAD = ("Name", "Note", "Speed")
CUT_FIRST = [HEAD, ("Alpha", "Runs on a laptop", "Slow")]
CUT_SECOND = [("", "and offline", ""), ("Beta", "Fast", "Quick"), ("Gamma", "Runs", "Medium")]


def _table(block: Block) -> Table:
    assert block["table"] is not None
    return block["table"]


def _read(path: Path) -> list[list[str]]:
    with path.open(encoding="utf-8", newline="") as handle:
        return list(csv.reader(handle))


# --- chain_parts ---------------------------------------------------------------------------------


def test_a_block_without_a_chain_is_its_own_part() -> None:
    text = make_block(1, 0, "Intro")
    block = make_table_block(1, 1, CUT_FIRST)
    parts = chain_parts([text, block], block)
    assert [(p.index, p.block["id"]) for p in parts] == [(1, block["id"])]
    assert parts[0].table is block["table"]


def test_the_parts_come_in_order_from_any_part() -> None:
    blocks = [
        make_block(1, 0, "Intro"),
        *link([make_table_block(n, 0, CUT_FIRST) for n in (1, 2, 3)]),
    ]
    tables = blocks[1:]
    for start in tables:
        assert [(p.index, p.block["id"]) for p in chain_parts(blocks, start)] == [
            (n + 1, b["id"]) for n, b in enumerate(tables)
        ]


def test_a_missing_neighbour_ends_the_walk_on_that_side() -> None:
    blocks = link([make_table_block(n, 0, CUT_FIRST) for n in (1, 2, 3)])
    chain_of(blocks[1])["before"] = "feedfacefeedface"
    assert [p.block["id"] for p in chain_parts(blocks, blocks[1])] == [
        blocks[1]["id"],
        blocks[2]["id"],
    ]


def test_a_neighbour_that_is_a_text_block_ends_the_walk() -> None:
    text = make_block(1, 0, "Intro")
    block = link([make_table_block(2, 0, CUT_FIRST), make_table_block(3, 0, CUT_FIRST)])
    chain_of(block[0])["before"] = text["id"]
    assert len(chain_parts([text, *block], block[0])) == 2


def test_a_loop_visits_each_part_once() -> None:
    blocks = link([make_table_block(n, 0, CUT_FIRST) for n in (1, 2, 3)])
    chain_of(blocks[2])["after"] = blocks[0]["id"]
    chain_of(blocks[0])["before"] = blocks[2]["id"]
    for start in blocks:
        ids = [p.block["id"] for p in chain_parts(blocks, start)]
        assert sorted(ids) == sorted(b["id"] for b in blocks)


def test_a_link_to_itself_does_not_hang() -> None:
    block = link([make_table_block(1, 0, CUT_FIRST)])[0]
    chain_of(block)["after"] = block["id"]
    assert len(chain_parts([block], block)) == 1


def test_a_block_that_is_not_in_the_job_is_an_error() -> None:
    with pytest.raises(ValueError):
        chain_parts([], make_table_block(1, 0, CUT_FIRST))


def test_chain_fields_of_a_part() -> None:
    blocks = link([make_table_block(n, 0, CUT_FIRST) for n in (1, 2, 3)], split=[2])
    assert chain_fields(_table(make_table_block(1, 0, CUT_FIRST))) == {}
    assert list(chain_fields(_table(blocks[2]))) == ["part", "head", "before", "split_row"]
    assert list(chain_fields(_table(blocks[1]))) == ["part", "head", "before", "after"]


# --- logical_rows --------------------------------------------------------------------------------


def _tables(*parts: list[Any], **kw: Any) -> list[Table]:
    return [
        _table(b) for b in link([make_table_block(n + 1, 0, p) for n, p in enumerate(parts)], **kw)
    ]


def test_a_cut_row_is_joined_column_by_column() -> None:
    grid, joined, dropped = logical_rows(_tables(CUT_FIRST, CUT_SECOND, split=[1]))
    assert (joined, dropped) == (1, 0)
    assert grid == [
        list(HEAD),
        ["Alpha", "Runs on a laptop and offline", "Slow"],
        ["Beta", "Fast", "Quick"],
        ["Gamma", "Runs", "Medium"],
    ]


def test_both_halves_with_text_in_a_column_are_joined_by_one_space() -> None:
    tables = _tables([("a", "b long")], [("c", "")], split=[1])
    assert logical_rows(tables)[0] == [["a c", "b long"]]


def test_a_repeated_header_is_dropped_from_later_parts() -> None:
    rows = [("n" + str(i), "x", "y") for i in range(3)]
    tables = _tables([HEAD, *rows], [HEAD, *rows], [HEAD, *rows], repeated={1: 1, 2: 1})
    grid, joined, dropped = logical_rows(tables)
    assert (len(grid), joined, dropped) == (10, 0, 2)
    assert grid.count(list(HEAD)) == 1 and grid[0] == list(HEAD)


def test_header_rows_drop_before_the_cut_row_is_joined() -> None:
    tables = _tables(
        [HEAD, ("A", "b", "c")], [HEAD, ("", "d", ""), ("B", "e", "f")], split=[1], repeated={1: 1}
    )
    grid, joined, dropped = logical_rows(tables)
    assert grid == [list(HEAD), ["A", "b d", "c"], ["B", "e", "f"]]
    assert (joined, dropped) == (1, 1)


def test_without_chain_records_the_tables_are_stacked() -> None:
    tables = [_table(make_table_block(1, 0, CUT_FIRST)), _table(make_table_block(2, 0, CUT_SECOND))]
    grid, joined, dropped = logical_rows(tables)
    assert grid == [*map(list, CUT_FIRST), *map(list, CUT_SECOND)] and (joined, dropped) == (0, 0)


def test_one_table_and_no_table() -> None:
    table = _table(make_table_block(1, 0, CUT_FIRST))
    assert logical_rows([table]) == (table_grid(table), 0, 0)
    assert logical_rows([]) == ([], 0, 0)


def test_a_split_row_on_a_part_without_rows_does_not_fail() -> None:
    tables = _tables(CUT_FIRST, [("", "", "")], split=[1])
    assert logical_rows(tables)[0][-1] == ["Alpha", "Runs on a laptop", "Slow"]


# --- grid_csv ------------------------------------------------------------------------------------


def test_csv_bytes_keeps_its_bytes() -> None:
    rows = [("a", "=1+1", "-1.250,00"), ("b,c", 'say "hi"', "")]
    table = _table(make_table_block(1, 0, rows))
    expected = 'a,\'=1+1,"-1.250,00"\r\n' + '"b,c","say ""hi""",\r\n'
    assert csv_bytes(table) == (expected.encode(), 1)
    assert csv_bytes(table, guard=False)[1] == 0


def test_csv_bytes_is_grid_csv_of_the_grid() -> None:
    table = _table(make_table_block(1, 0, [HEAD, ("@x", "é", "")]))
    assert csv_bytes(table) == grid_csv(table_grid(table))
    assert grid_csv([]) == (b"", 0)


# --- the command ---------------------------------------------------------------------------------


def _chain_job(home: Path, first: list[Any], second: list[Any], **kw: Any) -> list[Block]:
    parts = link(
        [
            make_table_block(1, 0, first, header_rows=1),
            make_table_block(2, 0, second, header_rows=kw.pop("second_header", 0)),
        ],
        **kw,
    )
    store(home, parts, pages=2)
    return parts


def test_cut_rows_are_joined_in_the_file(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = _chain_job(home, CUT_FIRST, CUT_SECOND, split=[1])
    target = tmp_path / "t.csv"
    code, data = run_cli(["table", JOB, parts[1]["id"], "--csv", str(target), "--chain"], capsys)
    assert code == 0
    assert _read(target) == [
        list(HEAD),
        ["Alpha", "Runs on a laptop and offline", "Slow"],
        ["Beta", "Fast", "Quick"],
        ["Gamma", "Runs", "Medium"],
    ]
    assert (data["parts"], data["joined_rows"], data["dropped_header_rows"]) == (2, 1, 0)
    assert (data["records"], data["fields"], data["size"]) == (4, 12, "4x3")
    assert data["table"] == parts[0]["id"] and data["status"] == "written"
    assert list(data) == [
        "job", "file", "table", "page", "label", "bbox", "size", "header_rows", "columns",
        "csv", "status", "records", "fields", "parts", "joined_rows", "dropped_header_rows",
        "guarded", "source", "help",
    ]  # fmt: skip
    assert len(help_of(data)) <= 4


def test_a_repeated_header_row_is_left_out(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = [("n" + str(i), "x", "y") for i in range(50)]
    parts = _chain_job(home, [HEAD, *body], [HEAD, *body[:6]], second_header=1, repeated={1: 1})
    target = tmp_path / "t.csv"
    _, data = run_cli(["table", JOB, parts[0]["id"], "--csv", str(target), "--chain"], capsys)
    records = _read(target)
    assert len(records) == 57 and data["records"] == 57
    assert records.count(list(HEAD)) == 1
    assert (data["joined_rows"], data["dropped_header_rows"]) == (0, 1)


def test_without_chain_the_file_holds_the_named_part_only(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = _chain_job(home, CUT_FIRST, CUT_SECOND, split=[1])
    target = tmp_path / "p.csv"
    _, data = run_cli(["table", JOB, parts[1]["id"], "--csv", str(target)], capsys)
    assert _read(target) == [list(r) for r in CUT_SECOND]
    assert not {"parts", "joined_rows", "dropped_header_rows"} & set(data)
    assert data["records"] == 3 and data["table"] == parts[1]["id"]
    lines = help_of(data)
    assert len(lines) == 3 and "--chain` to read all 2 parts" in lines[0]
    assert not any(line.endswith("to list the tables") for line in lines)


def test_the_chain_help_line_and_four_lines_with_a_guarded_cell(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = _chain_job(home, [HEAD, ("=x", "b", "c")], [("d", "e", "f")])
    target = tmp_path / "g.csv"
    _, data = run_cli(["table", JOB, parts[0]["id"], "--csv", str(target)], capsys)
    lines = help_of(data)
    assert len(lines) == 4 and "--raw" in lines[0] and "--chain` to read all 2 parts" in lines[1]
    _, both = run_cli(["table", JOB, parts[0]["id"], "--csv", str(target), "--chain"], capsys)
    lines = help_of(both)
    assert len(lines) == 4 and "--raw --chain" in lines[0] and both["guarded"] == 1
    assert lines[-1].endswith(f"table {JOB}` to list the tables")
    assert _read(target)[1][0] == "'=x"


def test_chain_csv_of_a_table_without_a_chain(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    block = make_table_block(1, 0, CUT_FIRST, header_rows=1)
    store(home, [block], pages=1)
    target = tmp_path / "s.csv"
    _, data = run_cli(["table", JOB, block["id"], "--csv", str(target), "--chain"], capsys)
    assert _read(target) == [list(r) for r in CUT_FIRST]
    assert (data["parts"], data["joined_rows"], data["dropped_header_rows"]) == (1, 0, 0)
    assert data["size"] == "2x3" and data["records"] == 2


def test_the_csv_of_a_table_without_a_chain_is_as_before(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    block = make_table_block(1, 0, CUT_FIRST, header_rows=1)
    store(home, [block], pages=1)
    _, data = run_cli(["table", JOB, block["id"], "--csv", str(tmp_path / "s.csv")], capsys)
    assert list(data) == [
        "job", "file", "table", "page", "label", "bbox", "size", "header_rows", "columns",
        "csv", "status", "records", "fields", "guarded", "source", "help",
    ]  # fmt: skip
    assert len(help_of(data)) == 3 and help_of(data)[-1].endswith("to list the tables")
