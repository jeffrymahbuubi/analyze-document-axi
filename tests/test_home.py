import shutil
from pathlib import Path

import pytest

from analyze_document_axi import cli
from analyze_document_axi.contracts import PageRecord, write_json
from helpers import make_block, make_job, run_cli

PAGE: PageRecord = {
    "page": 1,
    "label": None,
    "width": 432,
    "height": 648,
    "rotation": 0,
    "blocks": 1,
}


def _job(home: Path, job_id: str, created_at: str, file: str = "book.pdf") -> None:
    make_job(
        home,
        pages=[PAGE, {**PAGE, "page": 2}],
        blocks=[make_block(1, 0, "hello")],
        job_id=job_id,
        file=file,
        created_at=created_at,
        toc_source="heuristic",
    )


def test_home_with_jobs(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, "1111000000000000", "2026-01-01T00:00:00+00:00", "a.pdf")
    _job(home, "2222000000000000", "2026-03-05T10:00:00+00:00", "b.pdf")
    _job(home, "3333000000000000", "2026-02-01T00:00:00+00:00", "c.pdf")
    code, doc = run_cli([], capsys)
    assert code == 0
    assert list(doc)[:5] == ["bin", "description", "store", "count", "jobs"]
    assert doc["count"] == "3 of 3 total"
    assert doc["jobs"] == [
        {
            "id": "2222000000000000",
            "file": "b.pdf",
            "pages": 2,
            "toc": "heuristic",
            "indexed": "2026-03-05",
        },
        {
            "id": "3333000000000000",
            "file": "c.pdf",
            "pages": 2,
            "toc": "heuristic",
            "indexed": "2026-02-01",
        },
        {
            "id": "1111000000000000",
            "file": "a.pdf",
            "pages": 2,
            "toc": "heuristic",
            "indexed": "2026-01-01",
        },
    ]
    assert doc["description"]
    assert any("toc 2222000000000000" in line for line in doc["help"])
    assert any("page 2222000000000000 --page 1" in line for line in doc["help"])
    assert any("index <pdf>" in line for line in doc["help"])
    assert "message" not in doc


def test_home_empty_store(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    (home / "jobs").mkdir()
    code, doc = run_cli(["home"], capsys)
    assert code == 0
    assert doc["message"] == "0 documents indexed"
    assert "count" not in doc
    assert "jobs" not in doc
    assert doc["help"] == ["Run `analyze-document-axi index <pdf>` to index a PDF"]


def test_home_missing_store_folder_creates_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "never-made"
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(missing))
    code, doc = run_cli([], capsys)
    assert code == 0
    assert doc["message"] == "0 documents indexed"
    assert not missing.exists()


def test_home_default_store_is_not_created(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ANALYZE_DOCUMENT_AXI_HOME", raising=False)
    monkeypatch.chdir(tmp_path)
    code, doc = run_cli([], capsys)
    assert code == 0
    assert doc["store"].endswith(".analyze-document")
    assert list(tmp_path.iterdir()) == []


def test_home_skips_a_broken_job_folder(home: Path, capsys: pytest.CaptureFixture[str]) -> None:
    _job(home, "1111000000000000", "2026-01-01T00:00:00+00:00")
    _job(home, "2222000000000000", "2026-02-01T00:00:00+00:00")
    (home / "jobs" / "3333000000000000").mkdir()
    code, doc = run_cli([], capsys)
    assert code == 0
    assert doc["count"] == "2 of 2 total"
    assert [row["id"] for row in doc["jobs"]] == ["2222000000000000", "1111000000000000"]


def test_home_lists_at_most_20_and_pages_with_offset(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    for i in range(23):
        _job(home, f"{i:016x}", f"2026-01-{i + 1:02d}T00:00:00+00:00")
    code, doc = run_cli([], capsys)
    assert code == 0
    assert doc["count"] == "20 of 23 total"
    assert len(doc["jobs"]) == 20
    assert doc["help"][0] == "Run `analyze-document-axi home --offset 20` for the next 3 jobs"
    code, doc = run_cli(["home", "--offset", "20"], capsys)
    assert doc["count"] == "3 of 23 total"
    assert [row["id"] for row in doc["jobs"]] == [f"{i:016x}" for i in (2, 1, 0)]


def test_home_collapses_the_user_home_to_tilde(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_home = tmp_path / "me"
    store = fake_home / "work" / "store"
    store.mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: fake_home)
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(store))
    code, doc = run_cli([], capsys)
    assert code == 0
    assert doc["store"].startswith("~")
    assert str(fake_home) not in doc["store"]


def test_home_skips_a_manifest_without_the_fields_it_reads(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _job(home, "1111000000000000", "2026-01-01T00:00:00+00:00")
    write_json(
        home / "jobs" / "2222000000000000" / "manifest.json",
        {"job": "2222000000000000", "created_at": "2026-02-01T00:00:00+00:00", "status": "done"},
    )
    code, doc = run_cli([], capsys)
    assert code == 0
    assert doc["count"] == "1 of 1 total"
    assert [row["id"] for row in doc["jobs"]] == ["1111000000000000"]


def _no_executable(_name: str) -> None:
    return None


def test_home_bin_is_absolute_and_collapses_the_user_home(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_home = tmp_path / "me"
    (fake_home / "tools").mkdir(parents=True)
    monkeypatch.setattr(Path, "home", lambda: fake_home)
    monkeypatch.setattr(shutil, "which", _no_executable)
    monkeypatch.setattr("sys.argv", ["tools/analyze-document-axi"])
    monkeypatch.chdir(fake_home)
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(tmp_path / "store"))
    code, doc = run_cli([], capsys)
    assert code == 0
    assert doc["bin"] == str(Path("~") / "tools" / "analyze-document-axi")
    assert str(fake_home) not in doc["bin"]


def test_home_bin_outside_the_user_home_is_absolute(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    fake_home = tmp_path / "me"
    fake_home.mkdir()
    monkeypatch.setattr(Path, "home", lambda: fake_home)
    monkeypatch.setattr(shutil, "which", _no_executable)
    monkeypatch.setattr("sys.argv", ["analyze-document-axi"])
    monkeypatch.chdir(tmp_path)
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(tmp_path / "store"))
    code, doc = run_cli([], capsys)
    assert code == 0
    assert Path(doc["bin"]) == tmp_path / "analyze-document-axi"
    assert Path(doc["bin"]).is_absolute()


# --- --quiet-empty (the session hook) ------------------------------------------------------------


def test_quiet_empty_prints_nothing_for_an_empty_store(
    home: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    (home / "jobs").mkdir()
    code = cli.run(["home", "--quiet-empty"])
    captured = capsys.readouterr()
    assert code == 0
    assert captured.out == ""
    assert captured.err == ""


def test_quiet_empty_prints_nothing_and_creates_nothing_for_a_missing_store(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    missing = tmp_path / "never-made"
    monkeypatch.setenv("ANALYZE_DOCUMENT_AXI_HOME", str(missing))
    code = cli.run(["home", "--quiet-empty", "--max-tokens", "2000"])
    assert code == 0
    assert capsys.readouterr().out == ""
    assert not missing.exists()


def test_quiet_empty_in_a_folder_without_a_store_creates_nothing(
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.delenv("ANALYZE_DOCUMENT_AXI_HOME", raising=False)
    monkeypatch.chdir(tmp_path)
    code = cli.run(["home", "--quiet-empty"])
    assert code == 0
    assert capsys.readouterr().out == ""
    assert list(tmp_path.iterdir()) == []


def test_quiet_empty_with_jobs_prints_what_home_prints(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.argv", ["analyze-document-axi"])
    for i in range(3):
        _job(home, f"{i:016x}", f"2026-01-{i + 1:02d}T00:00:00+00:00", f"doc{i}.pdf")
    assert cli.run(["home"]) == 0
    plain = capsys.readouterr().out
    assert cli.run(["home", "--quiet-empty"]) == 0
    quiet = capsys.readouterr().out
    assert quiet == plain
    assert "count: 3 of 3 total" in quiet


def test_the_session_hook_output_stays_within_its_budget(
    home: Path, monkeypatch: pytest.MonkeyPatch, capsys: pytest.CaptureFixture[str]
) -> None:
    monkeypatch.setattr("sys.argv", ["analyze-document-axi"])
    for i in range(60):
        name = f"an-invented-report-with-a-long-file-name-{i}.pdf"
        _job(home, f"{i:016x}", f"2026-02-{i % 28 + 1:02d}T00:00:00+00:00", name)
    assert cli.run(["home", "--quiet-empty", "--max-tokens", "2000"]) == 0
    out = capsys.readouterr().out
    assert out
    assert len(out) / 4 <= 2000
    assert "count: " in out
    assert "of 60 total" in out


def test_home_help_lists_the_flag_and_three_examples(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["home", "--help"], capsys)
    assert code == 0
    row = next(row for row in doc["flags"] if row["flag"] == "--quiet-empty")
    assert row["help"] == "print nothing when no document is indexed (for the session hook)"
    assert doc["examples"] == [
        "analyze-document-axi",
        "analyze-document-axi home --offset 20",
        "analyze-document-axi home --quiet-empty",
    ]
