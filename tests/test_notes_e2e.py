"""Footnotes and reference lists end to end (add-footnotes-references): `index` through `redact`.

Three invented PDFs, drawn with `make_pdf(raised(...), note_line(...))`. A paper has a paragraph
with two raised marks over a footnote block that holds both notes, then a two-column reference
list with an entry that continues in the next column and an appendix heading after it. A second
file has a labelled list in which one MuPDF block holds several entries. A third has an entry with
an email address for redaction. An EPUB shows the empty state. Every command runs in process
through `cli.run`; outputs are compared before and after the PDF is deleted.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import re
from pathlib import Path
from typing import Any

import pytest
import toon_format

from analyze_document_axi import cli
from analyze_document_axi.contracts import Block
from analyze_document_axi.store import open_job
from epub_helpers import make_epub
from helpers import Text, make_pdf, note_line, raised

SENTENCE = "The method was applied to a small sample of invented documents."
SHORT = "The method was applied to a small sample."
LEFT, RIGHT = 40, 230
EMAIL = "kim.sample@example.com"
Capsys = pytest.CaptureFixture[str]
NOTE_CITATION = re.compile(r"note (\S+) \[p(\d+) ([0-9a-f]+)\]")


def call(argv: list[str], capsys: Capsys) -> tuple[int, str, dict[str, Any]]:
    """Run the CLI; returns the exit code, the raw stdout and stdout decoded as TOON."""
    code = cli.run(argv)
    out = capsys.readouterr().out
    return code, out, toon_format.loads(out.strip()) if out.strip() else {}


def index(pdf: Path, capsys: Capsys) -> dict[str, Any]:
    code, _, summary = call(["index", str(pdf)], capsys)
    assert code == 0
    return summary


def body(x: float, y: float, rows: int, text: str = SENTENCE) -> list[Text]:
    return [Text(x, y + 12 * i, text) for i in range(rows)]


def entry(x: float, y: float, first: str, rest: str) -> list[Text]:
    """A reference entry with a hanging indent: MuPDF reads the two lines as two blocks."""
    return [Text(x, y, first, size=9), Text(x + 12, y + 10, rest, size=9)]


def paper_pdf(path: Path) -> Path:
    """Page 1: two marks in one paragraph and one block of two notes. Page 2: a two-column list."""
    one = [Text(72, 60, "Introduction", "hebo", 14), *body(72, 90, 6)]
    one += raised(72, 170, "Tokens were counted twice.", "1", after=" Then merged.")
    one += raised(72, 182, "Costs rose by a third", "2", after=" in the second year.")
    one += body(72, 200, 4)
    one += note_line(72, 560, "1", "The count excludes padding.")
    one += [Text(72, 569, "It was checked by hand.", size=8)]
    one += note_line(72, 578, "2", "Costs are given in euros.")
    two = [Text(LEFT, 50, "References", "hebo", 14)]
    two += entry(LEFT, 80, "Anna Berg and Carl Dahl. 2019. Counting tokens.", "In Proceedings.")
    two += entry(LEFT, 106, "Dana Evers. 2020. Merging corpora. Journal", "of Invented Results.")
    two += [Text(LEFT, 560, "Erin Foss, Gus Hale, and Ida Joy. 2021. A", size=9)]  # column break
    two += [Text(RIGHT + 12, 50, "study of notes. Technical report.", size=9)]
    two += entry(RIGHT, 76, "Hugo Imre. 2022. Linking marks. Nowhere", "Press, Invented City.")
    two += entry(RIGHT, 102, "Jana Kern and Lars Moll. 2022. Scaling", "reference lists.")
    two += [Text(RIGHT, 160, "Appendix A", "hebo", 14), *body(RIGHT, 185, 3, SHORT)]
    return make_pdf(path, [one, two])


def labelled_pdf(path: Path, entries: tuple[str, ...]) -> Path:
    """Body text, then a `References` heading and one block of labelled entries."""
    runs = [Text(72, 60, "Method", "hebo", 14), *body(72, 90, 8)]
    runs += [Text(72, 220, "References", "hebo", 14)]
    runs += [Text(72, 250 + 10 * i, line, size=9) for i, line in enumerate(entries)]
    return make_pdf(path, [runs])


LABELLED = (
    "[1] Anna Berg. 2018. Counting tokens. Journal of",
    "Invented Results, 3:1-9.",
    "[2] Dana Evers. 2020. Merging corpora. Nowhere Press.",
    f"[3] Kim Sample. 2021. Reachable authors. Write to {EMAIL}.",
)


def blocks_of(summary: dict[str, Any]) -> list[Block]:
    return open_job(str(summary["job"])).blocks()


# --- the paper -----------------------------------------------------------------------------------


def test_index_counts_footnotes_and_entries(home: Path, tmp_path: Path, capsys: Capsys) -> None:
    summary = index(paper_pdf(tmp_path / "paper.pdf"), capsys)
    assert summary["footnote_blocks"] == 1
    assert summary["reference_entries"] == 5


def test_page_shows_the_notes_and_their_links(home: Path, tmp_path: Path, capsys: Capsys) -> None:
    job = index(paper_pdf(tmp_path / "paper.pdf"), capsys)["job"]
    code, _, page = call(["page", job, "--page", "1"], capsys)
    assert code == 0
    rows = {r["id"]: r for r in page["blocks"]}
    footnote = next(r for r in rows.values() if r["kind"] == "footnote")
    assert footnote["text"].startswith("1The count excludes padding.")
    paragraph = next(r for r in rows.values() if "Tokens were counted twice.1" in r["text"])
    assert "a third2 in the second year." in paragraph["text"]  # the marks stay in the text
    assert [(n["block"], n["marker"], n["note"]) for n in page["notes"]] == [
        (paragraph["id"], "1", footnote["id"]),
        (paragraph["id"], "2", footnote["id"]),
    ]
    code, _, second = call(["page", job, "--page", "2"], capsys)
    assert code == 0 and "notes" not in second
    kinds = [r["kind"] for r in second["blocks"]]
    assert kinds.count("reference") == 10
    assert kinds[-2:] == ["heading", "text"]  # the appendix is no part of the list


def test_section_shows_the_same_links(home: Path, tmp_path: Path, capsys: Capsys) -> None:
    job = index(paper_pdf(tmp_path / "paper.pdf"), capsys)["job"]
    code, _, section = call(["section", job, "s1"], capsys)
    assert code == 0
    assert [n["marker"] for n in section["notes"]] == ["1", "2"]
    assert {r["kind"] for r in section["blocks"]} == {"heading", "text", "footnote"}


def test_search_by_kind(home: Path, tmp_path: Path, capsys: Capsys) -> None:
    job = index(paper_pdf(tmp_path / "paper.pdf"), capsys)["job"]
    _, _, notes = call(["search", job, "costs", "--kind", "footnote"], capsys)
    assert [h["kind"] for h in notes["hits"]] == ["footnote"]
    _, _, every = call(["search", job, "costs"], capsys)
    assert {h["kind"] for h in every["hits"]} == {"text", "footnote"}
    _, _, refs = call(["search", job, "marks", "--kind", "reference"], capsys)
    assert [h["kind"] for h in refs["hits"]] == ["reference"]
    code, _, bad = call(["search", job, "x", "--kind", "figure"], capsys)
    assert code == 2 and "footnote" in bad["error"] and "reference" in bad["error"]


def test_reference_list_over_a_column_break(home: Path, tmp_path: Path, capsys: Capsys) -> None:
    job = index(paper_pdf(tmp_path / "paper.pdf"), capsys)["job"]
    code, _, listed = call(["reference", job], capsys)
    assert code == 0 and listed["count"] == "5 of 5 total"
    rows = listed["entries"]
    assert [r["n"] for r in rows] == [1, 2, 3, 4, 5]
    assert (
        rows[2]["text"]
        == "Erin Foss, Gus Hale, and Ida Joy. 2021. A study of notes. Technical report."
    )
    assert [r["page"] for r in rows] == [2] * 5


def test_reference_by_author_and_year(home: Path, tmp_path: Path, capsys: Capsys) -> None:
    job = index(paper_pdf(tmp_path / "paper.pdf"), capsys)["job"]
    for citation, number in (
        ("(Berg et al., 2019)", 1),
        ("Imre 2022", 4),
        ("Kern and Moll 2022", 5),
    ):
        code, _, found = call(["reference", job, citation], capsys)
        assert code == 0 and found["by"] == "author-year"
        assert [r["n"] for r in found["entries"]] == [number]
    code, _, none = call(["reference", job, "Knuth", "1984"], capsys)
    assert code == 0 and none["message"] == "0 of 5 reference entries match Knuth 1984"
    assert any("search" in line and "Knuth" in line for line in none["help"])
    code, _, usage = call(["reference", job, "see below"], capsys)
    assert code == 2 and "cannot read a citation" in usage["error"]


def test_a_number_finds_nothing_in_a_list_without_labels(
    home: Path, tmp_path: Path, capsys: Capsys
) -> None:
    job = index(paper_pdf(tmp_path / "paper.pdf"), capsys)["job"]
    code, _, found = call(["reference", job, "[3]"], capsys)
    assert code == 0 and found["by"] == "label"
    assert found["message"].endswith("(the entries of this document have no labels)")


def test_export_notes_and_every_note_citation_resolves(
    home: Path, tmp_path: Path, capsys: Capsys
) -> None:
    summary = index(paper_pdf(tmp_path / "paper.pdf"), capsys)
    job, pack = summary["job"], tmp_path / "pack"
    assert call(["export", job, "--out", str(pack)], capsys)[0] == 0
    overview = (pack / "index.md").read_text(encoding="utf-8")
    assert "- Footnotes: 1, reference entries: 5" in overview
    assert f"reference {job} <citation>" in overview
    text = "\n".join(p.read_text(encoding="utf-8") for p in sorted((pack / "parts").glob("*.md")))
    assert "footnote 1, 2\n1The count excludes padding." in text
    assert re.search(r"\] reference 1\nAnna Berg", text)
    assert re.search(r"\] reference 3\nErin Foss", text)
    links = NOTE_CITATION.findall(text)
    assert [m for m, _, _ in links] == ["1", "2"]
    kinds = {b["id"]: (b["kind"], b["page"]) for b in blocks_of(summary)}
    for _, page, ident in links:
        assert kinds[ident] == ("footnote", int(page))


def test_lookups_do_not_need_the_pdf(home: Path, tmp_path: Path, capsys: Capsys) -> None:
    pdf = paper_pdf(tmp_path / "paper.pdf")
    job = index(pdf, capsys)["job"]
    argvs = [["page", job, "--page", "1"], ["reference", job], ["reference", job, "Imre 2022"]]
    before = [call(argv, capsys)[1] for argv in argvs]
    pdf.unlink()
    assert [call(argv, capsys)[1] for argv in argvs] == before


# --- labelled lists, redaction, EPUB -------------------------------------------------------------


def test_labelled_entries_share_one_block(home: Path, tmp_path: Path, capsys: Capsys) -> None:
    summary = index(labelled_pdf(tmp_path / "labelled.pdf", LABELLED), capsys)
    assert summary["reference_entries"] == 3
    one_block = [b for b in blocks_of(summary) if len(b.get("reference", {}).get("starts", [])) > 1]
    assert one_block  # several entries start in one MuPDF block
    job = summary["job"]
    code, _, listed = call(["reference", job], capsys)
    assert code == 0 and [r["label"] for r in listed["entries"]] == ["1", "2", "3"]
    code, _, first = call(["reference", job, "[1]"], capsys)
    assert code == 0 and first["by"] == "label"
    assert [r["text"] for r in first["entries"]] == [
        "[1] Anna Berg. 2018. Counting tokens. Journal of Invented Results, 3:1-9."
    ]
    code, _, bare = call(["reference", job, "2"], capsys)
    assert [r["n"] for r in bare["entries"]] == [2]
    code, _, none = call(["reference", job, "[9]"], capsys)
    assert code == 0 and none["message"] == "0 of 3 reference entries match [9]"


def test_redacted_job_lists_redacted_entries(home: Path, tmp_path: Path, capsys: Capsys) -> None:
    job = index(labelled_pdf(tmp_path / "labelled.pdf", LABELLED), capsys)["job"]
    code, _, redacted = call(["redact", job], capsys)
    assert code == 0
    code, out, listed = call(["reference", redacted["redacted_job"]], capsys)
    assert code == 0 and listed["count"] == "3 of 3 total"
    assert EMAIL not in out and "<EMAIL" in listed["entries"][2]["text"]
    assert listed["entries"][0]["text"].startswith("[1] Anna Berg.")


def test_epub_has_no_reference_entries(home: Path, tmp_path: Path, capsys: Capsys) -> None:
    book = make_epub(
        tmp_path / "book.epub",
        {
            "one.xhtml": (
                "<h1>One</h1><p>Some text of the book.</p><h2>References</h2>"
                "<p>[1] Anna Berg. 2018. Counting tokens.</p>"
            )
        },
    )
    summary = index(book, capsys)
    assert summary["footnote_blocks"] == 0 and summary["reference_entries"] == 0
    code, _, listed = call(["reference", summary["job"]], capsys)
    assert code == 0 and listed["message"].startswith("0 reference entries found")
    assert "Reference lists are recognised in PDF files only" in listed["help"]
    pack = tmp_path / "pack"
    assert call(["export", summary["job"], "--out", str(pack)], capsys)[0] == 0
    overview = (pack / "index.md").read_text(encoding="utf-8")
    assert "Footnotes:" not in overview and "reference" not in overview.replace("references", "")
