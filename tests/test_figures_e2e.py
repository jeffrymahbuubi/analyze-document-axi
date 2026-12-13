"""Figures and captions end to end (add-figures-captions): `index` through `export`.

Two invented PDFs, drawn with `make_pdf(images=, strokes=)`. A paper-like file has a picture above
`Figure 1: ...` and a ruled table with `Table 1: ...` below it. A book-like file has captions
above their figures in a small bold font, a figure that was pushed to the next page and a picture
without a caption. Every command runs in process through `cli.run`; the raw stdout is kept so that
outputs can be compared byte for byte before and after the PDF is deleted.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import json
import re
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import EXTRACT_SCHEMA, Block, CaptionInfo, FigureInfo
from analyze_document_axi.output import BIN
from analyze_document_axi.pack.render import CITATION
from analyze_document_axi.store import open_job
from helpers import Picture, Text, grid_strokes, make_pdf

SENTENCE = "The method was applied to a small sample of invented documents and was checked twice."
PNG_SIGNATURE = b"\x89PNG\r\n\x1a\n"
CAPTION = "Figure 1: Overview of the method"
TABLE_CAPTION = "Table 1: Scores of the models"


def call(argv: list[str], capsys: pytest.CaptureFixture[str]) -> tuple[int, str, dict[str, Any]]:
    """Run the CLI; returns the exit code, the raw stdout and stdout decoded as TOON."""
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip()) if out.strip() else {}


def index(pdf: Path, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    code, _, summary = call(["index", str(pdf)], capsys)
    assert code == 0
    return summary


def paper_pdf(path: Path) -> Path:
    """Text, a picture above its caption, a ruled table below its caption, more text."""
    runs = [
        Text(72, 50, "Method", "hebo", 18),
        Text(72, 90, SENTENCE),
        Text(72, 290, CAPTION),
        Text(72, 330, SENTENCE),
        Text(72, 370, TABLE_CAPTION),
        Text(72, 390, "Model", size=9),
        Text(200, 390, "Score", size=9),
        Text(72, 420, "Base", size=9),
        Text(200, 420, "81.2", size=9),
        Text(72, 450, "Large", size=9),
        Text(200, 450, "88.8", size=9),
        Text(72, 540, SENTENCE),
    ]
    return make_pdf(
        path,
        [runs],
        toc=[(1, "Method", 1)],
        images=[[Picture(100, 110, 300, 270)]],
        strokes=[grid_strokes([72, 200, 330], [378, 398, 428, 458])],
    )


def book_pdf(path: Path) -> Path:
    """Captions above their figures; the picture of figure 2 lies on the page after its caption."""
    caption = "hebo"
    pages = [
        [Text(72, 60, "Figure 1.1: Tokens", caption, 9), Text(72, 300, SENTENCE)],
        [Text(72, 100, SENTENCE), Text(72, 540, "Figure 1.2 The timeline of events", caption, 9)],
        [Text(72, 250, SENTENCE), Text(72, 290, SENTENCE)],
    ]
    pictures = [
        [Picture(100, 80, 300, 200, 100)],
        [],
        [Picture(100, 40, 300, 160, 200), Picture(100, 380, 300, 500, 50)],
    ]
    return make_pdf(path, pages, toc=[(1, "Tokens", 1)], images=pictures)


def blocks_of(job: str) -> list[Block]:
    return open_job(job).blocks()


def figures_of(job: str) -> list[Block]:
    return [b for b in blocks_of(job) if b["kind"] == "figure"]


def captions_of(job: str) -> list[Block]:
    return [b for b in blocks_of(job) if b["kind"] == "caption"]


def fig(block: Block) -> FigureInfo:
    assert block["kind"] == "figure" and "figure" in block
    return block["figure"]


def cap(block: Block) -> CaptionInfo:
    assert block["kind"] == "caption" and "caption" in block
    return block["caption"]


def caption_of(job: str, figure: Block) -> Block:
    """The caption block a figure names."""
    wanted = fig(figure)["caption"]
    found = [b for b in blocks_of(job) if b["id"] == wanted]
    assert len(found) == 1
    return found[0]


def commands_for(job: str, figure: Block, table: Block | None = None) -> list[list[str]]:
    """The lookups that never open the PDF, for a figure (and a table) of the job."""
    argv = [
        ["figure", job],
        ["figure", job, figure["id"]],
        ["page", job, "--page", str(figure["page"])],
        ["section", job, "s1"],
        ["search", job, "the", "--kind", "caption"],
    ]
    if table is not None:
        argv += [["table", job], ["table", job, table["id"]]]
    return argv


def pack_citations(out: Path) -> list[re.Match[str]]:
    parts = sorted((out / "parts").glob("*.md"))
    return [m for p in parts for m in CITATION.finditer(p.read_text("utf-8"))]


# ---- paper-like file ----------------------------------------------------------------------------


def test_paper_index_counts_and_links_both_ways(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = index(paper_pdf(tmp_path / "paper.pdf"), capsys)
    assert (summary["figure_blocks"], summary["caption_blocks"]) == (1, 2)
    assert summary["table_blocks"] == 1
    assert open_job(str(summary["job"])).manifest()["extract_schema"] == EXTRACT_SCHEMA
    job = str(summary["job"])
    (figure,) = figures_of(job)
    caption = caption_of(job, figure)
    assert caption is not None and caption["text"] == CAPTION
    assert cap(caption)["target"] == figure["id"]
    assert cap(caption)["target_page"] == figure["page"]
    assert (fig(figure)["name"], fig(figure)["graphics"]) == ("Figure 1", "image")
    assert figure["text"] == "" and figure["bbox"][:2] == pytest.approx([100, 110], abs=0.2)
    (table,) = [b for b in blocks_of(job) if b["kind"] == "table"]
    named = [c for c in captions_of(job) if cap(c)["type"] == "table"]
    assert [cap(c)["target"] for c in named] == [table["id"]]
    assert any(f"{BIN} figure {job}`" in line for line in summary["help"])


def test_paper_figure_lookups(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(index(paper_pdf(tmp_path / "paper.pdf"), capsys)["job"])
    (figure,) = figures_of(job)
    code, _, listing = call(["figure", job], capsys)
    assert code == 0 and listing["count"] == "1 of 1 total"
    (row,) = listing["figures"]
    assert row["id"] == figure["id"] and row["name"] == "Figure 1"
    assert (row["graphics"], row["size"], row["caption"]) == ("image", "200x160", CAPTION)
    code, _, one = call(["figure", job, figure["id"]], capsys)
    assert code == 0 and one["figure"] == figure["id"]
    assert one["name"] == "Figure 1" and one["section"] == "s1"
    assert one["caption"] == {
        "id": caption_of(job, figure)["id"],
        "page": 1,
        "text": CAPTION,
    }
    assert "image" not in one
    assert f"{BIN} figure {job} {figure['id']} --image" in " ".join(one["help"])


def test_paper_rows_in_page_and_section(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(index(paper_pdf(tmp_path / "paper.pdf"), capsys)["job"])
    (figure,) = figures_of(job)
    pointer = "figure 200x160 pt (image), Figure 1"
    for argv in (["page", job, "--page", "1"], ["section", job, "s1"]):
        code, out, data = call(argv, capsys)
        assert code == 0
        rows = {r["id"]: r for r in data["blocks"]}
        assert rows[figure["id"]]["kind"] == "figure"
        assert rows[figure["id"]]["text"] == pointer
        caption = rows[caption_of(job, figure)["id"]]
        assert (caption["kind"], caption["text"]) == ("caption", CAPTION)
        ids = [r["id"] for r in data["blocks"]]
        assert ids.index(figure["id"]) + 1 == ids.index(caption["id"])  # figure above its caption
        assert f"figure {job} {figure['id']} --image` to render that figure" in out


def test_paper_search_finds_the_caption_and_leads_to_the_figure(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(index(paper_pdf(tmp_path / "paper.pdf"), capsys)["job"])
    (figure,) = figures_of(job)
    code, out, hits = call(["search", job, "overview", "--kind", "caption"], capsys)
    assert code == 0 and hits["matches"] == {"caption": 1}
    (hit,) = hits["hits"]
    assert (hit["kind"], hit["id"]) == ("caption", caption_of(job, figure)["id"])
    assert f"{BIN} figure {job} {figure['id']}` for the figure of that caption" in out
    code, _, every = call(["search", job, "method"], capsys)
    assert code == 0 and figure["id"] not in {h["id"] for h in every["hits"]}
    code, _, error = call(["search", job, "method", "--kind", "figure"], capsys)
    assert code == 2 and f"{BIN} figure {job}" in " ".join(error["help"])


def test_paper_table_lookup_names_its_caption(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(index(paper_pdf(tmp_path / "paper.pdf"), capsys)["job"])
    (table,) = [b for b in blocks_of(job) if b["kind"] == "table"]
    code, _, one = call(["table", job, table["id"]], capsys)
    assert code == 0 and one["name"] == "Table 1"
    caption = next(c for c in captions_of(job) if cap(c)["type"] == "table")
    assert one["caption"] == caption["id"] and caption["text"] == TABLE_CAPTION
    code, out, _ = call(["table", job], capsys)
    assert code == 0 and f"{BIN} figure {job} " not in out  # no figure help without a figure row


def test_paper_export_cites_the_figure_and_every_citation_resolves(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(index(paper_pdf(tmp_path / "paper.pdf"), capsys)["job"])
    (figure,) = figures_of(job)
    caption = caption_of(job, figure)
    out = tmp_path / "pack"
    code, _, summary = call(["export", job, "--out", str(out)], capsys)
    assert code == 0
    assert summary["blocks"] == summary["citations"] == len(blocks_of(job))
    text = "\n".join(p.read_text("utf-8") for p in sorted((out / "parts").glob("*.md")))
    cite = f"[p1 {figure['id']}]"
    assert f"{cite} figure 200x160 pt (image); Figure 1, caption [p1 {caption['id']}]\n\n" in text
    assert f"[p1 {caption['id']}] caption of figure [p1 {figure['id']}]\n{CAPTION}" in text
    assert text.index(cite) < text.index(f"[p1 {caption['id']}]")
    index_md = (out / "index.md").read_text("utf-8")
    assert "- Figures: 1 (1 with a caption)" in index_md
    assert f"`{BIN} figure {job} <block id> --image` renders a figure as a PNG." in index_md
    assert "the picture is not described" in index_md
    known = {b["id"]: b["page"] for b in blocks_of(job)}
    cited = pack_citations(out)
    assert cited and all(known[m[2]] == int(m[1]) for m in cited)
    assert sorted(p.name for p in out.iterdir()) == ["index.md", "manifest.json", "parts"]
    assert not any(out.rglob("*.png"))
    code, again, _ = call(["export", job, "--out", str(out)], capsys)
    assert code == 0 and "already up to date" in again


def test_paper_lookups_and_export_do_not_need_the_pdf(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = paper_pdf(tmp_path / "paper.pdf")
    job = str(index(pdf, capsys)["job"])
    (figure,) = figures_of(job)
    (table,) = [b for b in blocks_of(job) if b["kind"] == "table"]
    argv = commands_for(job, figure, table)
    before = [call(a, capsys)[:2] for a in argv]
    call(["export", job, "--out", str(tmp_path / "before")], capsys)
    pdf.unlink()
    assert [call(a, capsys)[:2] for a in argv] == before
    assert all(code == 0 for code, _ in before)
    call(["export", job, "--out", str(tmp_path / "after")], capsys)
    names = sorted(
        p.relative_to(tmp_path / "before").as_posix() for p in (tmp_path / "before").rglob("*.md")
    )
    for name in names:
        assert (tmp_path / "before" / name).read_bytes() == (tmp_path / "after" / name).read_bytes()


def test_paper_image_is_written_and_needs_the_indexed_pdf(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = paper_pdf(tmp_path / "paper.pdf")
    job = str(index(pdf, capsys)["job"])
    (figure,) = figures_of(job)
    code, _, shown = call(["figure", job, figure["id"], "--image"], capsys)
    assert code == 0
    png = Path(shown["image"])
    assert png == open_job(job).dir / "figures" / f"{figure['id']}.png"
    assert png.read_bytes().startswith(PNG_SIGNATURE)
    assert (shown["image_size"], shown["dpi"]) == ("434x351", 150)  # 208 x 168 pt at 150 dpi
    out = tmp_path / "crop.png"
    code, _, again = call(["figure", job, figure["id"], "--image", "--out", str(out)], capsys)
    assert code == 0 and Path(again["image"]) == out.absolute()
    assert out.read_bytes() == png.read_bytes()
    moved = pdf.rename(tmp_path / "moved.pdf")
    code, _, error = call(["figure", job, figure["id"], "--image"], capsys)
    assert code == 1 and "the PDF is not at" in error["error"]
    code, _, found = call(["figure", job, figure["id"], "--image", "--pdf", str(moved)], capsys)
    assert code == 0 and found["image_size"] == shown["image_size"]
    moved.write_bytes(book_pdf(tmp_path / "other.pdf").read_bytes())  # another file, same path
    code, _, error = call(["figure", job, figure["id"], "--image", "--pdf", str(moved)], capsys)
    assert code == 1 and "differs from the indexed one" in error["error"]


# ---- book-like file -----------------------------------------------------------------------------


def test_book_figures_captions_and_the_next_page_case(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = index(book_pdf(tmp_path / "book.pdf"), capsys)
    job = str(summary["job"])
    assert (summary["figure_blocks"], summary["caption_blocks"]) == (3, 2)
    first, pushed, bare = figures_of(job)
    assert (first["page"], pushed["page"], bare["page"]) == (1, 3, 3)
    assert fig(first)["name"] == "Figure 1.1"
    assert (fig(pushed)["name"], fig(pushed)["caption_page"]) == ("Figure 1.2", 2)
    assert fig(bare)["name"] is None and fig(bare)["caption"] is None
    weak = caption_of(job, pushed)
    assert weak is not None and weak["text"] == "Figure 1.2 The timeline of events"
    assert weak["page"] == 2 and cap(weak)["target"] == pushed["id"]
    assert cap(weak)["target_page"] == 3
    names = {cap(b)["name"] for b in captions_of(job)}
    assert names == {"Figure 1.1", "Figure 1.2"}


def test_book_lookups_show_the_figure_without_a_caption(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(index(book_pdf(tmp_path / "book.pdf"), capsys)["job"])
    first, pushed, bare = figures_of(job)
    code, _, listing = call(["figure", job], capsys)
    assert code == 0 and [r["id"] for r in listing["figures"]] == [
        b["id"] for b in (first, pushed, bare)
    ]
    assert [r["name"] for r in listing["figures"]] == ["Figure 1.1", "Figure 1.2", ""]
    assert listing["figures"][2]["caption"] == ""
    code, _, none = call(["figure", job, bare["id"]], capsys)
    assert code == 0 and none["message"] == "this figure has no caption"
    assert "name" not in none and "caption" not in none
    code, _, page = call(["page", job, "--page", "3"], capsys)
    assert code == 0
    texts = {r["id"]: r["text"] for r in page["blocks"]}
    assert texts[bare["id"]] == "figure 200x120 pt (image), no caption"
    assert texts[pushed["id"]] == "figure 200x120 pt (image), Figure 1.2"
    code, _, error = call(["figure", job, caption_of(job, pushed)["id"]], capsys)
    assert code == 1 and f"{BIN} figure {job} {pushed['id']}" in " ".join(error["help"])


def test_book_search_and_export(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = str(index(book_pdf(tmp_path / "book.pdf"), capsys)["job"])
    _, pushed, bare = figures_of(job)
    code, _, hits = call(["search", job, "timeline", "--kind", "caption"], capsys)
    assert code == 0 and [h["page"] for h in hits["hits"]] == [2]
    out = tmp_path / "pack"
    code, _, summary = call(["export", job, "--out", str(out)], capsys)
    assert code == 0 and summary["blocks"] == len(blocks_of(job))
    text = "\n".join(p.read_text("utf-8") for p in sorted((out / "parts").glob("*.md")))
    weak = caption_of(job, pushed)
    assert (
        f"[p3 {pushed['id']}] figure 200x120 pt (image); Figure 1.2, caption [p2 {weak['id']}]"
        in text
    )
    assert f"[p2 {weak['id']}] caption of figure [p3 {pushed['id']}]\n" in text
    assert f"[p3 {bare['id']}] figure 200x120 pt (image); no caption\n" in text
    assert "- Figures: 3 (2 with a caption)" in (out / "index.md").read_text("utf-8")
    known = {b["id"]: b["page"] for b in blocks_of(job)}
    cited = pack_citations(out)
    assert cited and all(known[m[2]] == int(m[1]) for m in cited)
    manifest = json.loads((out / "manifest.json").read_text("utf-8"))
    assert manifest["job"] == job


def test_book_lookups_do_not_need_the_pdf(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = book_pdf(tmp_path / "book.pdf")
    job = str(index(pdf, capsys)["job"])
    figure = figures_of(job)[1]
    argv = commands_for(job, figure)
    before = [call(a, capsys)[:2] for a in argv]
    pdf.unlink()
    assert [call(a, capsys)[:2] for a in argv] == before
    assert all(code == 0 for code, _ in before)
