"""Book layout end to end (fix-book-captions-listings-code, unit U4): `index` through `export`.

One invented PDF drawn with `make_pdf`: body text in `helv`, captions in `tiro` at the body size
(another type family, no bold), code in `cour` with `reader.is_mono` replaced by a function that
returns false (so only the measured pitch makes it code). Page 1 holds an image with a figure
caption below it and a listing caption above six code lines; page 2 holds a listing caption with
no code. Every command runs in process through `cli.run`.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import EXTRACT_SCHEMA, Block, CaptionInfo
from analyze_document_axi.output import BIN
from analyze_document_axi.pdf import reader
from analyze_document_axi.store import open_job
from helpers import Picture, Text, make_pdf

SENTENCE = "The method was applied to a small sample of invented documents and was checked twice."
FIGURE_CAPTION = "Figure 1.1 Overview of the invented pipeline"
LISTING_CAPTION = "Listing 1.1 Adding two numbers"
LONELY_CAPTION = "Listing 1.2 A listing without any code"
CODE = [
    "def add(a, b):",
    "    total = a + b",
    "    return total",
    "result = add(1, 2)",
    "print(result)",
    "value = result * 3",
]


def _never(font: str, flags: int) -> bool:
    return False


@pytest.fixture(autouse=True)
def _unnamed_mono(monkeypatch: pytest.MonkeyPatch) -> None:
    """No font counts as monospaced by name: the measured pitch has to find the code."""
    monkeypatch.setattr(reader, "is_mono", _never)


def _call(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, dict[str, Any]]:
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip()) if out.strip() else {}


def _index(pdf: Path, capsys: pytest.CaptureFixture[str], *flags: str) -> dict[str, Any]:
    code, _, summary = _call(["index", str(pdf), *flags], capsys)
    assert code == 0
    return summary


def _pdf(path: Path) -> Path:
    page1 = [
        Text(72, 60, SENTENCE),
        Text(72, 80, SENTENCE),
        Text(72, 280, FIGURE_CAPTION, "tiro"),
        Text(72, 330, SENTENCE),
        Text(72, 370, LISTING_CAPTION, "tiro"),
    ]
    page1 += [Text(72, 395 + 14 * i, line, "cour") for i, line in enumerate(CODE)]
    page1 += [Text(72, 520, SENTENCE)]
    page2 = [
        Text(72, 60, SENTENCE),
        Text(72, 100, LONELY_CAPTION, "tiro"),
        Text(72, 150, SENTENCE),
    ]
    return make_pdf(path, [page1, page2], images=[[Picture(100, 110, 300, 260)], []])


def _blocks(job: str) -> list[Block]:
    return open_job(job).blocks()


def _caption(blocks: list[Block], text: str) -> Block:
    (found,) = [b for b in blocks if b["kind"] == "caption" and b["text"] == text]
    return found


def _info(block: Block) -> CaptionInfo:
    assert "caption" in block
    return block["caption"]


def _part_text(out: Path) -> str:
    return "\n".join(p.read_text("utf-8") for p in sorted((out / "parts").glob("*.md")))


def test_kinds_and_links_in_the_stored_blocks(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(_index(_pdf(tmp_path / "book.pdf"), capsys)["job"])
    manifest = open_job(job).manifest()
    assert manifest["extract_schema"] == EXTRACT_SCHEMA
    blocks = _blocks(job)
    code = [b for b in blocks if b["kind"] == "code"]
    assert len(code) == 1 and code[0]["page"] == 1
    assert code[0]["text"].splitlines()[0] == CODE[0]
    assert code[0]["font"]["mono"] is True
    assert not any(b["kind"] == "heading" for b in blocks)
    (figure,) = [b for b in blocks if b["kind"] == "figure"]
    figure_caption = _caption(blocks, FIGURE_CAPTION)
    assert _info(figure_caption)["type"] == "figure"
    assert _info(figure_caption)["name"] == "Figure 1.1"
    assert _info(figure_caption)["target"] == figure["id"]
    listing = _caption(blocks, LISTING_CAPTION)
    assert _info(listing)["type"] == "listing"
    assert _info(listing)["name"] == "Listing 1.1"
    assert _info(listing)["target"] == code[0]["id"]
    assert _info(listing)["target_page"] == 1
    lonely = _caption(blocks, LONELY_CAPTION)
    assert _info(lonely)["type"] == "listing" and _info(lonely)["target"] is None
    assert [b["kind"] for b in blocks if b["kind"] == "caption"] == ["caption"] * 3


def test_page_and_search_show_the_captions(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(_index(_pdf(tmp_path / "book.pdf"), capsys)["job"])
    blocks = _blocks(job)
    listing = _caption(blocks, LISTING_CAPTION)
    (code,) = [b for b in blocks if b["kind"] == "code"]
    status, _, page = _call(["page", job, "--page", "1"], capsys)
    assert status == 0
    rows = {r["id"]: r for r in page["blocks"]}
    assert (rows[listing["id"]]["kind"], rows[listing["id"]]["text"]) == (
        "caption",
        LISTING_CAPTION,
    )
    assert rows[code["id"]]["kind"] == "code"
    ids = [r["id"] for r in page["blocks"]]
    assert ids.index(listing["id"]) + 1 == ids.index(code["id"])
    status, _, hits = _call(["search", job, "invented", "--kind", "caption"], capsys)
    assert status == 0 and {h["id"] for h in hits["hits"]} == {
        _caption(blocks, FIGURE_CAPTION)["id"]
    }
    status, _, hits = _call(["search", job, "Adding", "--kind", "caption"], capsys)
    assert status == 0 and [h["id"] for h in hits["hits"]] == [listing["id"]]
    status, _, hits = _call(["search", job, "Adding", "--kind", "code"], capsys)
    assert status == 0 and not hits.get("hits")


def test_figure_lookup_of_a_listing_caption_leads_to_the_page(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(_index(_pdf(tmp_path / "book.pdf"), capsys)["job"])
    blocks = _blocks(job)
    listing = _caption(blocks, LISTING_CAPTION)
    (code,) = [b for b in blocks if b["kind"] == "code"]
    status, _, error = _call(["figure", job, listing["id"]], capsys)
    assert status == 1 and "caption block" in error["error"]
    assert f"Run `{BIN} page {job} --page 1` to read its page" in error["help"]
    for line in error["help"]:
        assert code["id"] not in line
    figure_caption = _caption(blocks, FIGURE_CAPTION)
    status, _, error = _call(["figure", job, figure_caption["id"]], capsys)
    assert status == 1
    assert any(f"{BIN} figure {job} {_info(figure_caption)['target']}" in x for x in error["help"])


def test_export_notes_name_the_targets(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(_index(_pdf(tmp_path / "book.pdf"), capsys)["job"])
    blocks = _blocks(job)
    (code,) = [b for b in blocks if b["kind"] == "code"]
    (figure,) = [b for b in blocks if b["kind"] == "figure"]
    out = tmp_path / "pack"
    status, _, summary = _call(["export", job, "--out", str(out)], capsys)
    assert status == 0 and summary["blocks"] == summary["citations"] == len(blocks)
    text = _part_text(out)
    listing = _caption(blocks, LISTING_CAPTION)
    assert f"[p1 {listing['id']}] caption of listing [p1 {code['id']}]\n{LISTING_CAPTION}" in text
    figure_caption = _caption(blocks, FIGURE_CAPTION)
    assert (
        f"[p1 {figure_caption['id']}] caption of figure [p1 {figure['id']}]\n{FIGURE_CAPTION}"
    ) in text
    lonely = _caption(blocks, LONELY_CAPTION)
    assert f"[p2 {lonely['id']}] caption, listing not located\n{LONELY_CAPTION}" in text


def test_a_second_index_gives_the_same_ids_and_links(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _pdf(tmp_path / "book.pdf")
    job = str(_index(pdf, capsys)["job"])
    first = _blocks(job)
    again = str(_index(pdf, capsys, "--force")["job"])
    assert again == job
    second = _blocks(job)
    assert [b["id"] for b in second] == [b["id"] for b in first]
    assert [b["kind"] for b in second] == [b["kind"] for b in first]
    assert [b.get("caption") for b in second] == [b.get("caption") for b in first]
    assert len({b["id"] for b in second}) == len(second)
