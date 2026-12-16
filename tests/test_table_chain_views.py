"""Chain parts in `page`, `section` and the pack (U4 of `link-tables-across-pages`).

Covers "Chain parts in page, section and list outputs" (page and section) and "Chain notes in
parts". Blocks are built by hand with `make_table_block` plus a `chain` record; all data is
invented.
"""

import re
from pathlib import Path
from typing import cast

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block, PageRecord, Section, TableChain, est_tokens
from analyze_document_axi.pack.parts import plan_parts
from analyze_document_axi.pack.render import CITATION, render_block
from analyze_document_axi.view import Fit, Shown, make_entry, table_entries
from helpers import make_block, make_job, make_table_block, run_cli

JOB = "0123456789abcdef"
DATA_ROW = re.compile(r"\| r\d+ \|")
SPLIT_NOTE = "r1 continues the last row of the part before"


def _rows(first: int, count: int) -> list[tuple[str, str, str]]:
    return [
        (f"2026-12-{n:02d}", f"Setoran contoh {n}", f"{n * 125},00")
        for n in range(first, first + count)
    ]


def _chain(blocks: list[Block], *, split: tuple[bool, ...] | None = None) -> list[Block]:
    """Link the table blocks in order, as `link_chains` would; `split[i]` is part i's flag."""
    head = blocks[0]["id"]
    flags = split or (False,) * len(blocks)
    for i, block in enumerate(blocks):
        table = block["table"]
        assert table is not None
        record: TableChain = {
            "head": head,
            "part": i + 1,
            "parts": len(blocks),
            "before": blocks[i - 1]["id"] if i > 0 else None,
            "after": blocks[i + 1]["id"] if i + 1 < len(blocks) else None,
            "split_row": flags[i],
            "repeated_header": 0,
        }
        table["chain"] = record
    return blocks


def _three_parts() -> list[Block]:
    header = [("Tanggal", "Uraian", "Jumlah")]
    parts = [
        make_table_block(1, 0, [*header, *_rows(1, 4)], header_rows=1),
        make_table_block(2, 0, _rows(5, 12)),
        make_table_block(3, 0, _rows(17, 3)),
    ]
    later = ["Tanggal", "Uraian", "Jumlah"]
    for block in parts[1:]:
        assert block["table"] is not None
        block["table"]["columns"] = list(later)
    return _chain(parts, split=(False, True, False))


def _plain() -> Block:
    return make_table_block(1, 0, [("Name", "Qty"), ("a", "1"), ("b", "2")], header_rows=1)


def _fit(block: Block) -> Fit:
    entry = make_entry(0, block)
    return Fit(shown=[Shown(entry=entry, first=0, last=len(entry.lines))], view_size=1, next=None)


def _pages(blocks: list[Block]) -> list[PageRecord]:
    return [
        {
            "page": n,
            "label": str(n),
            "width": 595,
            "height": 842,
            "rotation": 0,
            "blocks": sum(1 for b in blocks if b["page"] == n),
        }
        for n in range(1, max(b["page"] for b in blocks) + 1)
    ]


def _job(home: Path, blocks: list[Block], sections: list[Section] | None = None) -> None:
    make_job(
        home,
        pages=_pages(blocks),
        blocks=blocks,
        sections=sections or [],
        toc_source="bookmarks" if sections else "none",
    )


def _section(end: int) -> Section:
    return {
        "id": "s1",
        "level": 1,
        "title": "Mutasi",
        "parent": None,
        "page": 1,
        "label": "1",
        "source": "bookmark",
        "anchor": "matched",
        "start": 0,
        "end": end,
    }


# --- view.py: table_entries ----------------------------------------------------------------------


def test_entry_of_a_later_part_holds_part_and_head_after_rows_shown() -> None:
    blocks = _three_parts()
    (entry,) = table_entries(_fit(blocks[1]))
    assert list(entry) == ["id", "size", "header_rows", "rows_shown", "part", "head", "rows"]
    assert entry["part"] == "2 of 3"
    assert entry["head"] == blocks[0]["id"]
    assert entry["id"] == blocks[1]["id"]
    assert len(entry["rows"]) == 12


def test_entry_of_the_first_part_names_itself_as_head() -> None:
    blocks = _three_parts()
    (entry,) = table_entries(_fit(blocks[0]))
    assert entry["part"] == "1 of 3"
    assert entry["head"] == blocks[0]["id"]


def test_entry_without_a_chain_is_as_before() -> None:
    (entry,) = table_entries(_fit(_plain()))
    assert list(entry) == ["id", "size", "header_rows", "rows_shown", "rows"]


def test_page_shows_the_second_part(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _three_parts()
    _job(home, blocks)
    code, doc = run_cli(["page", JOB, "--page", "2"], capsys)
    assert code == 0
    (entry,) = doc["tables"]
    assert list(entry) == ["id", "size", "header_rows", "rows_shown", "part", "head", "rows"]
    assert entry["part"] == "2 of 3"
    assert entry["head"] == blocks[0]["id"]
    assert doc["blocks"][0]["text"] == "table 12x3, see tables"


def test_section_shows_every_part_with_its_place(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _three_parts()
    _job(home, blocks, [_section(len(blocks))])
    code, doc = run_cli(["section", JOB, "s1"], capsys)
    assert code == 0
    assert [e["part"] for e in doc["tables"]] == ["1 of 3", "2 of 3", "3 of 3"]
    assert {e["head"] for e in doc["tables"]} == {blocks[0]["id"]}


def test_job_without_a_chain_has_neither_field(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, [_plain()])
    _, doc = run_cli(["page", JOB, "--page", "1"], capsys)
    assert all("part" not in e and "head" not in e for e in doc["tables"])


@pytest.mark.parametrize("budget", [500, 700, 1500])
def test_page_budget_holds_with_chain_fields(
    home: Path, capsys: pytest.CaptureFixture[str], budget: int
) -> None:
    blocks = _long_chain()
    _job(home, blocks)
    code = cli.run(["page", JOB, "--page", "2", "--max-tokens", str(budget)])
    out = capsys.readouterr().out
    doc = toon_format.loads(out.strip())
    assert code == 0
    assert doc["truncated"] is True
    (entry,) = doc["tables"]
    assert entry["part"] == "2 of 3"
    assert entry["head"] == blocks[0]["id"]
    assert entry["rows_shown"].startswith("1-")
    assert est_tokens(out) <= budget


# --- pack/render.py ------------------------------------------------------------------------------


def _citation_line(block: Block, first: int = 0, last: int | None = None) -> str:
    return render_block(block, first, last).split("\n")[0]


def test_second_part_notes() -> None:
    blocks = _three_parts()
    line = _citation_line(blocks[1])
    assert line == (
        f"[p2 {blocks[1]['id']}] table 12x3, 0 header rows; "
        f"part 2 of 3 of table {blocks[0]['id']}; {SPLIT_NOTE}"
    )
    assert CITATION.match(line)


def test_first_part_names_no_other_block() -> None:
    blocks = _three_parts()
    line = _citation_line(blocks[0])
    assert line == f"[p1 {blocks[0]['id']}] table 5x3, 1 header row; part 1 of 3"
    assert blocks[1]["id"] not in line


def test_last_part_without_a_cut_row_has_no_split_note() -> None:
    blocks = _three_parts()
    line = _citation_line(blocks[2])
    assert line.endswith(f"part 3 of 3 of table {blocks[0]['id']}")
    assert SPLIT_NOTE not in line


def test_later_part_keeps_the_column_names_of_the_head_and_its_first_row() -> None:
    blocks = _three_parts()
    lines = render_block(blocks[1]).split("\n")
    assert lines[1] == "| row | c1: Tanggal | c2: Uraian | c3: Jumlah |"
    assert lines[3].startswith("| r1 | 2026-12-05 |")


def test_piece_of_a_part_carries_the_chain_notes_then_the_row_note() -> None:
    blocks = _three_parts()
    line = _citation_line(blocks[1], 3, 7)
    assert line.endswith(f"part 2 of 3 of table {blocks[0]['id']}; {SPLIT_NOTE}; rows 4-7 of 12")


def test_block_without_a_chain_renders_as_before() -> None:
    block = _plain()
    text = render_block(block)
    assert text == (
        f"[p1 {block['id']}] table 3x2, 1 header row\n"
        "| row | c1: Name | c2: Qty |\n"
        "|---|---|---|\n"
        "| r2 | a | 1 |\n"
        "| r3 | b | 2 |\n\n"
    )


def test_chain_changes_the_citation_line_only() -> None:
    blocks = _three_parts()
    linked = render_block(blocks[1]).split("\n")
    table = blocks[1]["table"]
    assert table is not None
    del table["chain"]
    plain = render_block(blocks[1]).split("\n")
    assert linked[1:] == plain[1:]
    assert linked[0].startswith(plain[0])


def test_block_without_the_table_record_renders_as_text() -> None:
    block = make_block(1, 0, "Plain text", kind="text")
    assert render_block(block) == f"[p1 {block['id']}]\nPlain text\n\n"


# --- pack/parts.py: a chain inside parts ---------------------------------------------------------


def _long_chain() -> list[Block]:
    parts = [make_table_block(n + 1, 0, _rows(1 + n * 150, 150), header_rows=0) for n in range(3)]
    for block in parts:
        assert block["table"] is not None
        block["table"]["columns"] = ["Tanggal", "Uraian", "Jumlah"]
    return _chain(parts, split=(False, True, True))


@pytest.mark.parametrize("cap", [400, 800, 2000])
def test_table_cut_over_parts_keeps_notes_and_budget(cap: int) -> None:
    blocks = _long_chain()
    records = _pages(blocks)
    parts = plan_parts(blocks, [], records, job_id=JOB, name="book.pdf", max_tokens=cap)
    assert len(parts) >= 3
    assert all(est_tokens(p.text) <= cap for p in parts)
    second = blocks[1]["id"]
    lines = [
        line
        for p in parts
        for line in p.text.split("\n")
        if CITATION.match(line) and f"[p2 {second}]" in line
    ]
    assert len(lines) >= 2  # the part was cut
    for line in lines:
        assert f"part 2 of 3 of table {blocks[0]['id']}; {SPLIT_NOTE}; rows " in line
    # every row of every part is still printed once
    printed = [line for p in parts for line in p.text.split("\n") if DATA_ROW.match(line)]
    assert len(printed) == 450


def test_pack_of_a_job_without_chains_is_unchanged() -> None:
    block = _plain()
    parts = plan_parts([block], [], _pages([block]), job_id=JOB, name="book.pdf", max_tokens=8000)
    assert render_block(block).rstrip("\n") in parts[0].text
    assert "part " not in render_block(block).split("\n")[0]


def test_chain_record_type_is_the_frozen_shape() -> None:
    record = cast(TableChain, _three_parts()[1]["table"]["chain"])  # type: ignore[index]
    assert set(record) == {
        "head",
        "part",
        "parts",
        "before",
        "after",
        "split_row",
        "repeated_header",
    }
