"""`export` end to end: invented PDFs through `index` and `export` into `tmp_path`.

The same invented book and statement as `test_search_e2e.py`, plus a longer book for the cap. The
pack is read back with a small parser (citation line, then a fence, a Markdown table or text lines)
and checked against `blocks.json`, `pages.json` and the `page` and `table` lookups.
"""

# pyright: reportUnknownMemberType=false, reportUnknownVariableType=false, reportUnknownArgumentType=false

import hashlib
import json
import re
from dataclasses import dataclass, field
from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi.contracts import Block, est_tokens
from analyze_document_axi.pack.render import CITATION
from analyze_document_axi.store import open_job
from helpers import STATEMENT_TRANSACTIONS, Text, make_pdf
from test_search_e2e import (
    RUNNING_HEAD,
    book_pdf,
    call,
    commands_in,
    index,
    snapshot,
    statement_pdf,
)

LONG_PAGES = 30
REBUILT = "whitespace rebuilt, verify before quoting"
_LABEL = re.compile(r"<!-- p(\d+) = printed page (.*) -->")
_HEADING = re.compile(r"(#{2,6}) (s\d+) (.*)")


@dataclass
class Parsed:
    """One block as printed in the parts (pieces of a cut block are merged)."""

    id: str
    page: int
    note: str
    kind: str  # "fence", "table" or "text"
    lines: list[str] = field(default_factory=lambda: [])
    header: str = ""
    rows: list[list[str]] = field(default_factory=lambda: [])  # table rows, `r<n>` first


@dataclass
class Pack:
    blocks: list[Parsed]
    labels: list[tuple[int, str, int]]  # page, label, number of blocks printed before it
    headings: list[tuple[int, str, str, int]]  # level, id, title, blocks printed before it
    files: dict[str, str]
    parts: dict[str, str]


def long_book_pdf(path: Path) -> Path:
    """30 pages of distinct lines under bookmarks every ten pages, a running head on all."""
    pages: list[list[Text]] = []
    for n in range(1, LONG_PAGES + 1):
        runs = [Text(72, 40, RUNNING_HEAD, size=8), Text(200, 620, f"Page {n}", size=8)]
        if n % 10 == 1:
            runs.append(Text(72, 90, f"Chapter {n // 10 + 1} Part", font="hebo", size=18))
        runs += [
            Text(72, 120 + 14 * i, f"Line {i} of page {n}: " + "words of the invented text " * 2)
            for i in range(30)
        ]
        pages.append(runs)
    toc = [(1, f"Chapter {k + 1} Part", 10 * k + 1) for k in range(LONG_PAGES // 10)]
    return make_pdf(path, pages, toc=toc)


def read_pack(out: Path) -> Pack:
    files = {p.relative_to(out).as_posix(): p.read_text("utf-8") for p in out.rglob("*.md")}
    parts = {name: text for name, text in sorted(files.items()) if name.startswith("parts/")}
    pack = Pack([], [], [], files, parts)
    for text in parts.values():
        _read_part(text.split("\n"), pack)
    return pack


def _read_part(lines: list[str], pack: Pack) -> None:
    i = 0
    while i < len(lines):
        line = lines[i]
        label, heading, cite = (
            _LABEL.fullmatch(line),
            _HEADING.fullmatch(line),
            CITATION.match(line),
        )
        if label:
            pack.labels.append((int(label[1]), label[2], len(pack.blocks)))
        elif heading:
            level = len(heading[1]) - 1
            pack.headings.append((level, heading[2], heading[3], len(pack.blocks)))
        elif cite and cite[3] is None:
            i = _read_block(lines, i, cite, pack)
            continue
        i += 1


def _read_block(lines: list[str], i: int, cite: re.Match[str], pack: Pack) -> int:
    note = lines[i][cite.end() :].strip()
    i += 1
    if lines[i].startswith("```"):
        fence = re.match(r"`+", lines[i])
        assert fence is not None
        i += 1
        body: list[str] = []
        while lines[i] != fence[0]:
            body.append(lines[i])
            i += 1
        parsed = Parsed(cite[2], int(cite[1]), note, "fence", body)
        i += 1
    elif lines[i].startswith("| row |"):
        parsed = Parsed(cite[2], int(cite[1]), note, "table", header=lines[i])
        i += 2  # header and separator line
        while i < len(lines) and lines[i].startswith("| r"):
            inner = lines[i][2:-2]
            parsed.rows.append(inner.split(" | "))
            i += 1
    else:
        parsed = Parsed(cite[2], int(cite[1]), note, "text")
        while lines[i] != "":
            parsed.lines.append(lines[i])
            i += 1
    last = pack.blocks[-1] if pack.blocks else None
    if last is not None and last.id == parsed.id:  # a piece of a cut block
        last.lines += parsed.lines
        last.rows += parsed.rows
    else:
        pack.blocks.append(parsed)
    return i


def body_blocks(job: str) -> list[Block]:
    return [b for b in open_job(job).blocks() if not b["furniture"]]


def export(
    job: str, out: Path, capsys: pytest.CaptureFixture[str], *flags: str
) -> tuple[int, dict[str, Any]]:
    code, _, doc = call(["export", job, "--out", str(out), *flags], capsys)
    return code, doc


def inside(state: dict[str, str], out: Path) -> dict[str, str]:
    return {k: v for k, v in state.items() if not Path(k).is_relative_to(out)}


# ---- The book ---------------------------------------------------------------------------------


def test_every_citation_resolves_and_the_text_is_all_there_in_order(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    code, doc = export(job, tmp_path / "out", capsys)
    assert code == 0 and doc["status"] == "written"
    pack = read_pack(tmp_path / "out")
    body = body_blocks(job)
    stored = {b["id"]: b for b in open_job(job).blocks()}

    assert [p.id for p in pack.blocks] == [b["id"] for b in body]  # every body block once, in order
    assert doc["blocks"] == doc["citations"] == len(body)
    for printed in pack.blocks:
        assert stored[printed.id]["page"] == printed.page  # the citation resolves on its page
    for text in pack.parts.values():
        found = [
            m for m in CITATION.finditer(text) if m.start() == 0 or text[m.start() - 1] == "\n"
        ]
        assert found and all(m[2] in stored and int(m[1]) == stored[m[2]]["page"] for m in found)

    expected = [(b["id"], b["text"]) for b in body if b["kind"] != "table"]
    printed_text = [(p.id, "\n".join(p.lines)) for p in pack.blocks if p.kind != "table"]
    assert printed_text == expected  # code keeps its indentation, text its hyphen and line breaks
    assert any("tokeni-\nzation" in text for _, text in printed_text)

    for page in sorted({p.page for p in pack.blocks}):  # and the `page` lookup shows the block
        code, _, shown = call(["page", job, "--page", str(page), "--max-tokens", "4000"], capsys)
        assert code == 0
        ids = {str(b["id"]) for b in shown["blocks"]}
        assert {p.id for p in pack.blocks if p.page == page} <= ids


def test_code_is_fenced_with_its_indentation_and_the_rebuilt_note(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    export(job, tmp_path / "out", capsys)
    pack = read_pack(tmp_path / "out")
    (listing,) = [p for p in pack.blocks if p.kind == "fence"]
    assert listing.lines[0] == "max_seq_length = 512"
    assert listing.lines[1].startswith("  ") and listing.lines[1].strip() == (
        "layer = torch.nn.Linear(4, 4)"
    )
    assert listing.note.endswith(REBUILT)
    part = next(t for t in pack.parts.values() if f"[p4 {listing.id}]" in t)
    assert f"[p4 {listing.id}] {REBUILT}\n```text\nmax_seq_length = 512\n" in part


def test_running_head_is_left_out_and_counted(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    code, doc = export(job, tmp_path / "out", capsys)
    assert code == 0
    furniture = [b for b in open_job(job).blocks() if b["furniture"]]
    assert len([b for b in furniture if RUNNING_HEAD in b["text"]]) >= 3
    assert doc["hidden_furniture"] == len(furniture)
    pack = read_pack(tmp_path / "out")
    assert not {p.id for p in pack.blocks} & {b["id"] for b in furniture}
    assert all(RUNNING_HEAD not in text for text in pack.parts.values())
    assert (
        f"- Left out: {len(furniture)} running header and footer blocks" in pack.files["index.md"]
    )
    assert "Leave the names and personal details of private people out" in pack.files["index.md"]


def test_section_heading_lines_and_label_lines(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    export(job, tmp_path / "out", capsys)
    pack = read_pack(tmp_path / "out")
    assert [(lvl, sid, title) for lvl, sid, title, _ in pack.headings] == [
        (1, "s1", "Chapter 1 Foundations"),
        (2, "s2", "1.1 Tokens"),
        (1, "s3", "Chapter 2 Practice"),
    ]
    sections = {s["id"]: s for s in open_job(job).sections()}
    for _, sid, _, before in pack.headings:  # the line stands before the first block of the section
        assert pack.blocks[before].page >= sections[sid]["page"]
        assert pack.blocks[before].page == sections[sid]["page"] or before == 0

    labels = {p["page"]: p["label"] for p in open_job(job).pages()}
    assert [(page, label) for page, label, _ in pack.labels] == [
        (page, str(labels[page])) for page in sorted({p.page for p in pack.blocks})
    ]
    for page, _label, before in pack.labels:  # before the first block of that page
        assert pack.blocks[before].page == page and (
            before == 0 or pack.blocks[before - 1].page < page
        )
    assert (1, "i") in [(p, label) for p, label, _ in pack.labels]
    assert (2, "ii") in [(p, label) for p, label, _ in pack.labels]
    assert (3, "1") in [(p, label) for p, label, _ in pack.labels]


def test_index_md_lists_parts_sections_and_the_commands_of_this_job(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    export(job, tmp_path / "out", capsys)
    text = (tmp_path / "out" / "index.md").read_text("utf-8")
    for needed in (
        f"- Job: {job}",
        "[p<page> <block id>]",
        "[p<page> <block id> r<row>c<col>]",
        f"analyze-document-axi page {job} --page <page>",
        f"analyze-document-axi table {job} <block id>",
        f"analyze-document-axi search {job} <term>",
        "| parts/001.md |",
        "| s2 | 2 | 1.1 Tokens |",
    ):
        assert needed in text


def test_help_lines_of_export_run_as_commands(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    code, _, doc = call(["export", job, "--out", str(tmp_path / "out")], capsys)
    assert code == 0
    assert any(str(tmp_path / "out").replace("\\", "/") in str(line) for line in doc["help"])
    follow = commands_in(doc["help"])
    assert {argv[0] for argv in follow} == {"search", "toc"}
    for argv in follow:
        code, out, _ = call([*argv, "zzz"] if argv[0] == "search" else argv, capsys)
        assert code == 0, out


# ---- The statement ----------------------------------------------------------------------------


def test_statement_rows_and_cells_agree_with_the_table_lookup(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(statement_pdf(tmp_path / "statement.pdf"), capsys)
    code, doc = export(job, tmp_path / "out", capsys)
    assert code == 0 and doc["tables"] == 2
    pack = read_pack(tmp_path / "out")
    tables = [p for p in pack.blocks if p.kind == "table"]
    assert [t.page for t in tables] == [1, 2]
    assert "table 9x5, 2 header rows" in tables[0].note
    assert "table 6x5, 1 header row" in tables[1].note
    assert tables[1].header == (
        "| row | c1: Tanggal | c2: Keterangan | c3: Debit | c4: Kredit | c5: Saldo |"
    )
    assert [r[0] for r in tables[0].rows] == [f"r{n}" for n in range(3, 10)]  # header rows once
    assert [r[0] for r in tables[1].rows] == [f"r{n}" for n in range(2, 7)]
    assert "".join(tables[1].rows[2][1:]).count("104.166,67") == 1
    assert tables[1].rows[0][1:] == list(STATEMENT_TRANSACTIONS[0])  # amounts stay text

    for printed in tables:
        code, _, lookup = call(["table", job, printed.id, "--max-tokens", "4000"], capsys)
        assert code == 0 and lookup["truncated"] is False
        cells = {(c["row"], c["col"]): str(c["text"]) for c in lookup["cells"]}
        for row in printed.rows:
            number = int(row[0][1:])
            assert len(row) == 6
            for col, text in enumerate(row[1:], start=1):
                assert cells.get((number, col), "") == text  # a cell citation reads off this row
                cited = f"[p{printed.page} {printed.id} r{number}c{col}]"
                assert CITATION.fullmatch(cited)
    assert not pack.labels  # the statement defines no page labels
    assert "printed page" not in "".join(pack.parts.values())


def test_statement_tables_are_not_part_of_the_text_check_but_every_other_block_is(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(statement_pdf(tmp_path / "statement.pdf"), capsys)
    export(job, tmp_path / "out", capsys)
    pack = read_pack(tmp_path / "out")
    body = body_blocks(job)
    assert [p.id for p in pack.blocks] == [b["id"] for b in body]
    expected = [(b["id"], b["text"]) for b in body if b["kind"] != "table"]
    assert [(p.id, "\n".join(p.lines)) for p in pack.blocks if p.kind != "table"] == expected


# ---- Packs: equal, repeatable, inside the folder ----------------------------------------------


def test_two_folders_give_byte_identical_packs_without_local_paths(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    first, second = tmp_path / "one" / "notes", tmp_path / "two" / "elsewhere" / "pack"
    assert export(job, first, capsys)[0] == 0
    assert export(job, second, capsys)[0] == 0
    names = sorted(p.relative_to(first).as_posix() for p in first.rglob("*") if p.is_file())
    assert names == sorted(
        p.relative_to(second).as_posix() for p in second.rglob("*") if p.is_file()
    )
    assert "manifest.json" in names and "index.md" in names
    for name in names:
        assert (first / name).read_bytes() == (second / name).read_bytes()
        assert b"\r" not in (first / name).read_bytes()
        text = (first / name).read_text("utf-8")
        for local in (str(tmp_path), str(home), tmp_path.as_posix(), "book.pdf\\"):
            assert local not in text.replace("\\\\", "\\")
    manifest = json.loads((first / "manifest.json").read_text("utf-8"))
    parts = [n for n in names if n.startswith("parts/")]
    assert manifest["job"] == job and len(manifest["parts"]) == len(parts)
    assert set(manifest["files"]) == {"index.md", *parts}
    for name, digest in manifest["files"].items():
        assert hashlib.sha256((first / name).read_bytes()).hexdigest() == digest


def test_second_run_is_up_to_date_and_touches_nothing(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    out = tmp_path / "out"
    code, first = export(job, out, capsys)
    assert code == 0 and first["status"] == "written" and first["written"] > 0
    before = snapshot(out)
    code, again = export(job, out, capsys)
    assert code == 0
    assert (again["status"], again["written"], again["removed"]) == ("already up to date", 0, 0)
    assert snapshot(out) == before  # no file's content or modification time changed


def test_nothing_is_created_outside_the_folder_and_the_job_is_unchanged(
    home: Path,
    tmp_path: Path,
    capsys: pytest.CaptureFixture[str],
    monkeypatch: pytest.MonkeyPatch,
) -> None:
    job = index(book_pdf(tmp_path / "book.pdf"), capsys)
    work = tmp_path / "work"
    work.mkdir()
    monkeypatch.chdir(work)
    out = tmp_path / "somewhere" / "out"
    before = snapshot(tmp_path)
    assert export(job, out, capsys)[0] == 0
    assert export(job, out, capsys, "--max-part-tokens", "2000")[0] == 0
    after = snapshot(tmp_path)
    assert inside(after, out) == before  # the store, the PDF and the working folder as before
    assert any(Path(k).is_relative_to(out) for k in after)
    assert not any(work.iterdir())
    assert sorted(p.name for p in (home / "jobs" / job).iterdir()) == [
        "blocks.json",
        "manifest.json",
        "pages.json",
        "sections.json",
    ]


# ---- The cap ----------------------------------------------------------------------------------


def test_cap_is_kept_and_a_smaller_cap_rewrites_and_removes(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    job = index(long_book_pdf(tmp_path / "long.pdf"), capsys)
    out = tmp_path / "out"
    code, small = export(job, out, capsys, "--max-part-tokens", "2000")
    assert code == 0 and small["parts"] > 4
    files = list(out.rglob("*.md"))
    assert all(est_tokens(p.read_text("utf-8")) <= 2000 for p in files)  # parts and index.md
    assert small["largest_part"] <= 2000
    pack = read_pack(out)
    body = body_blocks(job)
    expected = [(b["id"], b["text"]) for b in body]
    assert [(p.id, "\n".join(p.lines)) for p in pack.blocks] == expected
    chapters = [title for _, _, title, _ in pack.headings]
    assert chapters == ["Chapter 1 Part", "Chapter 2 Part", "Chapter 3 Part"]
    for (
        text
    ) in pack.parts.values():  # P4(a): a chapter shares a part only while it is under half full
        lines = text.split("\n")
        for k, line in enumerate(lines):
            if line.startswith("## s"):
                assert k == 5 or est_tokens("\n".join(lines[:k])) < 1000
    assert sum(t.split("\n")[5].startswith("## s") for t in pack.parts.values()) >= 2

    code, big = export(job, out, capsys)  # default cap: fewer parts, the old ones are removed
    assert code == 0 and big["parts"] < small["parts"]
    assert big["removed"] == small["parts"] - big["parts"] and big["written"] > 0
    names = {p.relative_to(out).as_posix() for p in out.rglob("*") if p.is_file()}
    numbered = {f"parts/{n:03d}.md" for n in range(1, big["parts"] + 1)}
    assert names == {"index.md", "manifest.json", *numbered}
    assert big["largest_part"] <= 8000

    code, back = export(job, out, capsys, "--max-part-tokens", "2000")
    assert code == 0 and back["parts"] == small["parts"] and back["removed"] == 0
    assert read_pack(out).parts.keys() == pack.parts.keys()
