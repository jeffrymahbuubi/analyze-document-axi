import shlex
from pathlib import Path

import pytest

from analyze_document_axi import skill_files
from analyze_document_axi.commands import COMMANDS
from helpers import run_cli

FILES = {"SKILL.md": b"# Demo skill\n", "references/a.md": b"alpha\n"}
NAME = skill_files.SKILL_NAME


@pytest.fixture(autouse=True)
def _setup_registered(  # pyright: ignore[reportUnusedFunction]
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`setup` registered, two invented skill files, a project folder and a home under tmp_path."""
    monkeypatch.setitem(COMMANDS, "setup", "analyze_document_axi.commands.setup")
    monkeypatch.setattr(skill_files, "bundled_skill", lambda: dict(FILES))
    project = tmp_path / "project"
    project.mkdir()
    fake_home = tmp_path / "fake-home"
    fake_home.mkdir()
    monkeypatch.chdir(project)
    monkeypatch.setattr(Path, "home", lambda: fake_home)


def _project(tmp_path: Path) -> Path:
    return tmp_path / "project"


def _fake_home(tmp_path: Path) -> Path:
    return tmp_path / "fake-home"


def _tree(path: Path) -> dict[str, bytes]:
    return {p.relative_to(path).as_posix(): p.read_bytes() for p in path.rglob("*") if p.is_file()}


def _force_argv(line: str) -> list[str]:
    """The `setup ...` arguments of a help line like "Run `analyze-document-axi setup ...` to"."""
    command = line.split("`")[1]
    return shlex.split(command, posix=True)[1:]


# --- install and payload -------------------------------------------------------------------------


def test_project_scope_installs_and_prints_the_summary(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["setup", "--skill"], capsys)
    assert code == 0
    assert list(doc)[:-1] == ["skill", "scope", "path", "status", "files", "written", "removed"]
    target = (_project(tmp_path) / ".claude" / "skills" / NAME).resolve()
    assert doc["skill"] == NAME
    assert doc["scope"] == "project"
    assert doc["path"] == str(target)
    assert doc["status"] == "installed"
    assert doc["files"] == 2
    assert doc["written"] == 3
    assert doc["removed"] == 0
    assert _tree(target).keys() == {"SKILL.md", "references/a.md", "manifest.json"}
    assert (target / "SKILL.md").read_bytes() == FILES["SKILL.md"]
    assert doc["help"][0] == "Run `analyze-document-axi index <pdf>` to index a PDF"
    assert "export <job> --out <dir>" in doc["help"][1]
    assert doc["help"][-1] == "Start a new agent session so it loads the skill"
    assert len(doc["help"]) == 3
    assert "hooks" not in doc


def test_user_scope_writes_under_the_home_and_nothing_here(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["setup", "--skill", "--scope", "user"], capsys)
    assert code == 0
    target = (_fake_home(tmp_path) / ".claude" / "skills" / NAME).resolve()
    assert doc["scope"] == "user"
    assert doc["path"] == str(target)
    assert (target / "SKILL.md").is_file()
    assert list(_project(tmp_path).iterdir()) == []


def test_skill_dir_gives_scope_custom(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["setup", "--skill", "--skill-dir", ".agents/skills"], capsys)
    assert code == 0
    target = (_project(tmp_path) / ".agents" / "skills" / NAME).resolve()
    assert doc["scope"] == "custom"
    assert doc["path"] == str(target)
    assert (target / "references" / "a.md").is_file()
    assert not (_project(tmp_path) / ".claude").exists()


def test_explicit_project_scope_equals_the_default(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["setup", "--skill", "--scope", "project"], capsys)
    assert code == 0
    assert doc["path"] == str((_project(tmp_path) / ".claude" / "skills" / NAME).resolve())


# --- usage errors --------------------------------------------------------------------------------


def test_without_skill_it_is_a_usage_error_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["setup"], capsys)
    assert code == 2
    assert doc["error"] == "setup needs --skill or --agent"
    assert any("setup --skill" in line for line in doc["help"])
    assert any("setup --agent claude" in line for line in doc["help"])
    assert list(_project(tmp_path).iterdir()) == []
    assert list(_fake_home(tmp_path).iterdir()) == []


def test_scope_with_skill_dir_is_a_usage_error_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["setup", "--skill", "--scope", "user", "--skill-dir", "x"], capsys)
    assert code == 2
    assert doc["error"] == "--scope and --skill-dir cannot be combined"
    assert any("setup --skill --scope user" in line for line in doc["help"])
    assert any("setup --skill --skill-dir x" in line for line in doc["help"])
    assert list(_project(tmp_path).iterdir()) == []
    assert list(_fake_home(tmp_path).iterdir()) == []


def test_unknown_flag_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["setup", "--skill", "--target", "codex"], capsys)
    assert code == 2
    assert "unknown flag --target" in doc["error"]


def test_bad_scope_value_is_a_usage_error(capsys: pytest.CaptureFixture[str]) -> None:
    code, _ = run_cli(["setup", "--skill", "--scope", "machine"], capsys)
    assert code == 2


# --- repeat, edits, force ------------------------------------------------------------------------


def test_repeat_is_already_installed_and_writes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_cli(["setup", "--skill"], capsys)
    target = _project(tmp_path) / ".claude" / "skills" / NAME
    before = {p: p.stat().st_mtime_ns for p in target.rglob("*") if p.is_file()}
    code, doc = run_cli(["setup", "--skill"], capsys)
    assert code == 0
    assert doc["status"] == "already installed"
    assert doc["written"] == 0
    assert doc["removed"] == 0
    assert "Start a new agent session so it loads the skill" not in doc["help"]
    assert {p: p.stat().st_mtime_ns for p in target.rglob("*") if p.is_file()} == before


def test_edited_file_exits_1_and_force_then_succeeds(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_cli(["setup", "--skill"], capsys)
    target = _project(tmp_path) / ".claude" / "skills" / NAME
    (target / "SKILL.md").write_bytes(b"# edited\n")
    (target / "my-notes.md").write_bytes(b"mine\n")
    code, doc = run_cli(["setup", "--skill"], capsys)
    assert code == 1
    assert "SKILL.md" in doc["error"]
    assert (target / "SKILL.md").read_bytes() == b"# edited\n"
    assert doc["help"][0] == "Run `analyze-document-axi setup --skill --force` to replace them"
    code, doc = run_cli(_force_argv(doc["help"][0]), capsys)  # the help line runs as given
    assert code == 0
    assert doc["status"] == "updated"
    assert (target / "SKILL.md").read_bytes() == FILES["SKILL.md"]
    assert (target / "my-notes.md").read_bytes() == b"mine\n"


def test_force_command_keeps_the_user_scope(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_cli(["setup", "--skill", "--scope", "user"], capsys)
    target = _fake_home(tmp_path) / ".claude" / "skills" / NAME
    (target / "SKILL.md").write_bytes(b"# edited\n")
    code, doc = run_cli(["setup", "--skill", "--scope", "user"], capsys)
    assert code == 1
    assert "`analyze-document-axi setup --skill --scope user --force`" in doc["help"][0]


def test_force_command_keeps_the_skill_dir_and_quotes_a_space(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = "my skills"
    run_cli(["setup", "--skill", "--skill-dir", folder], capsys)
    target = _project(tmp_path) / folder / NAME
    (target / "SKILL.md").write_bytes(b"# edited\n")
    code, doc = run_cli(["setup", "--skill", "--skill-dir", folder], capsys)
    assert code == 1
    assert f'`analyze-document-axi setup --skill --skill-dir "{folder}" --force`' in doc["help"][0]
    argv = _force_argv(doc["help"][0])
    assert argv == ["setup", "--skill", "--skill-dir", folder, "--force"]
    code, doc = run_cli(argv, capsys)
    assert code == 0
    assert (target / "SKILL.md").read_bytes() == FILES["SKILL.md"]


def test_skill_dir_without_space_is_not_quoted(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_cli(["setup", "--skill", "--skill-dir", ".agents/skills"], capsys)
    (_project(tmp_path) / ".agents" / "skills" / NAME / "SKILL.md").write_bytes(b"x\n")
    _, doc = run_cli(["setup", "--skill", "--skill-dir", ".agents/skills"], capsys)
    assert "setup --skill --skill-dir .agents/skills --force`" in doc["help"][0]


def test_skill_folder_that_is_a_file_fails(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    folder = _project(tmp_path) / ".claude" / "skills"
    folder.mkdir(parents=True)
    (folder / NAME).write_bytes(b"a file\n")
    code, doc = run_cli(["setup", "--skill"], capsys)
    assert code == 1
    assert "is a file, not a folder" in doc["error"]
    assert (folder / NAME).read_bytes() == b"a file\n"


# --- help ----------------------------------------------------------------------------------------


def test_help_lists_the_five_flags_and_three_examples(capsys: pytest.CaptureFixture[str]) -> None:
    code, doc = run_cli(["setup", "--help"], capsys)
    assert code == 0
    flags = [row["flag"] for row in doc["flags"]]
    for name in ("--skill", "--agent", "--scope", "--skill-dir", "--force"):
        assert any(flag.startswith(name) for flag in flags)
    assert (
        doc["summary"] == "Install the bundled Agent Skill and the SessionStart hook for your agent"
    )
    assert len(doc["examples"]) == 3
    assert all(line.startswith("analyze-document-axi") for line in doc["examples"])
    assert doc["examples"][0] == "analyze-document-axi setup --skill"
