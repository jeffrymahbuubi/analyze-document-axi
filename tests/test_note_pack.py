"""Footnote, reference and note-link notes in the export pack (invented data only)."""

import json
import re
from pathlib import Path

from analyze_document_axi.contracts import Block, PageRecord
from analyze_document_axi.pack.build import DEFAULT_PART_TOKENS, MIN_PART_TOKENS, build_pack
from analyze_document_axi.pack.render import CITATION, render_block
from helpers import (
    make_block,
    make_caption_block,
    make_figure_block,
    make_footnote_block,
    make_job,
    make_reference_block,
    with_notes,
)

JOB = "0123456789abcdef"
BIN = "analyze-document-axi"


def _pages(count: int) -> list[PageRecord]:
    return [
        {"page": n, "label": None, "width": 432, "height": 648, "rotation": 0, "blocks": 1}
        for n in range(1, count + 1)
    ]


# --- footnote and reference notes ---------------------------------------------------------------


def test_footnote_block_names_its_markers() -> None:
    note = make_footnote_block(7, 4, "6 First note.\n7 Second note.", markers=["6", "7"])
    assert (
        render_block(note) == f"[p7 {note['id']}] footnote 6, 7\n6 First note.\n7 Second note.\n\n"
    )


def test_footnote_block_with_one_marker_and_a_sign() -> None:
    note = make_footnote_block(2, 4, "\u2020 A dagger note.", markers=["\u2020"])
    assert render_block(note).startswith(f"[p2 {note['id']}] footnote \u2020\n")


def test_reference_block_with_one_entry() -> None:
    block = make_reference_block(
        10, 1, "Doe, A. 2020. A paper.", entry=12, starts=[{"line": 0, "entry": 12, "label": None}]
    )
    assert render_block(block) == f"[p10 {block['id']}] reference 12\nDoe, A. 2020. A paper.\n\n"


def test_reference_block_that_continues_an_entry_without_a_start() -> None:
    block = make_reference_block(10, 1, "rest of the entry, 2020.", entry=9)
    assert render_block(block).startswith(f"[p10 {block['id']}] reference 9\n")


def test_reference_block_with_several_entries() -> None:
    block = make_reference_block(
        8,
        2,
        "the end of nine.\nTen, A. 2020. T.\nEleven, B. 2019. U.",
        entry=9,
        starts=[
            {"line": 1, "entry": 10, "label": None},
            {"line": 2, "entry": 11, "label": None},
        ],
    )
    assert render_block(block).startswith(f"[p8 {block['id']}] reference 9-11\n")


def test_labelled_entries_are_numbered_by_entry_not_by_label() -> None:
    block = make_reference_block(
        8,
        2,
        "[41] Ten, A. 2020. T.",
        entry=3,
        starts=[{"line": 0, "entry": 3, "label": "41"}],
    )
    assert render_block(block).startswith(f"[p8 {block['id']}] reference 3\n")


# --- note links ---------------------------------------------------------------------------------


def test_paragraph_with_a_mark_names_the_footnote_block() -> None:
    note = make_footnote_block(3, 5, "1 The note.", markers=["1"])
    host = with_notes(make_block(3, 0, "It ends with a claim.1 And goes on."), ("1", note))
    assert render_block(host) == (
        f"[p3 {host['id']}] note 1 [p3 {note['id']}]\nIt ends with a claim.1 And goes on.\n\n"
    )


def test_two_marks_to_one_footnote_block() -> None:
    note = make_footnote_block(17, 5, "8 One.\n9 Two.", markers=["8", "9"])
    host = with_notes(make_block(17, 0, "A claim.8 And another.9"), ("8", note), ("9", note))
    line = render_block(host).split("\n")[0]
    assert line == f"[p17 {host['id']}] note 8 [p17 {note['id']}]; note 9 [p17 {note['id']}]"


def test_cut_paragraph_keeps_its_notes_on_every_piece() -> None:
    note = make_footnote_block(3, 5, "1 The note.", markers=["1"])
    text = "\n".join(f"line {n}" for n in range(1, 53))
    host = with_notes(make_block(3, 0, text), ("1", note))
    first = render_block(host, 0, 40).split("\n")[0]
    second = render_block(host, 40, 52).split("\n")[0]
    link = f"note 1 [p3 {note['id']}]"
    assert first == f"[p3 {host['id']}] {link}; lines 1-40 of 52"
    assert second == f"[p3 {host['id']}] {link}; lines 41-52 of 52"


def test_caption_with_a_mark_has_the_note_link_before_the_caption_note() -> None:
    note = make_footnote_block(4, 5, "1 The note.", markers=["1"])
    caption = make_caption_block(
        4,
        0,
        "Figure 1: Loss curves.1",
        name="Figure 1",
        number="1",
        target="b7a1c0a97d33",
        target_page=4,
    )
    with_notes(caption, ("1", note))
    line = render_block(caption).split("\n")[0]
    assert line == (
        f"[p4 {caption['id']}] note 1 [p4 {note['id']}]; caption of figure [p4 b7a1c0a97d33]"
    )


def test_a_figure_line_is_unchanged() -> None:
    figure = make_figure_block(13, 0, bbox=(72, 72, 540, 648), graphics="image")
    assert render_block(figure) == (
        f"[p13 {figure['id']}] figure 468x576 pt (image); no caption\n\n"
    )


def test_a_plain_block_has_no_notes() -> None:
    block = make_block(1, 0, "Plain text.")
    assert render_block(block) == f"[p1 {block['id']}]\nPlain text.\n\n"


def test_every_note_citation_in_the_parts_resolves(home: Path) -> None:
    note = make_footnote_block(3, 2, "1 The note.\n2 Another.", markers=["1", "2"])
    blocks = [
        with_notes(make_block(3, 0, "A claim.1 And another.2"), ("1", note), ("2", note)),
        make_block(3, 1, "Plain paragraph."),
        note,
        make_reference_block(4, 0, "Doe, A. 2020. A paper.", entry=1),
    ]
    job = make_job(home, pages=_pages(4), blocks=blocks)
    files, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS)
    text = "\n".join(t for path, t in files.items() if path.startswith("parts/"))
    kinds = {b["id"]: (b["page"], b["kind"]) for b in blocks}
    links = re.findall(r"note \S+ \[p(\d+) (b[0-9a-f]{12})\]", text)
    assert len(links) == 2
    for page, block_id in links:
        assert kinds[block_id] == (int(page), "footnote")
    assert "footnote 1, 2" in text
    assert CITATION.search(text)


def test_notes_repeat_on_every_piece_of_a_cut_block(home: Path) -> None:
    note = make_footnote_block(1, 1, "1 The note.", markers=["1"])
    text = "\n".join(f"line number {n} of a long paragraph with words" for n in range(1, 600))
    blocks = [with_notes(make_block(1, 0, text), ("1", note)), note]
    job = make_job(home, pages=_pages(1), blocks=blocks)
    files, _ = build_pack(job, max_part_tokens=MIN_PART_TOKENS)
    parts = [t for path, t in files.items() if path.startswith("parts/")]
    pieces = [line for t in parts for line in t.splitlines() if f"[p1 {blocks[0]['id']}]" in line]
    assert len(pieces) >= 2
    assert all(f"note 1 [p1 {note['id']}]; lines " in line for line in pieces)


# --- index.md -----------------------------------------------------------------------------------


def _index(home: Path, blocks: list[Block]) -> str:
    job = make_job(home, pages=_pages(max(b["page"] for b in blocks)), blocks=blocks)
    files, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS)
    return files["index.md"]


def _document() -> list[Block]:
    entries = [
        make_reference_block(
            2,
            n,
            f"Name{n}, A. 20{n:02d}. A paper.",
            entry=n + 1,
            starts=[{"line": 0, "entry": n + 1, "label": None}],
        )
        for n in range(3)
    ]
    note = make_footnote_block(1, 1, "1 A note.", markers=["1"])
    running = make_footnote_block(1, 2, "9 Not counted.", markers=["9"])
    running["furniture"] = "footer"
    skipped = make_reference_block(
        2, 9, "Hidden, Z. 1999. Nope.", entry=9, starts=[{"line": 0, "entry": 9, "label": None}]
    )
    skipped["furniture"] = "header"
    return [make_block(1, 0, "Text.1"), note, running, *entries, skipped]


def test_index_counts_footnotes_and_reference_entries_after_the_figures_line(
    home: Path,
) -> None:
    index = _index(home, _document())
    lines = index.splitlines()
    figures = next(i for i, line in enumerate(lines) if line.startswith("- Figures:"))
    assert lines[figures + 1] == "- Footnotes: 1, reference entries: 3"


def test_index_of_a_document_without_notes_counts_zero(home: Path) -> None:
    index = _index(home, [make_block(1, 0, "Plain text.")])
    assert "- Footnotes: 0, reference entries: 0\n" in index


def test_index_explains_the_marks_and_holds_the_reference_command(home: Path) -> None:
    index = _index(home, _document())
    text = " ".join(index.split())
    assert "A footnote number or sign stands bare inside the text (`tokens.1`)" in text
    assert "`note 1 [p<page> <block id>]` on the citation line names its footnote block." in text
    assert "`reference <n>` on a citation line marks entry n of a reference list;" in text
    assert f"`{BIN} reference {JOB} <citation>` finds the entry behind `[12]` or " in text
    assert "`(Author, 2020)`." in text
    lines = index.splitlines()
    figure = next(i for i, line in enumerate(lines) if line.startswith("- A `figure` line"))
    assert lines[figure + 1].startswith("- A footnote number or sign stands bare")


def test_index_of_an_epub_job_holds_no_note_lines(home: Path) -> None:
    blocks = [make_block(1, 0, "Plain text.")]
    job = make_job(home, pages=_pages(1), blocks=blocks)
    manifest = json.loads(job.path("manifest").read_text(encoding="utf-8"))
    manifest["format"] = "epub"
    manifest["epub"] = {"page_count": 1}
    job.path("manifest").write_text(json.dumps(manifest), encoding="utf-8")
    files, _ = build_pack(job, max_part_tokens=DEFAULT_PART_TOKENS)
    index = files["index.md"]
    assert "Footnotes:" not in index
    assert "reference" not in index
    assert "footnote number" not in index
