"""IEEE-style paper layout end to end (fix-ieee-paper-layout, unit U9): `index` through `reference`.

One invented two-column paper drawn with `make_pdf`, with no bookmarks. Body text is `helv` 10.
Page 1 holds `I. INTRODUCTION`, `II. METHOD` (bold sans 9) and `III. RESULTS` with its `A. Setup`
(italic sans 9), each in the MuPDF block of the paragraph below it. Page 2 holds a `TABLE 1.`
caption above a grid of drawn lines without any text, a body sentence `Table 1. shows ...`,
`REFERENCES`, the entries `[1]` to `[3]` (size 8) and a biography in size 9. Every command runs in
process through `cli.run`. Invented data only.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import EXTRACT_SCHEMA, Block, CaptionInfo
from analyze_document_axi.store import open_job
from helpers import Text, grid_strokes, make_pdf

LEFT, RIGHT = 36.0, 225.0
BODY = [
    "The invented method was applied",
    "to a small sample of documents",
    "and its output was checked twice",
    "by two readers of the paper.",
]
CAPTION = "TABLE 1. Summary of the invented datasets."
SENTENCE = "Table 1. shows the summary of the datasets in a sentence."
ENTRIES = [
    "[1] A. Writer, Invented title one, 2001.",
    "[2] B. Author, Invented title two, 2002.",
    "[3] C. Person, Invented title three, 2003.",
]
BIOGRAPHY = "Jane Example received the degree in 2001."
SECTIONS = ["I. INTRODUCTION", "II. METHOD", "III. RESULTS", "A. Setup", "REFERENCES"]


def _section(x: float, y: float, title: str, font: str = "hebo") -> list[Text]:
    """A heading line in size 9 with four body lines below it (one MuPDF block)."""
    head = [Text(x, y, title, font, 9)]
    return head + [Text(x, y + 12 * (i + 1), line) for i, line in enumerate(BODY)]


def _pdf(path: Path) -> Path:
    page1 = _section(LEFT, 60, "I. INTRODUCTION")
    page1 += _section(LEFT, 150, "II. METHOD")
    page1 += _section(RIGHT, 60, "III. RESULTS")
    page1 += _section(RIGHT, 150, "A. Setup", "heit")
    page2 = [Text(LEFT, 60, CAPTION, "hebo", 8)]
    page2 += [Text(LEFT, 160 + 12 * i, line) for i, line in enumerate(BODY)]
    page2 += [Text(LEFT, 230, SENTENCE)]
    page2 += [Text(RIGHT, 60, "REFERENCES", "hebo", 9)]
    page2 += [Text(RIGHT, 80 + 20 * i, entry, "helv", 8) for i, entry in enumerate(ENTRIES)]
    page2 += [Text(RIGHT, 160, BIOGRAPHY, "helv", 9)]
    table = grid_strokes([LEFT, LEFT + 60, LEFT + 120, LEFT + 170], [75, 95, 115, 135])
    return make_pdf(path, [page1, page2], strokes=[[], table])


def _call(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, dict[str, Any]]:
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, toon_format.loads(out.strip()) if out.strip() else {}


def _index(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> str:
    code, summary = _call(["index", str(_pdf(tmp_path / "paper.pdf"))], capsys)
    assert code == 0
    return str(summary["job"])


def _starting(blocks: list[Block], text: str) -> Block:
    (found,) = [b for b in blocks if b["text"].startswith(text)]
    return found


def _info(block: Block) -> CaptionInfo:
    assert "caption" in block
    return block["caption"]


def test_toc_lists_the_five_sections(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = _index(tmp_path, capsys)
    assert open_job(job).manifest()["extract_schema"] == EXTRACT_SCHEMA
    code, toc = _call(["toc", job], capsys)
    assert code == 0 and toc["toc_source"] == "heuristic"
    rows = toc["sections"]
    assert [r["title"] for r in rows] == SECTIONS
    assert [r["level"] for r in rows] == [1, 1, 1, 2, 1]
    assert [r["page"] for r in rows] == [1, 1, 1, 1, 2]


def test_headings_leave_their_paragraphs_as_text(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = open_job(_index(tmp_path, capsys)).blocks()
    headings = [b for b in blocks if b["kind"] == "heading"]
    assert [b["text"] for b in headings] == SECTIONS
    for title in SECTIONS[:4]:
        assert _starting(blocks, title)["text"] == title  # the paragraph is a block of its own
    paragraphs = [b for b in blocks if b["text"].startswith(BODY[0])]
    assert len(paragraphs) == 5 and {b["kind"] for b in paragraphs} == {"text"}


def test_the_biography_after_the_entries_is_text(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = open_job(_index(tmp_path, capsys)).blocks()
    biography = _starting(blocks, BIOGRAPHY)
    assert biography["kind"] == "text" and "reference" not in biography
    entries = [b for b in blocks if b["kind"] == "reference"]
    assert [b["text"] for b in entries] == ENTRIES


def test_the_table_caption_names_a_figure_block(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = _index(tmp_path, capsys)
    blocks = open_job(job).blocks()
    caption = _starting(blocks, "TABLE 1.")
    assert caption["kind"] == "caption" and _info(caption)["type"] == "table"
    (picture,) = [b for b in blocks if b["kind"] == "figure"]
    assert _info(caption)["target"] == picture["id"] and _info(caption)["target_page"] == 2
    assert "figure" in picture
    assert picture["figure"]["name"] == "TABLE 1" and picture["figure"]["graphics"] == "drawing"
    assert not [b for b in blocks if b["kind"] == "table"]
    sentence = _starting(blocks, SENTENCE)
    assert sentence["kind"] == "text" and "caption" not in sentence
    code, doc = _call(["figure", job, picture["id"]], capsys)
    assert code == 0 and doc["figure"] == picture["id"] and doc["name"] == "TABLE 1"
    assert doc["caption"]["id"] == caption["id"] and doc["graphics"] == "drawing"


def test_reference_looks_up_two_labels(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = _index(tmp_path, capsys)
    code, doc = _call(["reference", job, "[1], [2]"], capsys)
    assert code == 0 and doc["by"] == "label"
    assert [r["label"] for r in doc["entries"]] == ["1", "2"]
    assert [r["text"] for r in doc["entries"]] == ENTRIES[:2]
