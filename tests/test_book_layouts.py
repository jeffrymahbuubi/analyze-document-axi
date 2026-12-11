"""A synthetic book laid out like the real ones: chapter-only bookmarks named like files, numbered
sub-headings, running heads that end in the page number, a figure whose labels are large text.

Everything goes through `index` and the lookup commands; the structure rules are tested apart in
`test_furniture.py`, `test_headings.py`, `test_sections.py` and `test_subsections.py`.
"""

from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi.store import open_job
from helpers import Text, make_pdf, run_cli

PAGES = 10
TOC = [(1, "1_Basics", 1), (1, "2_Tools", 6)]
# One distinct title per page: the repeating-text rule cannot see these heads, only the
# own-number rule can. Each head is one run that ends in the physical page number.
HEAD_WORDS = [
    "Setup",
    "Usage",
    "Flags",
    "Output",
    "Errors",
    "Install",
    "Config",
    "Plugins",
    "Scripts",
    "Limits",
]
# page -> (x, baseline y, text, font, size): chapter and numbered section headings.
HEADINGS = {
    1: [(72, 100, "1 Basics", "hebo", 18)],
    2: [(72, 200, "1.1 Setup", "hebo", 14), (72, 250, "1. Open the file", "hebo", 10)],
    3: [(72, 200, "1.2 Usage", "hebo", 14)],
    4: [(72, 200, "1.2.1 Flags", "hebo", 12)],
    6: [(72, 100, "2 Tools", "hebo", 18), (72, 250, "2.1 Install", "hebo", 14)],
    8: [(72, 200, "2.2", "hebo", 14), (72, 218, "Config", "hebo", 14)],  # label on its own line
}
CHAPTER_IDS = ["s1", "s5"]
SECTIONS = [
    # id, title, level, parent, anchor, page
    ("s1", "1_Basics", 1, None, "matched", 1),
    ("s2", "1.1 Setup", 2, "s1", "heading", 2),
    ("s3", "1.2 Usage", 2, "s1", "heading", 3),
    ("s4", "1.2.1 Flags", 3, "s3", "heading", 4),
    ("s5", "2_Tools", 1, None, "matched", 6),
    ("s6", "2.1 Install", 2, "s5", "heading", 6),
    ("s7", "2.2 Config", 2, "s5", "heading", 8),
]
FIGURE_PAGE = 3
FIGURE_LABELS = ("A B C . D E .", "7.4")


def _book(path: Path) -> Path:
    pages: list[list[Text]] = []
    for n in range(1, PAGES + 1):
        runs = [Text(72, 40, f"{HEAD_WORDS[n - 1]} {n}", size=8)]
        runs += [Text(x, y, text, font, size) for x, y, text, font, size in HEADINGS.get(n, [])]
        # four paragraphs of three lines each, a blank line apart, so a page holds four blocks
        runs += [
            Text(72, 300 + 14 * i + 14 * (i // 3), f"Body line {i} of page {n} is plain prose.")
            for i in range(12)
        ]
        if n == FIGURE_PAGE:
            runs += [
                Text(72, 120, FIGURE_LABELS[0], size=16),
                Text(72, 150, FIGURE_LABELS[1], size=16),
            ]
        pages.append(runs)
    return make_pdf(path, pages, toc=TOC)


def _index(pdf: Path, capsys: pytest.CaptureFixture[str], *flags: str) -> dict[str, Any]:
    code, summary = run_cli(["index", str(pdf), *flags], capsys)
    assert code == 0
    return summary


def _toc(job: str, capsys: pytest.CaptureFixture[str]) -> dict[str, Any]:
    code, toc = run_cli(["toc", job, "--fields", "parent,anchor,blocks", "--limit", "50"], capsys)
    assert code == 0
    return toc


def _chain(job: str, section: str, capsys: pytest.CaptureFixture[str]) -> list[str]:
    """Block ids of a section followed through its cursors with a small budget."""
    command = ["section", job, section, "--max-tokens", "800"]
    code, doc = run_cli(command, capsys)
    assert code == 0
    ids = [str(row["id"]) for row in doc["blocks"]]
    calls = 1
    while doc.get("next"):
        code, doc = run_cli([*command, "--cursor", doc["next"]], capsys)
        assert code == 0
        ids += [str(row["id"]) for row in doc["blocks"]]
        calls += 1
        assert calls < 100
    assert calls > 1  # the section really needed its cursors
    return ids


def test_book_gets_chapters_and_numbered_subsections(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    summary = _index(_book(tmp_path / "book.pdf"), capsys)
    assert summary["toc_source"] == "bookmarks+headings"
    assert summary["sections"] == len(SECTIONS)
    assert summary["furniture_blocks"] == PAGES  # one running head per page, none missed

    toc = _toc(summary["job"], capsys)
    assert toc["toc_source"] == "bookmarks+headings"
    assert toc["count"] == f"{len(SECTIONS)} of {len(SECTIONS)} total"
    rows = {row["id"]: row for row in toc["sections"]}
    assert list(rows) == [s[0] for s in SECTIONS]
    for sid, title, level, parent, anchor, page in SECTIONS:
        row = rows[sid]
        assert (row["title"], row["level"], row["parent"], row["anchor"], row["page"]) == (
            title,
            level,
            parent,
            anchor,
            page,
        )
    assert "1. Open the file" not in [row["title"] for row in toc["sections"]]  # not a subsection
    assert {row["anchor"] for sid, row in rows.items() if sid in CHAPTER_IDS} == {"matched"}
    # a chapter counts its subsections: chapter 1 runs from its heading to chapter 2's
    assert rows["s1"]["blocks"] > rows["s3"]["blocks"] > rows["s4"]["blocks"] > 0

    headings = {b["text"]: b for b in open_job(summary["job"]).blocks() if b["kind"] == "heading"}
    assert headings["2.2 Config"]["lines"] == 1  # number and title were two lines of one block
    assert headings["1. Open the file"]["level"] == 1  # a heading block, but no section

    _, chapters = run_cli(["toc", summary["job"], "--depth", "1"], capsys)
    assert [row["id"] for row in chapters["sections"]] == CHAPTER_IDS


def test_running_heads_are_hidden_counted_and_never_headings(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = _index(_book(tmp_path / "book.pdf"), capsys)["job"]
    for n in range(1, PAGES + 1):
        head = f"{HEAD_WORDS[n - 1]} {n}"
        _, hidden = run_cli(["page", job, "--page", str(n)], capsys)
        assert hidden["hidden_furniture"] == 1
        assert head not in [str(b["text"]) for b in hidden["blocks"]]
        assert any("--furniture" in line for line in hidden["help"])
        _, shown = run_cli(["page", job, "--page", str(n), "--furniture"], capsys)
        assert "hidden_furniture" not in shown
        by_text = {str(b["text"]): b for b in shown["blocks"]}
        assert by_text[head]["kind"] == "header"
    blocks = open_job(job).blocks()
    marked = [b for b in blocks if b["furniture"]]
    assert [b["furniture"] for b in marked] == ["header"] * PAGES
    assert not [b for b in marked if b["kind"] == "heading" or b["level"] is not None]


def test_figure_labels_are_text_and_start_no_section(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = _index(_book(tmp_path / "book.pdf"), capsys)["job"]
    _, page = run_cli(["page", job, "--page", str(FIGURE_PAGE)], capsys)
    labels = [b for b in page["blocks"] if str(b["text"]) in FIGURE_LABELS]
    assert [str(b["text"]) for b in labels] == list(FIGURE_LABELS)
    assert {b["kind"] for b in labels} == {"text"}
    toc = _toc(job, capsys)
    titles = [str(row["title"]) for row in toc["sections"]]
    assert not [t for t in titles if any(label in t for label in FIGURE_LABELS)]
    headings = [b["text"] for b in open_job(job).blocks() if b["kind"] == "heading"]
    assert not [t for t in headings if t in FIGURE_LABELS]


def test_index_force_gives_the_same_sections(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    pdf = _book(tmp_path / "book.pdf")
    first = _index(pdf, capsys)
    before = open_job(first["job"]).sections()
    again = _index(pdf, capsys, "--force")
    assert again["reused"] is False
    assert again["job"] == first["job"]
    assert open_job(again["job"]).sections() == before
    assert [(s["id"], s["title"], s["start"], s["end"]) for s in before][:2] == [
        ("s1", "1_Basics", before[0]["start"], before[0]["end"]),
        ("s2", "1.1 Setup", before[1]["start"], before[1]["end"]),
    ]


def test_cursors_of_the_largest_chapter_return_every_block_once(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = _index(_book(tmp_path / "book.pdf"), capsys)["job"]
    stored = open_job(job)
    sections = {s["id"]: s for s in stored.sections()}
    chapter = max(CHAPTER_IDS, key=lambda sid: sections[sid]["end"] - sections[sid]["start"])
    start, end = sections[chapter]["start"], sections[chapter]["end"]
    expected = [b["id"] for b in stored.blocks()[start:end] if not b["furniture"]]
    ids = _chain(job, chapter, capsys)
    assert ids == expected
    assert len(set(ids)) == len(ids)
    assert len(ids) > 20  # five pages of paragraphs and headings, subsections included
