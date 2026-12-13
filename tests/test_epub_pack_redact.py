"""The export pack and `redact` on a job made by `index` of an EPUB. Invented books only."""

import json
import re
import subprocess
import sys
from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi.commands.redact import not_checked_lines
from analyze_document_axi.contracts import Block, doc_info, source_format
from analyze_document_axi.pack.render import CITATION
from analyze_document_axi.redact.layout import beside_of
from analyze_document_axi.store import open_job
from epub_helpers import make_epub
from helpers import make_block, run_cli

PNG = b"\x89PNG\r\n\x1a\n" + bytes(range(256))
FIG = (
    '<figure><img src="images/a.png" alt=""/><figcaption>Figure 4-1. A cover</figcaption></figure>'
)
TABLE = (
    "<table><thead><tr><th>Tool</th><th>Use</th></tr></thead>"
    "<tbody><tr><td>Alpha</td><td>first</td></tr><tr><td>Beta</td><td>second</td></tr></tbody></table>"
)
EMAIL = "jane.sample@example.com"


def labelled_chapter(first: int, last: int) -> str:
    """One paragraph per printed page `first` to `last`, each after its page-break marker."""
    return "".join(
        f'<span epub:type="pagebreak" title="{n}" id="p{n}"/><p>Text of printed page {n}.</p>'
        for n in range(first, last + 1)
    )


def make(tmp_path: Path, docs: dict[str, str], name: str = "book.epub") -> Path:
    return make_epub(tmp_path / name, docs, files={"OEBPS/images/a.png": PNG})


def index(path: Path, capsys: pytest.CaptureFixture[str]) -> str:
    code, doc = run_cli(["index", str(path)], capsys)
    assert code == 0
    return str(doc["job"])


def export(job: str, out: Path, capsys: pytest.CaptureFixture[str], *extra: str) -> dict[str, str]:
    code, _ = run_cli(["export", job, "--out", str(out), *extra], capsys)
    assert code == 0
    return {
        str(p.relative_to(out)).replace("\\", "/"): p.read_text(encoding="utf-8")
        for p in sorted(out.rglob("*"))
        if p.is_file()
    }


def block_of(job: str, kind: str) -> Block:
    return next(b for b in open_job(job).blocks() if b["kind"] == kind)


# --- the pack ------------------------------------------------------------------------------------


@pytest.fixture
def printed(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> str:
    docs = {"a.xhtml": labelled_chapter(1, 30), "b.xhtml": labelled_chapter(31, 92)}
    return index(make(tmp_path, docs), capsys)


def test_every_block_has_a_citation_and_each_printed_page_has_a_line(
    printed: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pack = export(printed, tmp_path / "pack", capsys)
    parts = "\n".join(text for name, text in pack.items() if name.startswith("parts/"))
    blocks = open_job(printed).blocks()
    assert len(CITATION.findall(parts)) == len(blocks) == 92
    assert len(re.findall(r"<!-- printed page \S+ -->", parts)) == 92
    assert "<!-- printed page 1 -->\n[p1 " in parts
    assert "<!-- printed page 31 -->\n[p2 " in parts
    assert "= printed page" not in parts


def test_a_printed_page_line_comes_before_the_first_block_of_that_page(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = (
        '<span epub:type="pagebreak" title="8"/><p>One.</p><p>Two.</p>'
        '<span epub:type="pagebreak" title="9"/><p>Three.</p>'
    )
    job = index(make(tmp_path, {"a.xhtml": "<p>Front.</p>" + body}), capsys)
    part = export(job, tmp_path / "pack", capsys)["parts/001.md"]
    lines = part.splitlines()
    for label, text in (("8", "One."), ("9", "Three.")):
        at = lines.index(f"<!-- printed page {label} -->")
        assert lines[at + 1].startswith("[p1 ")
        assert lines[at + 2] == text
    assert part.count("printed page") == 2  # the block before the first marker has none


def test_the_figure_line_names_the_image_entry_and_the_caption(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(make(tmp_path, {"a.xhtml": "<h1>One</h1><p>x</p>" + FIG}), capsys)
    figure, caption = block_of(job, "figure"), block_of(job, "caption")
    part = export(job, tmp_path / "pack", capsys)["parts/001.md"]
    assert (
        f"[p1 {figure['id']}] figure OEBPS/images/a.png (image); "
        f"Figure 4-1, caption [p1 {caption['id']}]\n"
    ) in part
    assert " pt" not in part


def test_a_drawing_has_no_image_entry_in_its_line(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    svg = '<p><svg xmlns="http://www.w3.org/2000/svg" width="4" height="4"><rect/></svg></p>'
    job = index(make(tmp_path, {"a.xhtml": "<h1>One</h1>" + svg}), capsys)
    figure = block_of(job, "figure")
    part = export(job, tmp_path / "pack", capsys)["parts/001.md"]
    assert f"[p1 {figure['id']}] figure (drawing); no caption\n" in part


def test_index_md_says_the_source_is_an_epub_and_what_p_n_is(
    printed: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    index_md = export(printed, tmp_path / "pack", capsys)["index.md"]
    assert "- Source: EPUB with 2 content documents" in index_md
    assert "`p<n>` in a citation is the n-th content document" in index_md
    assert "not a printed page" in index_md
    assert "- Pages:" not in index_md
    assert "PDF" not in index_md
    assert "copies a figure's image file" in index_md
    assert "`<!-- printed page <label> -->`" in index_md


def test_a_citation_of_the_pack_is_found_by_page_lookup(
    printed: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pack = export(printed, tmp_path / "pack", capsys)
    parts = "\n".join(text for name, text in pack.items() if name.startswith("parts/"))
    cited = {(int(p), i) for p, i, _, _ in CITATION.findall(parts)}
    for page in (1, 2):
        _, doc = run_cli(["page", printed, "--page", str(page), "--max-tokens", "20000"], capsys)
        assert {(page, r["id"]) for r in doc["blocks"]} <= cited


def test_table_rows_are_cited_by_cell(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(make(tmp_path, {"a.xhtml": "<h1>One</h1>" + TABLE}), capsys)
    table = block_of(job, "table")
    part = export(job, tmp_path / "pack", capsys)["parts/001.md"]
    assert f"[p1 {table['id']}] table 3x2, 1 header row\n" in part
    assert "| r2 | Alpha | first |" in part


def test_exporting_twice_rewrites_no_file(
    printed: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "pack"
    first = export(printed, out, capsys)
    stamps = {p: p.stat().st_mtime_ns for p in out.rglob("*") if p.is_file()}
    code, doc = run_cli(["export", printed, "--out", str(out)], capsys)
    assert code == 0
    assert (doc["status"], doc["written"], doc["removed"]) == ("already up to date", 0, 0)
    assert stamps == {p: p.stat().st_mtime_ns for p in out.rglob("*") if p.is_file()}
    assert export(printed, out, capsys) == first


def test_the_pack_manifest_names_the_source_and_its_content_documents(
    printed: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    export(printed, tmp_path / "pack", capsys)
    manifest = json.loads((tmp_path / "pack" / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["source"]["name"] == "book.epub"
    assert manifest["source"]["pages"] == 2
    assert manifest["extract_schema"] == 1


def test_a_part_stays_within_the_cap(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    body = "<h1>Long</h1>" + "".join(f"<p>Paragraph {n}: {'word ' * 60}</p>" for n in range(120))
    job = index(make(tmp_path, {"a.xhtml": body}), capsys)
    pack = export(job, tmp_path / "pack", capsys, "--max-part-tokens", "2000")
    parts = [t for n, t in pack.items() if n.startswith("parts/")]
    assert len(parts) >= 2
    assert all(len(t) / 4 <= 2000 + 1 for t in parts)
    cited = "\n".join(parts)
    assert len(CITATION.findall(cited)) == len(open_job(job).blocks())


# --- redact --------------------------------------------------------------------------------------


@pytest.fixture
def secret(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> str:
    docs = {
        "a.xhtml": (f"<h1>Contact</h1><p>Email: {EMAIL}</p><p>Plain text.</p>" + TABLE + FIG),
        "b.xhtml": f"<h1>More</h1><p>Write to {EMAIL} again.</p>",
    }
    return index(make(tmp_path, docs), capsys)


def redact(job: str, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    code, doc = run_cli(["redact", job], capsys)
    assert code == 0
    return doc


def test_a_labelled_value_in_a_paragraph_is_replaced(
    secret: str, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = redact(secret, capsys)
    target = str(doc["redacted_job"])
    _, page = run_cli(["page", target, "--page", "1"], capsys)
    assert page["blocks"][1]["text"] == "Email: <EMAIL_1>"
    _, page2 = run_cli(["page", target, "--page", "2"], capsys)
    assert page2["blocks"][1]["text"] == "Write to <EMAIL_1> again."
    _, found = run_cli(["search", target, "jane.sample"], capsys)
    assert found["message"] == "0 matches for jane.sample"


def test_the_redacted_job_answers_every_lookup_with_locators(
    secret: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    target = str(redact(secret, capsys)["redacted_job"])
    table, figure = block_of(target, "table"), block_of(target, "figure")
    for argv in (
        ["toc", target],
        ["page", target, "--page", "1"],
        ["section", target, "s1"],
        ["table", target],
        ["table", target, table["id"]],
        ["figure", target],
        ["figure", target, figure["id"]],
        ["search", target, "plain"],
    ):
        code, doc = run_cli(argv, capsys)
        assert code == 0, argv
        assert "bbox" not in json.dumps(doc)
    pack = export(target, tmp_path / "pack", capsys)
    assert EMAIL not in "".join(pack.values())
    assert "<EMAIL_1>" in pack["parts/001.md"]
    assert "Redacted copy" in pack["index.md"]


def test_the_redacted_manifest_is_an_epub_manifest_without_title_author_or_path(
    secret: str, capsys: pytest.CaptureFixture[str]
) -> None:
    source = open_job(secret).manifest()
    assert doc_info(source)["title"] == "Test Book"
    target = open_job(str(redact(secret, capsys)["redacted_job"]))
    manifest = target.manifest()
    assert source_format(manifest) == "epub"
    assert "pdf" not in manifest
    assert doc_info(manifest)["title"] is None
    assert doc_info(manifest)["author"] is None
    assert doc_info(manifest)["page_count"] == 2
    assert manifest["source"]["path"] == ""
    assert manifest["source"]["sha256"] == ""
    text = json.dumps(manifest)
    assert "Test Book" not in text
    assert "A. Writer" not in text
    assert str(secret) not in text.replace(manifest.get("redaction", {}).get("source_job", ""), "")


def test_the_output_names_what_an_epub_has_no_positions_for(
    secret: str, capsys: pytest.CaptureFixture[str]
) -> None:
    doc = redact(secret, capsys)
    lines = doc["not_checked"]
    assert lines[1] == "labels beside or above a value (an EPUB has no positions)"
    assert len(lines) == 4
    assert doc["self_check"].startswith("0 of ")
    assert EMAIL not in json.dumps(doc)
    help_text = "\n".join(doc["help"])
    assert "--pdf-out" not in help_text


def test_a_pdf_job_keeps_its_not_checked_lines() -> None:
    assert len(not_checked_lines(model=False)) == 3
    assert not any("positions" in line for line in not_checked_lines(model=False))
    assert not_checked_lines(model=False, positions=False)[1].endswith("(an EPUB has no positions)")
    assert not_checked_lines(model=False, short=2, positions=False)[-1].startswith("2 short values")


def test_pdf_out_is_refused_for_an_epub_job_and_nothing_is_written(
    secret: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    out = tmp_path / "out.pdf"
    before = sorted(p.name for p in (open_job(secret).dir.parent).iterdir())
    code, doc = run_cli(["redact", secret, "--pdf-out", str(out)], capsys)
    assert code == 1
    assert doc["error"] == f"--pdf-out needs a PDF job; job {secret} was indexed from an EPUB"
    assert any("needs a PDF source" in line for line in doc["help"])
    assert any(f"`analyze-document-axi redact {secret}`" in line for line in doc["help"])
    assert not out.exists()
    assert sorted(p.name for p in open_job(secret).dir.parent.iterdir()) == before
    assert not (open_job(secret).dir / "redaction.json").exists()


def test_a_bad_pdf_out_name_is_still_a_usage_error_first(
    secret: str, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, _ = run_cli(["redact", secret, "--pdf-out", str(tmp_path / "out.txt")], capsys)
    assert code == 2


def test_the_image_of_a_redacted_epub_job_is_refused(
    secret: str, capsys: pytest.CaptureFixture[str]
) -> None:
    target = str(redact(secret, capsys)["redacted_job"])
    code, doc = run_cli(["figure", target, block_of(target, "figure")["id"], "--image"], capsys)
    assert code == 1
    assert "is redacted" in doc["error"]
    assert not any("--pdf-out" in line for line in doc["help"])


def test_the_map_stays_in_the_source_job_and_holds_the_value(
    secret: str, capsys: pytest.CaptureFixture[str]
) -> None:
    target = str(redact(secret, capsys)["redacted_job"])
    assert (open_job(secret).dir / "redaction.json").is_file()
    assert not (open_job(target).dir / "redaction.json").exists()
    assert EMAIL not in "".join(
        p.read_text(encoding="utf-8") for p in open_job(target).dir.iterdir()
    )


def test_a_label_above_a_value_is_not_matched_without_positions(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    docs = {"a.xhtml": "<h1>Form</h1><p>Nama / Name</p><p>Budi Contoh Santoso</p>"}
    target = str(redact(index(make(tmp_path, docs), capsys), capsys)["redacted_job"])
    _, page = run_cli(["page", target, "--page", "1"], capsys)
    assert page["blocks"][2]["text"] == "Budi Contoh Santoso"


def test_lookups_export_and_redact_of_an_epub_load_no_pdf_library(
    secret: str, tmp_path: Path
) -> None:
    script = (
        "import sys\n"
        "from analyze_document_axi import cli\n"
        "job, figure, out = sys.argv[1:4]\n"
        "for argv in (['redact', job], ['page', job, '--page', '1'],\n"
        "             ['figure', job, figure, '--image'], ['export', job, '--out', out]):\n"
        "    assert cli.run(argv) == 0, argv\n"
        "assert 'pymupdf' not in sys.modules\n"
    )
    figure = block_of(secret, "figure")["id"]
    result = subprocess.run(  # noqa: S603
        [sys.executable, "-I", "-c", script, secret, figure, str(tmp_path / "pack")],
        capture_output=True,
        text=True,
        check=False,
    )
    assert result.returncode == 0, result.stderr


# --- the layout ---------------------------------------------------------------------------------


def form(*, boxes: bool) -> list[Block]:
    labels = make_block(
        1, 0, "Nama / Name\nNomor Rekening / Account Number", bbox=(72, 100, 212, 128)
    )
    values = make_block(1, 1, "Budi Contoh\n123456789", bbox=(250, 100, 380, 128))
    blocks = [labels, values]
    if not boxes:
        for block in blocks:
            block["bbox"] = []
    return blocks


def test_layout_pairs_labels_with_values_only_where_there_are_boxes() -> None:
    assert beside_of(form(boxes=True)) != {}
    assert beside_of(form(boxes=False)) == {}


def test_layout_skips_a_block_without_a_box_among_blocks_with_one() -> None:
    blocks = form(boxes=True)
    blocks.append(make_block(1, 2, "Nama / Name"))
    blocks[-1]["bbox"] = []
    assert beside_of(blocks) == beside_of(form(boxes=True))
