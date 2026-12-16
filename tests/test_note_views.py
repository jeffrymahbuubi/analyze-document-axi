"""Footnote and reference rows and the `notes` field of `page` and `section` (invented data)."""

from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block, PageRecord, Section, est_tokens
from analyze_document_axi.output import render_data
from analyze_document_axi.view import Fit, Shown, make_entry, note_rows, view_fields
from helpers import (
    make_block,
    make_footnote_block,
    make_job,
    make_reference_block,
    make_table_block,
    run_cli,
    with_notes,
)

JOB = "0123456789abcdef"


def _pages(count: int, blocks: list[Block]) -> list[PageRecord]:
    return [
        {
            "page": n,
            "label": None,
            "width": 432,
            "height": 648,
            "rotation": 0,
            "blocks": sum(1 for b in blocks if b["page"] == n),
        }
        for n in range(1, count + 1)
    ]


def _section(blocks: list[Block]) -> Section:
    return {
        "id": "s1",
        "level": 1,
        "title": "Method",
        "parent": None,
        "page": 1,
        "label": None,
        "source": "bookmark",
        "anchor": "matched",
        "start": 0,
        "end": len(blocks),
    }


def _document() -> list[Block]:
    """Page 3: two paragraphs with marks (`1`; `2` and `3`) and one footnote block with two
    notes, one without a link on page 3; page 4 without marks; page 5 reference blocks."""
    note = make_footnote_block(
        3, 3, "1 The first note.\n2 The second note.", markers=["1", "2"], size=8
    )
    first = with_notes(make_block(3, 0, "A claim about tokens.1 It goes on."), ("1", note))
    second = with_notes(make_block(3, 1, "More claims here.2 And here.3"), ("2", note), ("3", note))
    return [
        first,
        second,
        make_block(3, 2, "A paragraph without a mark."),
        note,
        make_block(4, 0, "Nothing here."),
        make_reference_block(5, 0, "Doe, A. 2020. A paper.", entry=1),
        make_reference_block(
            5,
            1,
            "Roe, B. 2019. Another\npaper on tokens.\nPoe, C. 2018. A third one.",
            entry=2,
            starts=[{"line": 2, "entry": 3, "label": None}],
        ),
    ]


def _job(home: Path, blocks: list[Block] | None = None) -> list[Block]:
    blocks = _document() if blocks is None else blocks
    make_job(home, pages=_pages(5, blocks), blocks=blocks, sections=[_section(blocks)])
    return blocks


def _rows(doc: dict[str, Any]) -> dict[str, dict[str, Any]]:
    return {row["id"]: row for row in doc["blocks"]}


# --- page: notes, footnote and reference rows ---------------------------------------------------


def test_page_with_a_footnote_has_a_notes_field_after_blocks(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _job(home)
    code, doc = run_cli(["page", JOB, "--page", "3"], capsys)
    assert code == 0
    assert _rows(doc)[blocks[3]["id"]]["kind"] == "footnote"
    assert doc["notes"] == [
        {"block": blocks[0]["id"], "marker": "1", "note": blocks[3]["id"]},
        {"block": blocks[1]["id"], "marker": "2", "note": blocks[3]["id"]},
        {"block": blocks[1]["id"], "marker": "3", "note": blocks[3]["id"]},
    ]
    keys = list(doc)
    assert keys.index("blocks") < keys.index("notes")


def test_the_mark_stays_in_the_text_as_stored(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _job(home)
    _, doc = run_cli(["page", JOB, "--page", "3"], capsys)
    assert _rows(doc)[blocks[0]["id"]]["text"] == "A claim about tokens.1 It goes on."


def test_footnote_row_text_starts_with_the_mark_and_is_whole(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _job(home)
    _, doc = run_cli(["page", JOB, "--page", "3"], capsys)
    row = _rows(doc)[blocks[3]["id"]]
    assert row["kind"] == "footnote"
    assert row["text"] == "1 The first note.\n2 The second note."


def test_page_without_note_links_has_no_notes_field(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home)
    _, doc = run_cli(["page", JOB, "--page", "4"], capsys)
    assert "notes" not in doc


def test_notes_come_after_tables_when_there_is_a_table() -> None:
    table = make_table_block(1, 0, [["a", "b"], ["1", "2"]], header_rows=1)
    note = make_footnote_block(1, 2, "1 A note.", markers=["1"])
    host = with_notes(make_block(1, 1, "Text.1"), ("1", note))
    entries = [make_entry(i, b) for i, b in enumerate([table, host, note])]
    fit = Fit(shown=[Shown(e, 0, len(e.lines)) for e in entries], view_size=3, next=None)
    keys = list(view_fields(fit, [], 0))
    assert keys.index("blocks") < keys.index("tables") < keys.index("notes")


def test_reference_rows_are_whole_blocks_with_the_kind_reference(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _job(home)
    _, doc = run_cli(["page", JOB, "--page", "5"], capsys)
    rows = _rows(doc)
    assert rows[blocks[5]["id"]]["kind"] == "reference"
    assert rows[blocks[6]["id"]]["kind"] == "reference"
    assert rows[blocks[6]["id"]]["text"] == blocks[6]["text"]  # two entries, one row
    assert "notes" not in doc


def test_a_cut_page_counts_notes_in_the_budget_and_lists_only_shown_links(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    note = make_footnote_block(1, 3, "1 A note.\n2 Another note.", markers=["1", "2"])
    first = with_notes(make_block(1, 0, "A short claim.1"), ("1", note))
    long = with_notes(make_block(1, 1, "word " * 700 + "end.2"), ("2", note))
    _job(home, [first, long, note])
    code = cli.run(["page", JOB, "--page", "1", "--max-tokens", "500"])
    out = capsys.readouterr().out
    assert code == 0
    doc = toon_format.loads(out.strip())
    assert doc["truncated"] is True
    assert [row["id"] for row in doc["blocks"]] == [first["id"]]
    assert doc["notes"] == [{"block": first["id"], "marker": "1", "note": note["id"]}]
    assert est_tokens(out) <= 500


def test_notes_rows_are_counted_when_fitting() -> None:
    note = make_footnote_block(1, 1, "1 A note.", markers=["1"])
    host = with_notes(make_block(1, 0, "Text.1"), ("1", note))
    plain = make_block(1, 0, "Text.1")
    entry = make_entry(0, host)
    fit = Fit(shown=[Shown(entry, 0, 1)], view_size=1, next=None)
    assert note_rows(fit) == [{"block": host["id"], "marker": "1", "note": note["id"]}]
    bare = Fit(shown=[Shown(make_entry(0, plain), 0, 1)], view_size=1, next=None)
    assert note_rows(bare) == []
    with_rows = est_tokens(render_data(view_fields(fit, [], 0)))
    without = est_tokens(
        render_data({k: v for k, v in view_fields(fit, [], 0).items() if k != "notes"})
    )
    assert with_rows > without


# --- section ------------------------------------------------------------------------------------


def test_section_shows_notes_and_footnote_rows(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _job(home)
    code, doc = run_cli(["section", JOB, "s1"], capsys)
    assert code == 0
    assert _rows(doc)[blocks[3]["id"]]["kind"] == "footnote"
    assert _rows(doc)[blocks[5]["id"]]["kind"] == "reference"
    assert [(n["block"], n["marker"]) for n in doc["notes"]] == [
        (blocks[0]["id"], "1"),
        (blocks[1]["id"], "2"),
        (blocks[1]["id"], "3"),
    ]


def test_section_without_links_has_no_notes_field(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [make_block(1, 0, "Plain text."), make_block(1, 1, "More text.")]
    _job(home, blocks)
    _, doc = run_cli(["section", JOB, "s1"], capsys)
    assert "notes" not in doc
