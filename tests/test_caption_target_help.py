"""A help line from a caption follows the kind of the block the caption names (invented data)."""

from pathlib import Path

import pytest

from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import Block, PageRecord
from helpers import (
    make_block,
    make_caption_block,
    make_figure_block,
    make_job,
    make_table_block,
    run_cli,
)

JOB = "0123456789abcdef"
BIN = "analyze-document-axi"


@pytest.fixture(autouse=True)
def _register(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(COMMANDS, "figure", "analyze_document_axi.commands.figure")
    monkeypatch.setitem(COMMANDS, "search", "analyze_document_axi.commands.search")


def _job(home: Path, blocks: list[Block]) -> None:
    pages: list[PageRecord] = [
        {
            "page": 1,
            "label": "1",
            "width": 612,
            "height": 792,
            "rotation": 0,
            "blocks": len(blocks),
        }
    ]
    make_job(home, pages=pages, blocks=blocks)


def _picture_of_a_table() -> tuple[Block, Block]:
    """A caption of type `table` and the figure block (a drawn table) that it names."""
    picture = make_figure_block(1, 0, bbox=(72, 100, 360, 200), graphics="drawing")
    caption = make_caption_block(
        1,
        1,
        "TABLE 1. Quarterly summary of the invented runs",
        type="table",
        name="TABLE 1",
        number="1",
        target=picture["id"],
        target_page=1,
        bbox=(72, 210, 360, 222),
    )
    return picture, caption


def test_figure_command_with_the_caption_of_a_table_picture(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    picture, caption = _picture_of_a_table()
    _job(home, [picture, caption])
    code, doc = run_cli(["figure", JOB, caption["id"]], capsys)
    assert code == 1
    assert doc["help"][0].startswith(f"Run `{BIN} figure {JOB} {picture['id']}`")
    assert not any(f"{BIN} table " in line for line in doc["help"])


def test_figure_command_with_the_caption_of_a_table_block(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = make_table_block(1, 0, [("Run", "Score"), ("A", "1"), ("B", "2")], header_rows=1)
    caption = make_caption_block(
        1,
        1,
        "TABLE 2. Quarterly scores",
        type="table",
        name="TABLE 2",
        number="2",
        target=table["id"],
        target_page=1,
        bbox=(72, 210, 360, 222),
    )
    _job(home, [table, caption])
    code, doc = run_cli(["figure", JOB, caption["id"]], capsys)
    assert code == 1
    assert doc["help"][0].startswith(f"Run `{BIN} table {JOB} {table['id']}`")


def test_figure_command_with_the_caption_of_a_figure(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    picture = make_figure_block(1, 0, bbox=(72, 100, 360, 200))
    caption = make_caption_block(
        1,
        1,
        "Figure 1: Overview",
        name="Figure 1",
        number="1",
        target=picture["id"],
        target_page=1,
        bbox=(72, 210, 360, 222),
    )
    _job(home, [picture, caption])
    code, doc = run_cli(["figure", JOB, caption["id"]], capsys)
    assert code == 1
    assert doc["help"][0].startswith(f"Run `{BIN} figure {JOB} {picture['id']}`")


def test_figure_command_with_the_caption_of_a_listing_keeps_the_page_line(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code_block = make_block(1, 0, "x = 1", kind="code", mono=True)
    caption = make_caption_block(
        1,
        1,
        "Listing 1. Assign",
        type="listing",
        name="Listing 1",
        number="1",
        target=code_block["id"],
        target_page=1,
        bbox=(72, 210, 360, 222),
    )
    _job(home, [code_block, caption])
    code, doc = run_cli(["figure", JOB, caption["id"]], capsys)
    assert code == 1
    assert doc["help"][0] == f"Run `{BIN} page {JOB} --page 1` to read its page"
    assert not any("this caption names" in line for line in doc["help"])


def test_search_hit_in_the_caption_of_a_table_picture(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    picture, caption = _picture_of_a_table()
    _job(home, [picture, caption])
    code, doc = run_cli(["search", JOB, "quarterly"], capsys)
    assert code == 0
    assert f"Run `{BIN} figure {JOB} {picture['id']}` for the figure of that caption" in doc["help"]


def test_search_hit_in_the_caption_of_a_table_block_gives_no_figure_line(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = make_table_block(1, 0, [("Run", "Score"), ("A", "1"), ("B", "2")], header_rows=1)
    caption = make_caption_block(
        1,
        1,
        "TABLE 2. Quarterly scores",
        type="table",
        name="TABLE 2",
        number="2",
        target=table["id"],
        target_page=1,
        bbox=(72, 210, 360, 222),
    )
    _job(home, [table, caption])
    code, doc = run_cli(["search", JOB, "quarterly"], capsys)
    assert code == 0
    assert not any(f"{BIN} figure " in line for line in doc["help"])
