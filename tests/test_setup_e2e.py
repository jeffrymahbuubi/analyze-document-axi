"""`setup --skill` end to end: the real bundled skill and the registered command in `tmp_path`.

No test writes to the real home folder: each one changes into `tmp_path` and patches `Path.home`.
"""

import hashlib
import json
import re
import subprocess
import sys
from pathlib import Path

import pytest

from analyze_document_axi import cli, skill_files
from helpers import run_cli

SKILL = ".claude/skills/analyze-document-axi"
LINK = re.compile(r"\]\(([^)#]+\.md)\)")
USAGE = re.compile(r"^usage: \"(.*)\"$", re.MULTILINE)
SETUP_DOC = Path(__file__).resolve().parent.parent / "docs-site" / "reference" / "setup.md"


@pytest.fixture(autouse=True)
def _sandbox(  # pyright: ignore[reportUnusedFunction]
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """Work in an empty project folder, with a home folder that is not the real one."""
    project = tmp_path / "project"
    project.mkdir()
    fake_home = tmp_path / "fake-home"
    fake_home.mkdir()
    monkeypatch.chdir(project)
    monkeypatch.setattr(Path, "home", lambda: fake_home)


def _skill_dir(tmp_path: Path) -> Path:
    return tmp_path / "project" / SKILL


def _sha(data: bytes) -> str:
    return hashlib.sha256(data).hexdigest()


def test_first_install_writes_the_bundled_skill_and_a_matching_manifest(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["setup", "--skill"], capsys)
    assert code == 0
    assert doc["status"] == "installed"
    assert doc["scope"] == "project"
    skill = _skill_dir(tmp_path)
    assert doc["path"] == str(skill.resolve())
    bundled = skill_files.bundled_skill()
    assert sorted(bundled) == ["SKILL.md", "references/pack-to-notes.md"]
    for name, data in bundled.items():
        assert (skill / name).read_bytes() == data
    manifest = json.loads((skill / "manifest.json").read_text(encoding="utf-8"))
    assert manifest["files"] == {name: _sha(data) for name, data in bundled.items()}
    for name, digest in manifest["files"].items():
        assert _sha((skill / name).read_bytes()) == digest
    assert doc["files"] == 2
    assert doc["written"] == 3
    assert not (tmp_path / "project" / ".analyze-document").exists()
    assert not (tmp_path / "fake-home" / ".claude").exists()


def test_the_link_in_the_installed_skill_resolves(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    assert run_cli(["setup", "--skill"], capsys)[0] == 0
    skill = _skill_dir(tmp_path)
    links = LINK.findall((skill / "SKILL.md").read_text(encoding="utf-8"))
    assert "references/pack-to-notes.md" in links
    for link in links:
        assert (skill / link).is_file()


def test_a_second_run_is_already_installed(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_cli(["setup", "--skill"], capsys)
    code, doc = run_cli(["setup", "--skill"], capsys)
    assert code == 0
    assert doc["status"] == "already installed"
    assert doc["written"] == 0
    assert (_skill_dir(tmp_path) / "SKILL.md").is_file()


def test_an_edited_skill_is_refused_and_force_restores_it_and_keeps_other_files(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_cli(["setup", "--skill"], capsys)
    skill = _skill_dir(tmp_path)
    original = (skill / "SKILL.md").read_bytes()
    (skill / "SKILL.md").write_bytes(original + b"my own line\n")
    (skill / "my-notes.md").write_bytes(b"keep me\n")

    assert cli.run(["setup", "--skill"]) == 1
    captured = capsys.readouterr()
    assert "SKILL.md" in captured.out
    assert (skill / "SKILL.md").read_bytes() == original + b"my own line\n"

    code, doc = run_cli(["setup", "--skill", "--force"], capsys)
    assert code == 0
    assert doc["status"] == "updated"
    assert (skill / "SKILL.md").read_bytes() == original
    assert (skill / "my-notes.md").read_bytes() == b"keep me\n"


def test_setup_does_not_load_the_pdf_library(tmp_path: Path) -> None:
    """A fresh interpreter runs `setup --skill` in an empty folder; pymupdf never gets imported."""
    work = tmp_path / "fresh"
    work.mkdir()
    code = (
        "import sys\n"
        "from analyze_document_axi import cli\n"
        "status = cli.run(['setup', '--skill'])\n"
        "print('EXIT', status)\n"
        "print('PYMUPDF', 'pymupdf' in sys.modules or 'fitz' in sys.modules)\n"
    )
    result = subprocess.run(  # noqa: S603 - our own interpreter, a fixed script
        [sys.executable, "-I", "-c", code],
        cwd=work,
        capture_output=True,
        text=True,
        check=False,
        env={"PYTHONPATH": ""},
    )
    assert "EXIT 0" in result.stdout, result.stderr
    assert "PYMUPDF False" in result.stdout
    assert (work / SKILL / "SKILL.md").is_file()
    assert not (work / ".analyze-document").exists()


def test_the_reference_page_shows_the_real_usage(capsys: pytest.CaptureFixture[str]) -> None:
    if not SETUP_DOC.is_file():
        pytest.skip("docs-site/reference/setup.md is not part of this checkout")
    assert cli.run(["setup", "--help"]) == 0
    help_text = capsys.readouterr().out
    match = USAGE.search(help_text)
    assert match is not None
    usage = match.group(1)
    page = SETUP_DOC.read_text(encoding="utf-8")
    assert usage in page.splitlines()
    for flag in ("--skill", "--scope", "--skill-dir", "--force", "--max-tokens"):
        assert f"`{flag}" in page
