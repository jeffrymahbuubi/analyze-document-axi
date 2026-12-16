"""`table` on a table that continues over page breaks: one part, the whole chain, the list.

Invented data only; the chain records are written by hand (`link`), as the chain rule would.
"""

from collections.abc import Sequence
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block, PageRecord, est_tokens
from helpers import make_block, make_job, make_table_block, run_cli

JOB = "0123456789abcdef"
HEAD = ("Item", "Place", "Count", "Note")


def _rows(prefix: str, count: int) -> list[tuple[str, ...]]:
    return [(f"{prefix}{n}", f"town {n}", str(n * 7), f"note {prefix}{n}") for n in range(count)]


def link(
    parts: Sequence[Block], *, split: Sequence[int] = (), repeated: dict[int, int] | None = None
) -> list[Block]:
    """Write the chain record on each part (0-based `split` positions, `repeated` header rows)."""
    ids = [b["id"] for b in parts]
    for n, block in enumerate(parts):
        assert block["table"] is not None
        block["table"]["chain"] = {
            "head": ids[0],
            "part": n + 1,
            "parts": len(parts),
            "before": ids[n - 1] if n > 0 else None,
            "after": ids[n + 1] if n + 1 < len(ids) else None,
            "split_row": n in split,
            "repeated_header": (repeated or {}).get(n, 0),
        }
    return list(parts)


def store(home: Path, blocks: list[Block], pages: int = 6) -> None:
    records: list[PageRecord] = [
        {"page": n, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 0}
        for n in range(1, pages + 1)
    ]
    for record in records:
        record["blocks"] = sum(1 for b in blocks if b["page"] == record["page"])
    make_job(home, pages=records, blocks=blocks)


def three_parts(home: Path) -> list[Block]:
    """Pages 4 to 6: 3, 12 and 5 rows of 4 columns; the second part starts with a cut row."""
    parts = link(
        [
            make_table_block(4, 0, [HEAD, *_rows("a", 2)], header_rows=1),
            make_table_block(5, 0, _rows("b", 12)),
            make_table_block(6, 0, _rows("c", 5)),
        ],
        split=[1],
    )
    store(home, [make_block(4, 1, "Closing words"), *parts])
    return parts


def chain_of(block: Block) -> Any:
    """The chain record of a part, to damage it by hand."""
    assert block["table"] is not None
    return block["table"]["chain"]  # type: ignore[typeddict-item]


def cells_of(block: Block) -> list[tuple[int, int, str]]:
    assert block["table"] is not None
    return [(c["row"] + 1, c["col"] + 1, c["text"]) for c in block["table"]["cells"]]


def help_of(data: Any) -> list[str]:
    return [str(line) for line in data["help"]]


# --- one part ------------------------------------------------------------------------------------


def test_middle_part_names_its_chain(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    parts = three_parts(home)
    code, data = run_cli(["table", JOB, parts[1]["id"]], capsys)
    assert code == 0
    assert list(data) == [
        "job", "file", "table", "page", "label", "bbox", "size", "header_rows", "columns",
        "part", "head", "before", "after", "split_row", "source",
        "count", "truncated", "cells", "help",
    ]  # fmt: skip
    assert data["part"] == "2 of 3"
    assert data["head"] == parts[0]["id"]
    assert (data["before"], data["after"]) == (parts[0]["id"], parts[2]["id"])
    assert data["split_row"] is True
    assert data["size"] == "12x4" and data["count"] == "12 of 12 total"
    assert [(c["row"], c["col"], c["text"]) for c in data["cells"]] == cells_of(parts[1])
    assert all("part" not in c for c in data["cells"])
    lines = help_of(data)
    assert (
        f"Run `analyze-document-axi table {JOB} {parts[1]['id']} --chain` to read all 3 parts"
        in (lines[0])
    )
    assert len(lines) <= 4


def test_first_part_has_no_before_and_no_split_row(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = link(
        [
            make_table_block(1, 0, [HEAD, *_rows("a", 3)], header_rows=1),
            make_table_block(2, 0, _rows("b", 2)),
        ]
    )
    store(home, parts)
    _, data = run_cli(["table", JOB, parts[0]["id"]], capsys)
    assert data["part"] == "1 of 2" and data["head"] == parts[0]["id"]
    assert data["after"] == parts[1]["id"]
    assert "before" not in data and "split_row" not in data


def test_last_part_has_no_after(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    parts = three_parts(home)
    _, data = run_cli(["table", JOB, parts[2]["id"]], capsys)
    assert data["part"] == "3 of 3" and data["before"] == parts[1]["id"]
    assert "after" not in data and "split_row" not in data


def test_a_cited_cell_of_a_later_part_resolves_as_before(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = three_parts(home)
    _, data = run_cli(["table", JOB, parts[2]["id"]], capsys)  # cited as [p6 <id> r3c2]
    cell = next(c for c in data["cells"] if (c["row"], c["col"]) == (3, 2))
    assert cell["text"] == "town 2"


def test_a_table_without_a_chain_shows_no_chain_field(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    block = make_table_block(1, 0, [HEAD, *_rows("a", 3)], header_rows=1)
    store(home, [block])
    _, data = run_cli(["table", JOB, block["id"]], capsys)
    assert not {"part", "head", "before", "after", "split_row"} & set(data)
    assert not any("--chain" in line for line in help_of(data))
    assert help_of(data) == [
        f"Run `analyze-document-axi page {JOB} --page 1` to read its page",
        f"Run `analyze-document-axi table {JOB}` to list the tables",
    ]


def test_a_cut_output_keeps_four_help_lines_at_most(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = three_parts(home)
    _, data = run_cli(["table", JOB, parts[1]["id"], "--max-tokens", "500"], capsys)
    assert data["truncated"] is True
    lines = help_of(data)
    assert len(lines) == 4 and "--cursor" in lines[0] and "--chain`" in lines[1]


# --- the list ------------------------------------------------------------------------------------


def test_list_adds_the_part_column_when_a_chain_exists(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    chain = link([make_table_block(1, 0, _rows("a", 3)), make_table_block(2, 0, _rows("b", 3))])
    other = make_table_block(3, 0, _rows("z", 3))
    store(home, [*chain, other])
    _, data = run_cli(["table", JOB], capsys)
    assert list(data["tables"][0]) == ["id", "page", "rows", "cols", "part", "columns"]
    assert [t["part"] for t in data["tables"]] == ["1/2", "2/2", ""]


def test_list_of_a_job_without_chains_is_as_before(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    store(home, [make_table_block(1, 0, _rows("a", 3)), make_table_block(2, 0, _rows("b", 3))])
    _, data = run_cli(["table", JOB], capsys)
    assert all(list(t) == ["id", "page", "rows", "cols", "columns"] for t in data["tables"])


# --- the chain view ------------------------------------------------------------------------------


def test_chain_of_three_parts_from_the_third_part(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = three_parts(home)
    code, data = run_cli(["table", JOB, parts[2]["id"], "--chain"], capsys)
    assert code == 0
    assert list(data) == [
        "job", "file", "table", "pages", "parts", "size", "header_rows", "columns",
        "source", "count", "truncated", "cells", "help",
    ]  # fmt: skip
    assert data["table"] == parts[0]["id"] and data["pages"] == "4-6"
    assert data["size"] == "20x4" and data["count"] == "20 of 20 total"
    assert data["truncated"] is False and "next" not in data
    assert data["header_rows"] == 1 and data["columns"] == list(HEAD)
    assert data["parts"] == [
        {
            "part": n + 1,
            "id": parts[n]["id"],
            "page": 4 + n,
            "label": None,
            "rows": rows,
            "header_rows": header,
            "split_row": split,
        }
        for n, (rows, header, split) in enumerate([(3, 1, False), (12, 0, True), (5, 0, False)])
    ]
    expected = [(n + 1, *cell) for n, part in enumerate(parts) for cell in cells_of(part)]
    shown = [(c["part"], c["row"], c["col"], c["text"]) for c in data["cells"]]
    assert shown == expected
    assert all("bbox" in c and "span" in c for c in data["cells"])
    assert len(help_of(data)) <= 4


def test_chain_view_is_the_same_from_every_part(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = three_parts(home)
    views = [run_cli(["table", JOB, p["id"], "--chain"], capsys)[1] for p in parts]
    assert views[0] == views[1] == views[2]


def test_a_cell_is_cited_from_the_part_row_and_id(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = three_parts(home)
    _, data = run_cli(["table", JOB, parts[0]["id"], "--chain"], capsys)
    cell = next(c for c in data["cells"] if (c["part"], c["row"], c["col"]) == (2, 3, 2))
    second = data["parts"][cell["part"] - 1]
    assert (second["page"], second["id"], cell["text"]) == (5, parts[1]["id"], "town 2")


def test_chain_of_a_table_without_a_chain_is_one_part(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    block = make_table_block(2, 0, [HEAD, *_rows("a", 3)], header_rows=1)
    store(home, [block])
    _, data = run_cli(["table", JOB, block["id"], "--chain"], capsys)
    assert data["table"] == block["id"] and data["pages"] == "2"
    assert len(data["parts"]) == 1 and data["parts"][0]["split_row"] is False
    assert data["size"] == "4x4" and data["count"] == "4 of 4 total"
    assert {c["part"] for c in data["cells"]} == {1}


def test_chain_view_names_the_caption_of_the_first_part(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = link([make_table_block(2, 1, _rows("a", 3)), make_table_block(3, 0, _rows("b", 3))])
    caption = make_block(2, 0, "Table 3: Towns", kind="caption")
    caption["caption"] = {
        "type": "table",
        "name": "Table 3",
        "number": "3",
        "target": parts[0]["id"],
        "target_page": 2,
    }
    store(home, [caption, *parts])
    _, data = run_cli(["table", JOB, parts[1]["id"], "--chain"], capsys)
    assert (data["name"], data["caption"]) == ("Table 3", caption["id"])
    assert list(data)[list(data).index("columns") + 1 :][:2] == ["name", "caption"]


# --- budget and cursor ---------------------------------------------------------------------------


def _follow(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[list[Any], list[Any]]:
    """Run `argv`, then the cursors of `next`, until the output is whole; (documents, cells)."""
    budget = int(argv[argv.index("--max-tokens") + 1])
    docs: list[Any] = []
    cursor: str | None = None
    while True:
        code, data = run_cli(argv + (["--cursor", cursor] if cursor else []), capsys)
        assert code == 0
        docs.append(data)
        assert len(help_of(data)) <= 4
        if not data["truncated"]:
            break
        cursor = data["next"]
        assert any(f"--cursor {cursor}" in line for line in help_of(data))
        assert len(docs) < 500
    assert budget > 0
    return docs, [c for d in docs for c in d["cells"]]


@pytest.mark.parametrize("budget", [500, 600, 700])
def test_chain_is_capped_and_every_cell_comes_once(
    budget: int, home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = three_parts(home)
    docs, cells = _follow(
        ["table", JOB, parts[1]["id"], "--chain", "--max-tokens", str(budget)], capsys
    )
    assert len(docs) > 1
    shown = [(c["part"], c["row"], c["col"], c["text"]) for c in cells]
    assert shown == [(n + 1, *cell) for n, p in enumerate(parts) for cell in cells_of(p)]
    for doc in docs:
        assert doc["count"].endswith(" of 20 total")


def test_every_output_fits_the_budget(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    parts = three_parts(home)
    argv = ["table", JOB, parts[0]["id"], "--chain", "--max-tokens", "500"]
    cursor: str | None = None
    for _ in range(100):
        assert cli.run(argv + (["--cursor", cursor] if cursor else [])) == 0
        out = capsys.readouterr().out
        assert est_tokens(out) <= 500
        data = toon_format.loads(out.strip())
        if not data["truncated"]:
            return
        cursor = data["next"]
    raise AssertionError("the cursors never ended")


def test_a_budget_that_cuts_inside_a_part_continues_in_that_part(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = three_parts(home)  # block indexes: text 0, parts 1, 2, 3
    docs, _ = _follow(["table", JOB, parts[0]["id"], "--chain", "--max-tokens", "500"], capsys)
    cursors = [d["next"] for d in docs if d["truncated"]]
    assert any(c.startswith("c2.") and c != "c2.0" for c in cursors)  # cut inside the second part
    assert all(c.split(".")[0] in {"c1", "c2", "c3"} for c in cursors)


def test_cursor_into_a_later_part_starts_at_that_row(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = three_parts(home)  # block indexes: text 0, parts 1, 2, 3
    _, data = run_cli(["table", JOB, parts[0]["id"], "--chain", "--cursor", "c2.5"], capsys)
    assert data["count"] == "12 of 20 total"
    first = data["cells"][0]
    assert (first["part"], first["row"]) == (2, 6)
    assert data["truncated"] is False


def test_cursor_outside_the_chain_is_a_usage_error(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = three_parts(home)
    code, data = run_cli(["table", JOB, parts[0]["id"], "--chain", "--cursor", "c0.0"], capsys)
    assert code == 2 and "error" in data
    code, _ = run_cli(["table", JOB, parts[0]["id"], "--chain", "--cursor", "c1.99"], capsys)
    assert code == 2
    code, _ = run_cli(["table", JOB, parts[0]["id"], "--chain", "--cursor", "c9.0"], capsys)
    assert code == 2


def test_chain_without_a_block_id_is_a_usage_error(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    three_parts(home)
    code, data = run_cli(["table", JOB, "--chain"], capsys)
    assert code == 2
    assert any(f"table {JOB}`" in line for line in help_of(data))


def test_chain_with_limit_or_offset_is_a_usage_error(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = three_parts(home)
    assert run_cli(["table", JOB, parts[0]["id"], "--chain", "--limit", "2"], capsys)[0] == 2
    assert run_cli(["table", JOB, parts[0]["id"], "--chain", "--offset", "1"], capsys)[0] == 2


# --- damaged chains ------------------------------------------------------------------------------


def test_a_neighbour_that_does_not_exist_ends_the_walk(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = three_parts(home)
    chain_of(parts[1])["after"] = "feedfacefeedface"
    store(home, [make_block(4, 1, "Closing words"), *parts])
    code, data = run_cli(["table", JOB, parts[1]["id"], "--chain"], capsys)
    assert code == 0
    assert [p["id"] for p in data["parts"]] == [parts[0]["id"], parts[1]["id"]]
    assert data["size"] == "15x4"
    assert run_cli(["table", JOB, parts[1]["id"]], capsys)[0] == 0


def test_a_loop_does_not_hang(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    parts = three_parts(home)
    chain_of(parts[2])["after"] = parts[0]["id"]
    chain_of(parts[0])["before"] = parts[2]["id"]
    store(home, [make_block(4, 1, "Closing words"), *parts])
    code, data = run_cli(["table", JOB, parts[1]["id"], "--chain"], capsys)
    assert code == 0
    ids = [p["id"] for p in data["parts"]]
    assert sorted(ids) == sorted(p["id"] for p in parts) and len(set(ids)) == 3
    assert run_cli(["table", JOB, parts[0]["id"]], capsys)[0] == 0


def test_a_neighbour_that_is_no_table_ends_the_walk(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    parts = three_parts(home)
    text = make_block(4, 1, "Closing words")
    chain_of(parts[0])["after"] = text["id"]
    store(home, [text, *parts])
    code, data = run_cli(["table", JOB, parts[0]["id"], "--chain"], capsys)
    assert code == 0 and len(data["parts"]) == 1
