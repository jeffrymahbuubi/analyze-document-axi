"""Lookups on a job made by `index` of an EPUB: locators in place of boxes, printed labels,
`page --label`, tables without cell boxes, figure image copies. Invented books only."""

import hashlib
from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block
from analyze_document_axi.store import open_job
from analyze_document_axi.view import block_label, locator_fields
from epub_helpers import make_epub
from helpers import make_block, run_cli

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256)) * 4
TOC = (
    '<nav epub:type="toc"><ol>'
    '<li><a href="ch1.xhtml">Chapter One</a>'
    '<ol><li><a href="ch1.xhtml#setup">Setup</a></li></ol></li>'
    '<li><a href="ch2.xhtml">Chapter Two</a></li></ol></nav>'
    '<nav epub:type="page-list" hidden=""><ol><li><a href="ch1.xhtml#p10">10</a></li></ol></nav>'
)
CH1 = (
    "<h1>Chapter One</h1><p>The noteref sample.</p>"
    '<span epub:type="pagebreak" title="10" id="p10"/>'
    '<section id="setup"><h2>Setup</h2><p>Run it twice.</p></section>'
    "<pre>def f():\n    return 1</pre>"
    '<span epub:type="pagebreak" title="11" id="p11"/>'
    "<p>After eleven.</p>"
    '<figure><img src="images/a.png" alt=""/><figcaption>Figure 1-1. A cover</figcaption></figure>'
    "<table><caption>Table 1-1. Tools</caption>"
    "<thead><tr><th>Tool</th><th>Use</th></tr></thead>"
    "<tbody><tr><td>Alpha</td><td>first</td></tr><tr><td>Beta</td><td>second</td></tr></tbody>"
    "</table>"
)
CH2 = "<h1>Chapter Two</h1><p>Second chapter text.</p>"
DRAWING = (
    '<h1>Drawn</h1><p><svg xmlns="http://www.w3.org/2000/svg" width="10" height="10">'
    '<rect width="10" height="10"/></svg></p>'
)


def make(tmp_path: Path, docs: dict[str, str], name: str = "book.epub", **kw: Any) -> Path:
    return make_epub(tmp_path / name, docs, files={"OEBPS/images/a.png": PNG}, **kw)


def index(path: Path, capsys: pytest.CaptureFixture[str]) -> str:
    code, doc = run_cli(["index", str(path)], capsys)
    assert code == 0
    return str(doc["job"])


@pytest.fixture
def epub(home: Path, tmp_path: Path) -> Path:
    return make(tmp_path, {"ch1.xhtml": CH1, "ch2.xhtml": CH2}, nav=TOC)


@pytest.fixture
def job(epub: Path, capsys: pytest.CaptureFixture[str]) -> str:
    return index(epub, capsys)


def block_of(job: str, kind: str) -> Block:
    return next(b for b in open_job(job).blocks() if b["kind"] == kind)


def cfi_of(block: Block) -> str:
    loc = block.get("loc")
    assert loc is not None
    return loc["cfi"]


def raw(argv: list[str], capsys: pytest.CaptureFixture[str]) -> str:
    assert cli.run(argv) == 0
    return capsys.readouterr().out


# --- page ----------------------------------------------------------------------------------------


def test_page_head_shows_href_in_place_of_size(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["page", job, "--page", "1"], capsys)
    assert code == 0
    assert list(doc)[:7] == ["job", "file", "page", "pages", "label", "href", "source"]
    assert doc["page"] == 1
    assert doc["pages"] == 2
    assert doc["href"] == "OEBPS/ch1.xhtml"
    assert doc["file"] == "book.epub"
    assert "size" not in doc
    assert "rotation" not in doc


def test_page_rows_hold_a_cfi_and_no_bbox(job: str, capsys: pytest.CaptureFixture[str]) -> None:
    _, doc = run_cli(["page", job, "--page", "2"], capsys)
    rows = doc["blocks"]
    assert [list(r) for r in rows] == [["id", "kind", "cfi", "text"]] * 2
    assert [r["text"] for r in rows] == ["Chapter Two", "Second chapter text."]
    stored = {b["id"]: cfi_of(b) for b in open_job(job).blocks()}
    assert [r["cfi"] for r in rows] == [stored[r["id"]] for r in rows]
    assert rows[0]["cfi"] == "/6/4!/4/2"


@pytest.mark.parametrize(
    "argv",
    [
        ["page", "{job}", "--page", "1"],
        ["page", "{job}", "--label", "10"],
        ["section", "{job}", "s2"],
        ["search", "{job}", "alpha"],
        ["table", "{job}"],
        ["table", "{job}", "{table}"],
        ["figure", "{job}"],
        ["figure", "{job}", "{figure}"],
        ["toc", "{job}"],
    ],
)
def test_no_lookup_shows_a_box_a_size_or_zero_by_zero(
    job: str, argv: list[str], capsys: pytest.CaptureFixture[str]
) -> None:
    ids = {
        "job": job,
        "table": block_of(job, "table")["id"],
        "figure": block_of(job, "figure")["id"],
    }
    text = raw([a.format(**ids) for a in argv], capsys)
    assert "bbox" not in text
    assert "0x0" not in text
    assert "size:" not in text.replace("size: 3x2", "")  # a table size is rows x columns
    assert " pt" not in text


def test_label_returns_the_blocks_of_a_printed_page_heading_first(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["page", job, "--label", "10"], capsys)
    assert code == 0
    assert doc["label"] == "10"
    assert doc["page"] == 1
    assert doc["href"] == "OEBPS/ch1.xhtml"
    rows = doc["blocks"]
    assert [r["text"] for r in rows] == ["Setup", "Run it twice.", "def f():\n    return 1"]
    assert rows[0]["kind"] == "heading"
    assert list(rows[0]) == ["id", "page", "kind", "cfi", "text"]


def test_a_printed_page_runs_on_into_the_next_content_document(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _, doc = run_cli(["page", job, "--label", "11"], capsys)
    pages = [r["page"] for r in doc["blocks"]]
    assert pages[0] == 1
    assert pages[-1] == 2
    assert doc["blocks"][-1]["text"] == "Second chapter text."
    assert doc["page"] == 1


def test_label_on_a_book_without_page_labels_fails(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(make(tmp_path, {"a.xhtml": "<p>one</p>", "b.xhtml": "<p>two</p>"}), capsys)
    code, doc = run_cli(["page", job, "--label", "5"], capsys)
    assert code == 1
    assert doc["error"] == "this EPUB has no printed page labels, so --label 5 cannot match"
    assert any(f"page {job} --page <n>" in line for line in doc["help"])


def test_label_that_no_page_has_fails_with_help(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["page", job, "--label", "99"], capsys)
    assert code == 1
    assert "99" in doc["error"]
    assert any("--page" in line for line in doc["help"])


def test_a_cut_label_view_continues_with_next(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = '<span epub:type="pagebreak" title="7"/>' + "".join(
        f"<p>Paragraph {n}: {'word ' * 40}</p>" for n in range(30)
    )
    job = index(make(tmp_path, {"a.xhtml": body}), capsys)
    _, full = run_cli(["page", job, "--label", "7", "--max-tokens", "20000"], capsys)
    assert full["truncated"] is False
    seen: list[str] = []
    base = ["page", job, "--label", "7", "--max-tokens", "500"]
    argv = base
    outputs = 0
    for _ in range(40):
        _, doc = run_cli(argv, capsys)
        outputs += 1
        seen += [r["id"] for r in doc["blocks"]]
        if not doc["truncated"]:
            break
        argv = [*base, "--cursor", doc["next"]]
    assert outputs > 2
    assert seen == [r["id"] for r in full["blocks"]]
    assert len(seen) == 30


def test_page_cursor_continues_inside_an_epub_page(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code_block = "<pre>" + "\n".join(f"line {n} of the code" for n in range(300)) + "</pre>"
    job = index(make(tmp_path, {"a.xhtml": code_block}), capsys)
    _, first = run_cli(["page", job, "--page", "1", "--max-tokens", "500"], capsys)
    assert first["truncated"] is True
    _, second = run_cli(["page", job, "--page", "1", "--cursor", first["next"]], capsys)
    assert second["blocks"][0]["id"] == first["blocks"][0]["id"]
    assert second["blocks"][0]["cfi"] == first["blocks"][0]["cfi"]
    assert second["blocks"][0]["text"].startswith("line ")
    assert first["partial"]["block"] == second["blocks"][0]["id"]


def test_page_help_names_a_table_and_a_figure_without_boxes(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _, doc = run_cli(["page", job, "--page", "1"], capsys)
    help_text = "\n".join(doc["help"])
    assert "for its cells" in help_text
    assert "to copy its image file" in help_text
    assert "box per cell" not in help_text
    assert "render" not in help_text


# --- section, toc, search ------------------------------------------------------------------------


def test_section_rows_hold_the_block_label_and_a_cfi(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["section", job, "s2"], capsys)
    assert code == 0
    rows = doc["blocks"]
    assert list(rows[0]) == ["id", "page", "label", "kind", "cfi", "text"]
    assert [r["label"] for r in rows[:3]] == ["10", "10", "10"]
    assert [r["label"] for r in rows[3:]] == ["11"] * (len(rows) - 3)


def test_toc_shows_the_printed_label_of_a_section(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _, doc = run_cli(["toc", job], capsys)
    labels = {s["title"]: s["label"] for s in doc["sections"]}
    assert labels == {"Chapter One": None, "Setup": "10", "Chapter Two": "11"}


def test_search_hit_holds_page_label_section_and_cfi(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["search", job, "noteref"], capsys)
    assert code == 0
    hit = doc["hits"][0]
    assert list(hit) == ["id", "kind", "page", "label", "section", "cfi", "cell", "snippet"]
    assert (hit["page"], hit["label"], hit["section"]) == (1, None, "s1")
    assert hit["cfi"] == "/6/2!/4/4"
    assert hit["cell"] == ""


def test_search_hit_in_a_table_names_its_cell_and_the_tables_cfi(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _, doc = run_cli(["search", job, "alpha"], capsys)
    hit = doc["hits"][0]
    assert hit["cell"] == "r2c1"
    assert hit["label"] == "11"
    assert hit["cfi"] == cfi_of(block_of(job, "table"))
    assert any("for its cells" in line for line in doc["help"])


# --- table ---------------------------------------------------------------------------------------


def test_table_head_has_a_cfi_and_cells_have_no_box(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    table = block_of(job, "table")
    code, doc = run_cli(["table", job, table["id"]], capsys)
    assert code == 0
    assert list(doc)[:7] == ["job", "file", "table", "page", "label", "cfi", "size"]
    assert doc["label"] == "11"
    assert doc["cfi"] == cfi_of(table)
    assert doc["size"] == "3x2"
    assert doc["name"] == "Table 1-1"
    assert list(doc["cells"][0]) == ["row", "col", "span", "text"]
    assert [c["text"] for c in doc["cells"]] == ["Tool", "Use", "Alpha", "first", "Beta", "second"]


def test_table_list_works_on_an_epub(job: str, capsys: pytest.CaptureFixture[str]) -> None:
    _, doc = run_cli(["table", job], capsys)
    assert doc["tables"][0]["columns"] == "Tool | Use"
    assert doc["tables"][0]["page"] == 1


# --- figure --------------------------------------------------------------------------------------


def test_figure_list_shows_the_image_entry_where_a_pdf_shows_a_size(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["figure", job], capsys)
    assert code == 0
    row = doc["figures"][0]
    assert list(row) == ["id", "page", "name", "graphics", "file", "caption"]
    assert row["file"] == "OEBPS/images/a.png"
    assert row["name"] == "Figure 1-1"
    assert doc["file"] == "book.epub"


def test_one_figure_shows_cfi_and_entry_not_box_and_size(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    figure = block_of(job, "figure")
    _, doc = run_cli(["figure", job, figure["id"]], capsys)
    assert list(doc)[:8] == ["job", "file", "figure", "page", "label", "cfi", "entry", "graphics"]
    assert doc["file"] == "book.epub"
    assert doc["entry"] == "OEBPS/images/a.png"
    assert doc["cfi"] == cfi_of(figure)
    assert doc["label"] == "11"
    assert doc["caption"]["text"] == "Figure 1-1. A cover"
    assert "image" not in doc
    assert any("--image` to copy its image file" in line for line in doc["help"])


def test_image_copy_is_byte_equal_and_reports_type_and_size(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    figure = block_of(job, "figure")
    code, doc = run_cli(["figure", job, figure["id"], "--image"], capsys)
    assert code == 0
    target = open_job(job).dir / "figures" / f"{figure['id']}.png"
    assert doc["image"] == str(target)
    assert doc["media_type"] == "image/png"
    assert doc["bytes"] == len(PNG)
    assert target.read_bytes() == PNG
    assert "dpi" not in doc
    assert "image_size" not in doc


def test_a_second_image_copy_rewrites_nothing(job: str, capsys: pytest.CaptureFixture[str]) -> None:
    figure = block_of(job, "figure")
    run_cli(["figure", job, figure["id"], "--image"], capsys)
    target = open_job(job).dir / "figures" / f"{figure['id']}.png"
    before = target.stat().st_mtime_ns
    code, _ = run_cli(["figure", job, figure["id"], "--image"], capsys)
    assert code == 0
    assert target.stat().st_mtime_ns == before


def test_out_names_another_file(
    job: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    figure = block_of(job, "figure")
    out = tmp_path / "elsewhere" / "cover.bin"
    code, doc = run_cli(["figure", job, figure["id"], "--image", "--out", str(out)], capsys)
    assert code == 0
    assert doc["image"] == str(out)
    assert out.read_bytes() == PNG
    assert not (open_job(job).dir / "figures").exists()


def test_dpi_is_a_usage_error_on_an_epub_job(job: str, capsys: pytest.CaptureFixture[str]) -> None:
    figure = block_of(job, "figure")
    code, doc = run_cli(["figure", job, figure["id"], "--image", "--dpi", "100"], capsys)
    assert code == 2
    assert doc["error"] == (
        "--dpi applies to PDF figures; an EPUB figure is copied as the image file it is"
    )
    assert not (open_job(job).dir / "figures").exists()


def test_a_moved_epub_names_the_stored_path_and_source_fixes_it(
    job: str, epub: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    figure = block_of(job, "figure")
    moved = epub.rename(tmp_path / "moved.epub")
    code, doc = run_cli(["figure", job, figure["id"], "--image"], capsys)
    assert code == 1
    assert str(epub) in doc["error"]
    assert any("--source <path>" in line for line in doc["help"])
    for flag in ("--source", "--pdf"):
        code, doc = run_cli(["figure", job, figure["id"], "--image", flag, str(moved)], capsys)
        assert code == 0
        assert doc["bytes"] == len(PNG)


def test_a_different_file_is_refused_before_it_is_opened(
    job: str, epub: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    figure = block_of(job, "figure")
    epub.write_bytes(b"not the indexed file")
    code, doc = run_cli(["figure", job, figure["id"], "--image"], capsys)
    assert code == 1
    assert "differs from the indexed one" in doc["error"]
    assert (
        hashlib.sha256(b"not the indexed file").hexdigest()
        != open_job(job).manifest()["source"]["sha256"]
    )


def test_a_drawing_has_no_image_file(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(make(tmp_path, {"a.xhtml": DRAWING}), capsys)
    figure = block_of(job, "figure")
    assert figure.get("figure", {}).get("graphics") == "drawing"
    code, doc = run_cli(["figure", job, figure["id"], "--image"], capsys)
    assert code == 1
    assert doc["error"] == "this figure has no image file (an inline drawing)"
    _, listed = run_cli(["figure", job], capsys)
    assert listed["figures"][0]["file"] == ""
    _, one = run_cli(["figure", job, figure["id"]], capsys)
    assert "entry" not in one
    _, page = run_cli(["page", job, "--page", "1"], capsys)
    assert page["blocks"][-1]["text"] == "figure (drawing), no caption"


def test_a_figure_row_on_a_page_names_the_image_entry(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    _, doc = run_cli(["page", job, "--page", "1"], capsys)
    row = next(r for r in doc["blocks"] if r["kind"] == "figure")
    assert row["text"] == "figure OEBPS/images/a.png (image), Figure 1-1"


def test_image_of_a_block_that_is_no_figure_is_refused_as_before(
    job: str, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["figure", job, block_of(job, "table")["id"], "--image"], capsys)
    assert code == 1
    assert "not a figure" in doc["error"]


def test_the_epub_is_read_only_for_the_copy(
    job: str, epub: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_cli(["figure", job, block_of(job, "figure")["id"], "--image"], capsys)
    stale = epub.with_name("gone.epub")
    epub.rename(stale)
    for argv in (["toc", job], ["page", job, "--page", "1"], ["figure", job], ["table", job]):
        assert run_cli(argv, capsys)[0] == 0


# --- view helpers --------------------------------------------------------------------------------


def test_locator_fields_gives_a_cfi_for_an_epub_block_and_a_box_for_a_pdf_block() -> None:
    pdf = make_block(1, 0, "text", bbox=(72.04, 100, 360.5, 112.25))
    assert locator_fields(pdf) == {"bbox": "72,100,360.5,112.2"}
    assert locator_fields(pdf, (1, 2, 3, 4)) == {"bbox": "1,2,3,4"}
    epub = make_block(1, 0, "text")
    epub["bbox"] = []
    epub["loc"] = {"href": "a.xhtml", "cfi": "/6/2!/4/2", "label": "7"}
    assert locator_fields(epub) == {"cfi": "/6/2!/4/2"}
    assert locator_fields(epub, ()) == {"cfi": "/6/2!/4/2"}


def test_block_label_is_the_blocks_own_on_an_epub_job() -> None:
    pdf = make_block(3, 0, "text")
    assert block_label(pdf, {3: "iii"}) == "iii"
    assert block_label(pdf, {}) is None
    epub = make_block(3, 0, "text")
    epub["loc"] = {"href": "a.xhtml", "cfi": "/6/2!/4/2", "label": "12"}
    assert block_label(epub, {3: "iii"}) == "12"
    epub["loc"] = {"href": "a.xhtml", "cfi": "/6/2!/4/2", "label": None}
    assert block_label(epub, {3: "iii"}) is None


def test_a_book_without_tables_or_figures_does_not_send_the_agent_to_index_a_pdf(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(make(tmp_path, {"a.xhtml": "<p>plain</p>"}), capsys)
    for command, noun in (("table", "tables"), ("figure", "figures")):
        code, doc = run_cli([command, job], capsys)
        assert code == 0
        assert doc["message"].startswith(f"0 {noun} found")
        assert not any("index <pdf>" in line for line in doc["help"])
