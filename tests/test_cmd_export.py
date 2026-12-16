import hashlib
import json
import os
import re
from pathlib import Path

import pytest

from analyze_document_axi.commands import COMMANDS
from analyze_document_axi.contracts import Block, PageRecord, Section, read_json, write_json
from helpers import make_block, make_job, make_table_block, run_cli

JOB = "0123456789abcdef"
OTHER_JOB = "fedcba9876543210"


@pytest.fixture(autouse=True)
def _export_registered(monkeypatch: pytest.MonkeyPatch) -> None:  # pyright: ignore[reportUnusedFunction]
    monkeypatch.setitem(COMMANDS, "export", "analyze_document_axi.commands.export")


def _pages(count: int) -> list[PageRecord]:
    return [
        {
            "page": n,
            "label": "i" if n == 1 else None,
            "width": 432,
            "height": 648,
            "rotation": 0,
            "blocks": 1,
        }
        for n in range(1, count + 1)
    ]


def _section(n: int, start: int, end: int, page: int) -> Section:
    return {
        "id": f"s{n}",
        "level": 1,
        "title": f"Chapter {n}",
        "parent": None,
        "page": page,
        "label": None,
        "source": "bookmark",
        "anchor": "matched",
        "start": start,
        "end": end,
    }


def _book(home: Path, *, job_id: str = JOB, chapters: int = 6) -> None:
    """Six chapters of about 3000 tokens each: 3 parts at the default cap, more at the minimum."""
    blocks: list[Block] = []
    sections: list[Section] = []
    for c in range(chapters):
        start = len(blocks)
        page = c + 1
        blocks.append(make_block(page, 0, f"Chapter {c + 1}", kind="heading"))
        blocks.append(make_block(page, 1, "invented words " * 400))
        if c == 0:
            blocks.append(make_block(page, 2, "Running head", furniture="header"))
            blocks.append(
                make_table_block(
                    page, 3, [["Name", "Amount"], ["Alpha", "1.000,00"]], header_rows=1
                )
            )
        sections.append(_section(c + 1, start, len(blocks), page))
    make_job(
        home,
        pages=_pages(chapters),
        blocks=blocks,
        sections=sections,
        toc_source="bookmarks",
        job_id=job_id,
    )


def _tree(path: Path) -> dict[str, tuple[bytes, int]]:
    return {
        p.relative_to(path).as_posix(): (p.read_bytes(), p.stat().st_mtime_ns)
        for p in sorted(path.rglob("*"))
        if p.is_file()
    }


def _contents(path: Path) -> dict[str, bytes]:
    return {name: data for name, (data, _) in _tree(path).items()}


# --- summary and files ---------------------------------------------------------------------------


def test_export_writes_the_pack_and_prints_the_summary(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    monkeypatch.chdir(tmp_path)
    code, doc = run_cli(["export", JOB, "--out", "notes-src"], capsys)
    assert code == 0
    assert list(doc)[:-1] == [
        "job",
        "file",
        "out",
        "status",
        "parts",
        "written",
        "removed",
        "tokens",
        "largest_part",
        "blocks",
        "tables",
        "citations",
        "hidden_furniture",
    ]
    assert doc["job"] == JOB
    assert doc["file"] == "book.pdf"
    assert doc["out"] == str((tmp_path / "notes-src").resolve())
    assert doc["status"] == "written"
    assert doc["removed"] == 0
    assert doc["blocks"] == 13
    assert doc["tables"] == 1
    assert doc["hidden_furniture"] == 1
    out = tmp_path / "notes-src"
    parts = sorted(p.name for p in (out / "parts").iterdir())
    assert doc["parts"] == len(parts) >= 2
    assert parts[0] == "001.md"
    assert doc["written"] == len(parts) + 2  # index.md and manifest.json
    assert (out / "index.md").is_file() and (out / "manifest.json").is_file()
    manifest = read_json(out / "manifest.json")
    assert manifest["job"] == JOB
    assert manifest["counts"]["tokens"] == doc["tokens"]
    assert manifest["counts"]["largest_part"] == doc["largest_part"]
    assert manifest["counts"]["citations"] == doc["citations"]
    assert doc["help"][0].startswith("Read notes-src/index.md first")
    assert any(f"search {JOB} <term>" in line for line in doc["help"])
    assert any(f"toc {JOB}" in line for line in doc["help"])
    assert len(doc["help"]) <= 4


def test_pack_files_hold_no_local_path(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    out = tmp_path / "out"
    assert run_cli(["export", JOB, "--out", str(out)], capsys)[0] == 0
    for name, data in _contents(out).items():
        text = data.decode("utf-8")
        assert str(tmp_path) not in text, name
        assert str(tmp_path).replace("\\", "/") not in text, name
        assert str(out) not in text, name
        assert not re.search(r"[A-Za-z]:[\\/]", text), name


def test_job_prefix_is_accepted(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    code, doc = run_cli(["export", JOB[:6], "--out", str(tmp_path / "o")], capsys)
    assert code == 0 and doc["job"] == JOB


def test_budget_does_not_shorten_the_summary(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    code, doc = run_cli(
        ["export", JOB, "--out", str(tmp_path / "o"), "--max-tokens", "500"], capsys
    )
    assert code == 0 and doc["status"] == "written" and "count" not in doc


# --- usage errors and unfinished jobs ------------------------------------------------------------


def test_missing_out_is_a_usage_error(
    home: Path, tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    monkeypatch.chdir(tmp_path)
    code, doc = run_cli(["export", JOB], capsys)
    assert code == 2
    assert "--out" in doc["error"]
    assert [p.name for p in tmp_path.iterdir()] == ["home"]


@pytest.mark.parametrize("value", ["100", "1999", "20001", "many"])
def test_cap_out_of_range_is_a_usage_error(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    _book(home)
    out = tmp_path / "d"
    code, doc = run_cli(["export", JOB, "--out", str(out), "--max-part-tokens", value], capsys)
    assert code == 2
    assert "2000 to 20000" in doc["error"]
    assert not out.exists()


@pytest.mark.parametrize("value", ["2000", "20000"])
def test_cap_limits_are_valid(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str], value: str
) -> None:
    _book(home)
    code, doc = run_cli(
        ["export", JOB, "--out", str(tmp_path / "d"), "--max-part-tokens", value], capsys
    )
    assert code == 0 and doc["largest_part"] <= int(value)


def test_unfinished_job_fails_without_writing(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    path = home / "jobs" / JOB / "manifest.json"
    manifest = read_json(path)
    manifest["status"] = "running"
    write_json(path, manifest)
    out = tmp_path / "d"
    code, doc = run_cli(["export", JOB, "--out", str(out)], capsys)
    assert code == 1
    assert "not finished" in doc["error"]
    assert any("analyze-document-axi index" in line for line in doc["help"])
    assert not out.exists()


def test_unknown_job_fails(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["export", "ffff0000", "--out", str(tmp_path / "d")], capsys)
    assert code == 1 and "no job id" in doc["error"]


def test_help_has_one_to_three_examples(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["export", "--help"], capsys)
    assert code == 0
    assert doc["command"] == "export"
    assert 1 <= len(doc["examples"]) <= 3
    assert all(line.startswith("analyze-document-axi export") for line in doc["examples"])
    flags = [f["flag"] for f in doc["flags"]]
    assert any(f.startswith("--out") for f in flags)
    assert any(f.startswith("--max-part-tokens") for f in flags)
    assert "--force" in flags


# --- repeat, other cap, two folders --------------------------------------------------------------


def test_second_run_is_up_to_date_and_touches_nothing(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    out = tmp_path / "out"
    first = run_cli(["export", JOB, "--out", str(out)], capsys)[1]
    before = _tree(out)
    code, doc = run_cli(["export", JOB, "--out", str(out)], capsys)
    assert code == 0
    assert doc["status"] == "already up to date"
    assert doc["written"] == 0 and doc["removed"] == 0
    assert doc["parts"] == first["parts"] and doc["tokens"] == first["tokens"]
    assert _tree(out) == before  # bytes and modification times


def test_two_folders_hold_identical_files(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    one, two = tmp_path / "one", tmp_path / "deeper" / "two"
    assert run_cli(["export", JOB, "--out", str(one)], capsys)[0] == 0
    assert run_cli(["export", JOB, "--out", str(two)], capsys)[0] == 0
    assert _contents(one) == _contents(two)


def test_another_cap_rewrites_and_removes_stale_parts(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    out = tmp_path / "out"
    base = run_cli(["export", JOB, "--out", str(out)], capsys)[1]
    small = run_cli(["export", JOB, "--out", str(out), "--max-part-tokens", "2000"], capsys)[1]
    assert small["parts"] > base["parts"]
    assert small["status"] == "written"
    assert small["largest_part"] <= 2000
    assert len(list((out / "parts").iterdir())) == small["parts"]
    back = run_cli(["export", JOB, "--out", str(out)], capsys)[1]
    assert back["parts"] == base["parts"]
    assert back["removed"] == small["parts"] - base["parts"]
    assert len(list((out / "parts").iterdir())) == base["parts"]
    manifest = read_json(out / "manifest.json")
    assert sorted(manifest["files"]) == sorted(
        ["index.md", *(f"parts/{n:03d}.md" for n in range(1, base["parts"] + 1))]
    )
    for name, digest in manifest["files"].items():
        assert hashlib.sha256((out / name).read_bytes()).hexdigest() == digest


def test_indexing_again_rewrites_changed_files(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    out = tmp_path / "out"
    run_cli(["export", JOB, "--out", str(out)], capsys)
    path = home / "jobs" / JOB / "blocks.json"
    blocks = read_json(path)
    blocks[1]["text"] += " and one more sentence"
    write_json(path, blocks)
    doc = run_cli(["export", JOB, "--out", str(out)], capsys)[1]
    assert doc["status"] == "written" and doc["written"] >= 2  # a part and the manifest


# --- refusals ------------------------------------------------------------------------------------


def _force_command(line: str) -> list[str]:
    found = re.search(r"`(analyze-document-axi export .+)`", line)
    assert found is not None, line
    return found.group(1).split()[1:]


def test_foreign_folder_is_refused_with_a_runnable_force_command(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    out = tmp_path / "notes"
    out.mkdir()
    (out / "notes.md").write_text("mine", encoding="utf-8")
    before = _tree(out)
    code, doc = run_cli(["export", JOB, "--out", str(out)], capsys)
    assert code == 1
    assert "not empty" in doc["error"]
    assert _tree(out) == before
    argv = _force_command(doc["help"][0])
    assert argv[:2] == ["export", JOB] and "--force" in argv
    assert argv[argv.index("--out") + 1] == str(out)
    code, doc = run_cli(argv, capsys)  # the help line runs as given
    assert code == 0 and doc["status"] == "written"
    assert (out / "notes.md").read_text(encoding="utf-8") == "mine"  # foreign file untouched
    assert (out / "index.md").is_file()


def test_pack_of_another_job_names_both_jobs(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    _book(home, job_id=OTHER_JOB, chapters=3)
    out = tmp_path / "out"
    assert run_cli(["export", OTHER_JOB, "--out", str(out)], capsys)[0] == 0
    before = _tree(out)
    code, doc = run_cli(["export", JOB, "--out", str(out)], capsys)
    assert code == 1
    assert JOB in doc["error"] and OTHER_JOB in doc["error"]
    assert "--force" in doc["help"][0]
    assert _tree(out) == before


def test_edited_part_file_is_named_and_refused(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    out = tmp_path / "out"
    run_cli(["export", JOB, "--out", str(out)], capsys)
    (out / "parts" / "001.md").write_text("edited by hand\n", encoding="utf-8")
    before = _tree(out)
    code, doc = run_cli(["export", JOB, "--out", str(out)], capsys)
    assert code == 1
    assert "parts/001.md" in doc["error"]
    assert _tree(out) == before
    code, doc = run_cli(_force_command(doc["help"][0]), capsys)
    assert code == 0 and doc["status"] == "written"
    assert (out / "parts" / "001.md").read_text(encoding="utf-8") != "edited by hand\n"


def test_refusal_help_keeps_a_non_default_cap(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    out = tmp_path / "notes"
    out.mkdir()
    (out / "x.txt").write_text("x", encoding="utf-8")
    code, doc = run_cli(["export", JOB, "--out", str(out), "--max-part-tokens", "3000"], capsys)
    assert code == 1
    argv = _force_command(doc["help"][0])
    assert argv[argv.index("--max-part-tokens") + 1] == "3000"
    code, doc = run_cli(argv, capsys)
    assert code == 0 and doc["largest_part"] <= 3000


def test_force_never_touches_files_that_are_not_pack_files(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    out = tmp_path / "out"
    run_cli(["export", JOB, "--out", str(out)], capsys)
    (out / "notes.md").write_text("mine", encoding="utf-8")
    (out / "parts" / "extra.txt").write_text("mine too", encoding="utf-8")
    code, doc = run_cli(
        ["export", JOB, "--out", str(out), "--max-part-tokens", "2000", "--force"], capsys
    )
    assert code == 0 and doc["status"] == "written"
    assert (out / "notes.md").read_text(encoding="utf-8") == "mine"
    assert (out / "parts" / "extra.txt").read_text(encoding="utf-8") == "mine too"


def test_planted_manifest_cannot_reach_outside(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    victim = tmp_path / "victim.txt"
    victim.write_text("keep", encoding="utf-8")
    out = tmp_path / "out"
    out.mkdir()
    planted = {
        "schema": "analyze-document-axi/export/v1",
        "job": JOB,
        "files": {
            "../victim.txt": "0" * 64,
            str(victim): "0" * 64,
            "parts/../../victim.txt": "0" * 64,
        },
    }
    (out / "manifest.json").write_text(json.dumps(planted), encoding="utf-8")
    code, _ = run_cli(["export", JOB, "--out", str(out)], capsys)
    assert code == 0
    assert victim.read_text(encoding="utf-8") == "keep"
    assert sorted(p.name for p in tmp_path.iterdir()) == ["home", "out", "victim.txt"]


def test_output_path_that_is_a_file_fails(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    target = tmp_path / "file.txt"
    target.write_text("data", encoding="utf-8")
    code, doc = run_cli(["export", JOB, "--out", str(target)], capsys)
    assert code == 1
    assert "not a folder" in doc["error"]
    assert target.read_text(encoding="utf-8") == "data"


# --- the store stays as it is --------------------------------------------------------------------


def test_job_folder_is_unchanged_by_export_and_refusals(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    store = home / "jobs" / JOB
    before = _tree(store)
    out = tmp_path / "out"
    run_cli(["export", JOB, "--out", str(out)], capsys)
    run_cli(["export", JOB, "--out", str(out)], capsys)
    foreign = tmp_path / "foreign"
    foreign.mkdir()
    (foreign / "a").write_text("a", encoding="utf-8")
    assert run_cli(["export", JOB, "--out", str(foreign)], capsys)[0] == 1
    assert _tree(store) == before
    assert sorted(p.name for p in home.iterdir()) == ["jobs"]
    assert os.path.commonpath([str(out), str(home)]) != str(home)


# --- --section -----------------------------------------------------------------------------------


def test_section_is_in_the_output_only_with_the_flag(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    _, whole = run_cli(["export", JOB, "--out", str(tmp_path / "w")], capsys)
    assert "section" not in whole
    code, doc = run_cli(["export", JOB, "--out", str(tmp_path / "s"), "--section", "s2"], capsys)
    assert code == 0
    keys = list(doc)
    assert keys[:3] == ["job", "file", "section"] and doc["section"] == "s2"
    assert keys[3] == "out" and doc["status"] == "written"
    assert doc["blocks"] == 2  # the heading and the paragraph of Chapter 2
    assert doc["blocks"] < whole["blocks"] and doc["parts"] < whole["parts"]
    assert read_json(tmp_path / "s" / "manifest.json")["section"]["id"] == "s2"


def test_section_help_lines(home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _book(home)
    out = tmp_path / "pack"
    _, doc = run_cli(["export", JOB, "--out", str(out), "--section", "S3"], capsys)
    assert doc["section"] == "s3"  # the id as the job holds it
    assert doc["help"] == [
        f"Read {out.as_posix()}/index.md first: it lists the parts and the sections",
        f"Run `analyze-document-axi search {JOB} <term> --section s3` "
        "to find a place in this section",
        f"Run `analyze-document-axi toc {JOB}` for the full section list",
    ]


def test_unknown_section_fails_and_creates_nothing(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    out = tmp_path / "d"
    code, doc = run_cli(["export", JOB, "--out", str(out), "--section", "s999"], capsys)
    assert code == 1
    assert doc["error"] == f"no section s999 in job {JOB} (6 sections)"
    assert doc["help"] == [f"Run `analyze-document-axi toc {JOB}` to list the section ids"]
    assert not out.exists()


def test_section_refusals_change_nothing_and_name_both_scopes(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    out = tmp_path / "pack"
    assert run_cli(["export", JOB, "--out", str(out)], capsys)[0] == 0
    before = _tree(out)
    code, doc = run_cli(["export", JOB, "--out", str(out), "--section", "s4"], capsys)
    assert code == 1
    assert "the whole document" in doc["error"] and "section s4" in doc["error"]
    assert any("--section s4 --force`" in line for line in doc["help"])
    assert _tree(out) == before
    code, doc = run_cli(_force_command(doc["help"][0]), capsys)
    assert code == 0 and doc["removed"] > 0
    code, doc = run_cli(["export", JOB, "--out", str(out), "--section", "s5"], capsys)
    assert code == 1 and "section s4" in doc["error"] and "section s5" in doc["error"]
    code, doc = run_cli(["export", JOB, "--out", str(out)], capsys)
    assert code == 1
    assert "Pass another folder with --out to keep both packs" in doc["help"]


def test_section_refusal_with_a_cap_holds_cap_then_section_then_force(
    home: Path, tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _book(home)
    out = tmp_path / "pack"
    assert run_cli(["export", JOB, "--out", str(out)], capsys)[0] == 0
    code, doc = run_cli(
        ["export", JOB, "--out", str(out), "--section", "s4", "--max-part-tokens", "3000"], capsys
    )
    assert code == 1
    assert f"--out {out} --max-part-tokens 3000 --section s4 --force`" in doc["help"][0]
    argv = _force_command(doc["help"][0])
    code, doc = run_cli(argv, capsys)
    assert code == 0 and doc["section"] == "s4" and doc["largest_part"] <= 3000


def test_help_names_the_section_flag_and_keeps_three_examples(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, doc = run_cli(["export", "--help"], capsys)
    assert code == 0
    assert doc["examples"] == [
        "analyze-document-axi export 3f2a9c01 --out notes-src",
        "analyze-document-axi export 3f2a9c01 --out notes-src --max-part-tokens 4000",
        "analyze-document-axi export 3f2a9c01 --out notes-s4 --section s4",
    ]
    flag = next(f for f in doc["flags"] if f["flag"].startswith("--section"))
    assert "ID" in flag["flag"]
    assert "subsections included" in flag["help"]
