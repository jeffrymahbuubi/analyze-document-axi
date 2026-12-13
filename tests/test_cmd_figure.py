"""`figure`: the list, one figure with its caption, the crop and its errors (invented data only)."""

import os
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import (
    EXTRACT_SCHEMA,
    Block,
    PageRecord,
    est_tokens,
    read_json,
    write_json,
)
from helpers import (
    make_block,
    make_caption_block,
    make_figure_block,
    make_job,
)

JOB = "0123456789abcdef"
BIN = "analyze-document-axi"


@pytest.fixture(autouse=True)
def _register(monkeypatch: pytest.MonkeyPatch) -> None:
    """The lead registers `figure` in `commands/__init__.py` later; tests do it for themselves."""
    monkeypatch.setitem(COMMANDS, "figure", "analyze_document_axi.commands.figure")


def _run(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, Any]:
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip()) if out.strip() else {}


def _pages(count: int) -> list[PageRecord]:
    return [
        {
            "page": n,
            "label": None if n < 3 else str(n - 2),
            "width": 432,
            "height": 648,
            "rotation": 0,
            "blocks": 0,
        }
        for n in range(1, count + 1)
    ]


def _job(home: Path, blocks: list[Block], pages: int = 14) -> None:
    records = _pages(pages)
    for record in records:
        record["blocks"] = sum(1 for b in blocks if b["page"] == record["page"])
    make_job(home, pages=records, blocks=blocks)


def _linked(
    figure: Block, caption: Block, *, caption_page: int | None = None, name: str | None = None
) -> None:
    """Point the figure at its caption block (the helpers leave the ids to the test)."""
    info = figure.get("figure")
    assert info is not None
    info["caption"] = caption["id"]
    info["caption_page"] = caption["page"] if caption_page is None else caption_page
    info["name"] = name


def _paper() -> list[Block]:
    """Page 2: `Figure 1` (image) with its caption; page 3: `Figure 2` (drawing) and its caption;
    page 1: a text block and an uncaptioned image."""
    cover = make_figure_block(1, 1, bbox=(0, 0, 432, 648))
    fig1 = make_figure_block(2, 0, bbox=(72, 100, 372, 300))
    cap1 = make_caption_block(
        2,
        1,
        "Figure 1: Overview   of\nthe  system.",
        name="Figure 1",
        number="1",
        target=fig1["id"],
        target_page=2,
        bbox=(72, 305, 372, 329),
    )
    _linked(fig1, cap1, name="Figure 1")
    fig2 = make_figure_block(3, 0, bbox=(72, 100, 272, 250), graphics="drawing")
    cap2 = make_caption_block(
        3,
        1,
        "Figure 2: Results",
        name="Figure 2",
        number="2",
        target=fig2["id"],
        target_page=3,
        bbox=(72, 255, 272, 267),
    )
    _linked(fig2, cap2, name="Figure 2")
    return [make_block(1, 0, "Opening words"), cover, fig1, cap1, fig2, cap2]


# --- the list -------------------------------------------------------------------------------------


def test_list_of_a_paper_with_two_captioned_figures(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _paper()
    _job(home, blocks[2:])  # only the two captioned figures
    code, _, doc = _run(["figure", JOB], capsys)
    assert code == 0
    assert doc["count"] == "2 of 2 total"
    first, second = doc["figures"]
    assert list(first) == ["id", "page", "name", "graphics", "size", "caption"]
    assert first == {
        "id": blocks[2]["id"],
        "page": 2,
        "name": "Figure 1",
        "graphics": "image",
        "size": "300x200",
        "caption": "Figure 1: Overview of the system.",
    }
    assert (second["name"], second["graphics"], second["size"]) == (
        "Figure 2",
        "drawing",
        "200x150",
    )
    assert doc["source"].endswith("blocks.json")
    assert (
        f"Run `{BIN} figure {JOB} {blocks[2]['id']}` to read that figure with its caption"
        in (doc["help"])
    )


def test_list_row_of_an_image_without_a_caption(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _paper()
    _job(home, blocks)
    _, _, doc = _run(["figure", JOB], capsys)
    cover = doc["figures"][0]
    assert cover["id"] == blocks[1]["id"]
    assert (cover["name"], cover["graphics"], cover["caption"]) == ("", "image", "")
    assert cover["size"] == "432x648"


def test_list_cuts_a_long_caption_to_80_characters(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    figure = make_figure_block(1, 0, bbox=(72, 100, 172, 200))
    caption = make_caption_block(
        1, 1, "Figure 1: " + "word " * 40, name="Figure 1", number="1", target=figure["id"]
    )
    _linked(figure, caption, name="Figure 1")
    _job(home, [figure, caption])
    _, _, doc = _run(["figure", JOB], capsys)
    text = doc["figures"][0]["caption"]
    assert len(text) == 80 and text.endswith("...")


def test_paging_the_list(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = [make_figure_block(1 + i // 5, i % 5, bbox=(72, 100, 172, 200)) for i in range(99)]
    _job(home, blocks, pages=20)
    code, _, doc = _run(["figure", JOB, "--limit", "10", "--offset", "10"], capsys)
    assert code == 0
    assert doc["count"] == "10 of 99 total"
    assert [r["id"] for r in doc["figures"]] == [b["id"] for b in blocks[10:20]]
    assert any("--offset 20" in line for line in doc["help"])


def test_offset_past_the_end_says_so(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _paper())
    code, _, doc = _run(["figure", JOB, "--offset", "50"], capsys)
    assert code == 0
    assert "0 figures from offset 50 (3 in total)" in doc["message"]


def test_300_figures_stay_within_the_budget_and_show_the_count(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = [make_figure_block(1 + i // 10, i % 10, bbox=(72, 100, 172, 200)) for i in range(300)]
    _job(home, blocks, pages=30)
    code, out, doc = _run(["figure", JOB, "--max-tokens", "500"], capsys)
    assert code == 0
    assert est_tokens(out) <= 500
    assert doc["count"].endswith("of 300 total")
    assert len(doc["figures"]) < 300


# --- empty states ---------------------------------------------------------------------------------


def test_job_without_figures(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, [make_block(1, 0, "Only words")])
    code, _, doc = _run(["figure", JOB], capsys)
    assert code == 0
    assert doc["message"].startswith("0 figures found")
    assert f"Run `{BIN} page {JOB} --page 1` to read the first page" in doc["help"]
    assert not any("--force" in line for line in doc["help"])


def test_job_of_an_older_schema_suggests_indexing_again(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = make_job(home, pages=_pages(1), blocks=[make_block(1, 0, "Only words")])
    manifest = read_json(job.path("manifest"))
    manifest["extract_schema"] = EXTRACT_SCHEMA - 1
    write_json(job.path("manifest"), manifest)
    code, _, doc = _run(["figure", JOB], capsys)
    assert code == 0
    assert any("index <pdf> --force" in line for line in doc["help"])


# --- one figure -----------------------------------------------------------------------------------


def test_captioned_figure(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _paper()
    _job(home, blocks)
    fig1, cap1 = blocks[2], blocks[3]
    code, _, doc = _run(["figure", JOB, fig1["id"]], capsys)
    assert code == 0
    assert list(doc) == [
        "job",
        "file",
        "figure",
        "page",
        "label",
        "bbox",
        "size",
        "graphics",
        "name",
        "caption",
        "source",
        "help",
    ]
    assert (doc["figure"], doc["page"], doc["bbox"]) == (fig1["id"], 2, "72,100,372,300")
    assert (doc["size"], doc["graphics"], doc["name"]) == ("300x200", "image", "Figure 1")
    assert doc["caption"] == {
        "id": cap1["id"],
        "page": 2,
        "text": "Figure 1: Overview of the system.",
    }
    assert f"Run `{BIN} figure {JOB} {fig1['id']} --image` to render this figure" in doc["help"]
    assert f"Run `{BIN} page {JOB} --page 2` to read its page" in doc["help"]


def test_caption_on_the_page_before(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    figure = make_figure_block(13, 0, bbox=(72, 100, 372, 300))
    caption = make_caption_block(
        12, 0, "Figure 7: Split", name="Figure 7", number="7", target=figure["id"], target_page=13
    )
    _linked(figure, caption, name="Figure 7")
    _job(home, [caption, figure], pages=14)
    _, _, doc = _run(["figure", JOB, figure["id"]], capsys)
    assert doc["page"] == 13
    assert doc["label"] == "11"
    assert doc["caption"]["page"] == 12


def test_figure_in_a_section_names_it(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    figure = make_figure_block(1, 0, bbox=(72, 100, 172, 200))
    figure["section"] = "s3"
    _job(home, [figure])
    _, _, doc = _run(["figure", JOB, figure["id"]], capsys)
    assert doc["section"] == "s3"
    assert list(doc).index("section") == list(doc).index("graphics") + 1


def test_figure_without_a_caption(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    blocks = _paper()
    _job(home, blocks)
    code, _, doc = _run(["figure", JOB, blocks[1]["id"]], capsys)
    assert code == 0
    assert "no caption" in doc["message"]
    assert "name" not in doc and "caption" not in doc and "section" not in doc


def test_long_caption_is_cut_to_600_characters(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    figure = make_figure_block(1, 0, bbox=(72, 100, 172, 200))
    caption = make_caption_block(
        1, 1, "Figure 1: " + "abc " * 500, name="Figure 1", number="1", target=figure["id"]
    )
    _linked(figure, caption, name="Figure 1")
    _job(home, [figure, caption])
    _, _, doc = _run(["figure", JOB, figure["id"]], capsys)
    text = doc["caption"]["text"]
    assert len(text) == 600 and text.endswith("...")


# --- errors ---------------------------------------------------------------------------------------


def test_unknown_block_id(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, _paper())
    code, _, doc = _run(["figure", JOB, "b000000000000"], capsys)
    assert code == 1
    assert "no block with the id b000000000000" in doc["error"]
    assert f"Run `{BIN} figure {JOB}` to list the figures and their ids" in doc["help"]


def test_id_of_a_caption_leads_to_its_figure(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    blocks = _paper()
    _job(home, blocks)
    code, _, doc = _run(["figure", JOB, blocks[3]["id"]], capsys)
    assert code == 1
    assert "caption" in doc["error"]
    assert any(f"figure {JOB} {blocks[2]['id']}" in line for line in doc["help"])


def test_id_of_a_text_block_leads_to_its_page(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    text = make_block(7, 0, "A paragraph.")
    _job(home, [text, *_paper()])
    code, _, doc = _run(["figure", JOB, text["id"]], capsys)
    assert code == 1
    assert "text block" in doc["error"]
    assert f"Run `{BIN} page {JOB} --page 7` to read its page" in doc["help"]


@pytest.mark.parametrize("flags", [["--limit", "5"], ["--offset", "2"]])
def test_paging_flags_with_a_block_id_are_usage_errors(
    home: Path, capsys: pytest.CaptureFixture[str], flags: list[str]
) -> None:
    blocks = _paper()
    _job(home, blocks)
    code, _, doc = _run(["figure", JOB, blocks[2]["id"], *flags], capsys)
    assert code == 2
    assert "cannot be combined with a block id" in doc["error"]


@pytest.mark.parametrize(
    "flags", [["--image"], ["--out", "a.png"], ["--dpi", "100"], ["--pdf", "x"]]
)
def test_image_flags_without_a_block_id_are_usage_errors(
    home: Path, capsys: pytest.CaptureFixture[str], flags: list[str]
) -> None:
    _job(home, _paper())
    code, _, doc = _run(["figure", JOB, *flags], capsys)
    assert code == 2
    assert f"Run `{BIN} figure {JOB}` to list the figures and their ids" in doc["help"]


@pytest.mark.parametrize("flags", [["--out", "a.png"], ["--dpi", "100"], ["--pdf", "x.pdf"]])
def test_crop_options_without_image_are_usage_errors(
    home: Path, capsys: pytest.CaptureFixture[str], flags: list[str]
) -> None:
    blocks = _paper()
    _job(home, blocks)
    code, _, doc = _run(["figure", JOB, blocks[2]["id"], *flags], capsys)
    assert code == 2
    assert "needs --image" in doc["error"]


def test_help_names_the_flags_and_examples(capsys: pytest.CaptureFixture[str]) -> None:
    code, _, doc = _run(["figure", "--help"], capsys)
    assert code == 0
    flags = " ".join(f["flag"] for f in doc["flags"])
    for name in ("--image", "--out", "--dpi", "--pdf", "--limit", "--offset"):
        assert name in flags
    assert 1 <= len(doc["examples"]) <= 3


# --- the PDF library stays out of the lookups ---


def test_lookups_answer_without_the_pdf_library(
    home: Path, capsys: pytest.CaptureFixture[str], monkeypatch: pytest.MonkeyPatch
) -> None:
    blocks = _paper()
    _job(home, blocks)
    monkeypatch.setitem(sys.modules, "pymupdf", None)  # an import of pymupdf now fails
    for argv in (["figure", JOB], ["figure", JOB, blocks[2]["id"]]):
        code, _, doc = _run(argv, capsys)
        assert code == 0, doc
        assert "error" not in doc


def test_lookups_never_import_the_pdf_library_in_a_fresh_process(home: Path) -> None:
    blocks = _paper()
    _job(home, blocks)
    script = (
        "import sys\n"
        "from analyze_document_axi import cli\n"
        "from analyze_document_axi.commands import COMMANDS\n"
        "COMMANDS['figure'] = 'analyze_document_axi.commands.figure'\n"
        "codes = [cli.run(argv) for argv in (\n"
        f"    ['figure', '{JOB}'], ['figure', '{JOB}', '{blocks[2]['id']}'],\n"
        ")]\n"
        "assert codes == [0, 0], codes\n"
        "assert 'pymupdf' not in sys.modules\n"
    )
    env = {**os.environ, "ANALYZE_DOCUMENT_AXI_HOME": str(home)}
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-c", script], env=env, capture_output=True, text=True, check=False
    )
    assert result.returncode == 0, result.stderr
