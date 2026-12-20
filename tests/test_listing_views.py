"""Listing captions in the lookups: `figure <job> <id>`, the pack's caption note and the eval
scripts' counts and link check (invented data only)."""

import importlib
import sys
from pathlib import Path
from types import ModuleType
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import Block, PageRecord
from analyze_document_axi.pack.render import render_block
from helpers import (
    make_block,
    make_caption_block,
    make_figure_block,
    make_job,
    make_table_block,
)

JOB = "0123456789abcdef"
BIN = "analyze-document-axi"
SCRIPTS = Path(__file__).resolve().parent.parent / "scripts"
needs_scripts = pytest.mark.skipif(
    not (SCRIPTS / "eval_figures.py").is_file(), reason="the dev scripts are not in this tree"
)


@pytest.fixture(autouse=True)
def _register(monkeypatch: pytest.MonkeyPatch) -> None:
    monkeypatch.setitem(COMMANDS, "figure", "analyze_document_axi.commands.figure")


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, Any]:
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, toon_format.loads(out.strip()) if out.strip() else {}


def _job(home: Path, blocks: list[Block]) -> None:
    pages: list[PageRecord] = [
        {"page": n, "label": str(n), "width": 432, "height": 648, "rotation": 0, "blocks": 0}
        for n in range(1, max(b["page"] for b in blocks) + 1)
    ]
    for record in pages:
        record["blocks"] = sum(1 for b in blocks if b["page"] == record["page"])
    make_job(home, pages=pages, blocks=blocks)


def _code(page: int, order: int, text: str = "x = load(model)\ny = x + 1") -> Block:
    return make_block(page, order, text, kind="code", mono=True, bbox=(72, 130, 360, 170))


def _listing_caption(
    page: int, order: int, target: Block | None, *, text: str = "Listing 3.2 Loading the model"
) -> Block:
    return make_caption_block(
        page,
        order,
        text,
        type="listing",
        name="Listing 3.2",
        number="3.2",
        target=None if target is None else target["id"],
        target_page=None if target is None else target["page"],
        bbox=(72, 112, 360, 124),
    )


# --- `figure <job> <id>` ----------------------------------------------------------------------


def test_id_of_a_listing_caption_leads_to_the_page(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code_block = _code(7, 1)
    caption = _listing_caption(7, 0, code_block)
    _job(home, [caption, code_block])
    code, doc = _run(["figure", JOB, caption["id"]], capsys)
    assert code == 1
    assert "caption block" in doc["error"]
    assert f"Run `{BIN} page {JOB} --page 7` to read its page" in doc["help"]
    for line in doc["help"]:
        assert f"table {JOB} {code_block['id']}" not in line
        assert f"figure {JOB} {code_block['id']}" not in line
        assert code_block["id"] not in line


def test_id_of_a_listing_caption_without_code_leads_to_the_page(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    caption = _listing_caption(4, 0, None)
    _job(home, [caption])
    code, doc = _run(["figure", JOB, caption["id"]], capsys)
    assert code == 1
    assert f"Run `{BIN} page {JOB} --page 4` to read its page" in doc["help"]


def test_id_of_a_table_caption_still_leads_to_the_table(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    table = make_table_block(2, 1, [["a", "b"], ["1", "2"]], header_rows=1)
    caption = make_caption_block(
        2, 0, "Table 2: Results", type="table", name="Table 2", number="2", target=table["id"]
    )
    _job(home, [caption, table])
    code, doc = _run(["figure", JOB, caption["id"]], capsys)
    assert code == 1
    assert any(f"table {JOB} {table['id']}" in line for line in doc["help"])


def test_id_of_a_figure_caption_still_leads_to_the_figure(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    figure = make_figure_block(2, 1, bbox=(72, 130, 372, 300))
    caption = make_caption_block(
        2, 0, "Figure 1: Overview", name="Figure 1", number="1", target=figure["id"]
    )
    _job(home, [caption, figure])
    code, doc = _run(["figure", JOB, caption["id"]], capsys)
    assert code == 1
    assert any(f"figure {JOB} {figure['id']}" in line for line in doc["help"])


# --- the pack's caption note ----------------------------------------------------------------------


def test_pack_note_of_a_listing_caption() -> None:
    code_block = _code(8, 1)
    caption = _listing_caption(8, 0, code_block)
    assert render_block(caption) == (
        f"[p8 {caption['id']}] caption of listing [p8 {code_block['id']}]\n"
        "Listing 3.2 Loading the model\n\n"
    )


def test_pack_note_of_a_listing_caption_without_code() -> None:
    caption = _listing_caption(8, 0, None)
    assert render_block(caption) == (
        f"[p8 {caption['id']}] caption, listing not located\nListing 3.2 Loading the model\n\n"
    )


# --- the eval scripts -----------------------------------------------------------------------------


@pytest.fixture
def eval_figures() -> ModuleType:
    sys.path.insert(0, str(SCRIPTS))
    try:
        return importlib.import_module("eval_figures")
    finally:
        sys.path.remove(str(SCRIPTS))


@needs_scripts
def test_figure_counts_split_out_listing_captions(eval_figures: ModuleType) -> None:
    figure = make_figure_block(1, 0, bbox=(72, 100, 372, 300))
    figure_caption = make_caption_block(
        1, 1, "Figure 1: A", name="Figure 1", number="1", target=figure["id"], target_page=1
    )
    table_caption = make_caption_block(2, 0, "Table 1: B", type="table", name="Table 1", number="1")
    code_block = _code(3, 1)
    linked = _listing_caption(3, 0, code_block)
    loose = _listing_caption(4, 0, None, text="Listing 3.3 Saving the model")
    counts = eval_figures.figure_counts(
        [figure, figure_caption, table_caption, linked, code_block, loose]
    )
    assert list(counts)[5:10] == [
        "captions",
        "cap_figure",
        "cap_table",
        "cap_listing",
        "cap_linked",
    ]
    assert counts["captions"] == 4
    assert (counts["cap_figure"], counts["cap_table"], counts["cap_listing"]) == (1, 1, 2)
    assert counts["cap_linked"] == 2  # the figure caption and the linked listing caption


@needs_scripts
def test_links_ok_wants_code_behind_a_listing_caption(eval_figures: ModuleType) -> None:
    code_block = _code(3, 1)
    assert eval_figures._links_ok([_listing_caption(3, 0, code_block), code_block])
    text = make_block(3, 1, "Some running text.")
    assert not eval_figures._links_ok([_listing_caption(3, 0, text), text])


@needs_scripts
def test_links_ok_checks_the_page_of_a_listing_link(eval_figures: ModuleType) -> None:
    code_block = _code(3, 1)
    caption = _listing_caption(3, 0, code_block)
    info = caption.get("caption")
    assert info is not None
    info["target_page"] = 4
    assert not eval_figures._links_ok([caption, code_block])


@needs_scripts
def test_links_ok_keeps_figure_and_table_targets(eval_figures: ModuleType) -> None:
    figure = make_figure_block(1, 1, bbox=(72, 130, 372, 300))
    figure_caption = make_caption_block(
        1, 0, "Figure 1: A", name="Figure 1", number="1", target=figure["id"], target_page=1
    )
    info = figure.get("figure")
    assert info is not None
    info["caption"], info["caption_page"] = figure_caption["id"], 1
    table = make_table_block(2, 1, [["a", "b"], ["1", "2"]], header_rows=1)
    table_caption = make_caption_block(
        2,
        0,
        "Table 1: B",
        type="table",
        name="Table 1",
        number="1",
        target=table["id"],
        target_page=2,
    )
    assert eval_figures._links_ok([figure_caption, figure, table_caption, table])
    # a table caption that names a code block is refused
    code_block = _code(3, 1)
    wrong = make_caption_block(
        3,
        0,
        "Table 2: C",
        type="table",
        name="Table 2",
        number="2",
        target=code_block["id"],
        target_page=3,
    )
    assert not eval_figures._links_ok([wrong, code_block])
