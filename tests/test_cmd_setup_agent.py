"""`setup --agent`: the SessionStart hook through the command, in `tmp_path` with a patched home.

No test writes to the real home folder or to a real `.claude` or `.codex` folder.
"""

# pyright: reportUnknownVariableType=false, reportUnknownMemberType=false, reportUnknownArgumentType=false, reportUnknownLambdaType=false

import json
import shlex
from pathlib import Path
from typing import Any

import pytest

from analyze_document_axi import agent_hooks, skill_files
from analyze_document_axi.commands import COMMANDS
from helpers import run_cli
from test_agent_hooks import OTHER_HOOK, RICH, strip_ours

CMD = "analyze-document-axi home --quiet-empty --max-tokens 2000"
WANTED = {"type": "command", "command": CMD, "timeout": 10}
FILES = {"SKILL.md": b"# Demo skill\n", "references/a.md": b"alpha\n"}
SKILL_KEYS = ["skill", "scope", "path", "status", "files", "written", "removed"]
CODEX_NOTE = "Codex runs a new or changed hook only after you trust it: open /hooks in Codex"


@pytest.fixture(autouse=True)
def _sandbox(  # pyright: ignore[reportUnusedFunction]
    tmp_path: Path, monkeypatch: pytest.MonkeyPatch
) -> None:
    """`setup` registered, invented skill files, a fixed hook command, project and home folders."""
    monkeypatch.setitem(COMMANDS, "setup", "analyze_document_axi.commands.setup")
    monkeypatch.setattr(skill_files, "bundled_skill", lambda: dict(FILES))
    monkeypatch.setattr(agent_hooks, "hook_command", lambda _argv0, which=None: CMD)
    (tmp_path / "project").mkdir()
    (tmp_path / "fake-home").mkdir()
    monkeypatch.chdir(tmp_path / "project")
    monkeypatch.setattr(Path, "home", lambda: tmp_path / "fake-home")


def _project(tmp_path: Path) -> Path:
    return tmp_path / "project"


def _home(tmp_path: Path) -> Path:
    return tmp_path / "fake-home"


def _claude(root: Path) -> Path:
    return root / ".claude" / "settings.json"


def _codex(root: Path) -> Path:
    return root / ".codex" / "hooks.json"


def _load(path: Path) -> dict[str, Any]:
    return json.loads(path.read_text(encoding="utf-8"))


def _empty(folder: Path) -> bool:
    return list(folder.iterdir()) == []


def _h8(path: Path, before: dict[str, Any] | None = None) -> None:
    """The file without this tool's entries equals what it was (nothing, for a new file)."""
    assert strip_ours(_load(path)) == strip_ours(before or {})


def _force_argv(line: str) -> list[str]:
    return shlex.split(line.split("`")[1], posix=True)[1:]


# --- install -------------------------------------------------------------------------------------


def test_agent_claude_writes_the_project_settings_and_prints_scope_and_a_row(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["setup", "--agent", "claude"], capsys)
    assert code == 0
    assert list(doc)[:-1] == ["scope", "hooks"]
    assert doc["scope"] == "project"
    path = _claude(_project(tmp_path))
    assert doc["hooks"] == [{"agent": "claude", "path": str(path.resolve()), "status": "installed"}]
    assert _load(path) == {"hooks": {"SessionStart": [{"hooks": [WANTED]}]}}
    _h8(path)
    assert not _codex(_project(tmp_path)).exists()
    assert _empty(_home(tmp_path))
    assert doc["help"][0] == "Run `analyze-document-axi index <pdf>` to index a PDF"
    assert doc["help"][-1] == "Start a new agent session so the hook runs"
    assert len(doc["help"]) == 2


@pytest.mark.parametrize(
    "argv",
    [
        ["--agent", "claude,codex"],
        ["--agent", "claude", "--agent", "codex"],
        ["--agent", "claude,codex,claude"],
        ["--agent", "claude,codex", "--agent", "codex"],
        ["--agent", " claude , codex"],
    ],
)
def test_two_agents_give_two_rows_without_repeats(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str]
) -> None:
    code, doc = run_cli(["setup", *argv], capsys)
    assert code == 0
    assert [(row["agent"], row["status"]) for row in doc["hooks"]] == [
        ("claude", "installed"),
        ("codex", "installed"),
    ]
    assert doc["hooks"][1]["path"] == str(_codex(_project(tmp_path)).resolve())
    for path in (_claude(_project(tmp_path)), _codex(_project(tmp_path))):
        assert _load(path) == {"hooks": {"SessionStart": [{"hooks": [WANTED]}]}}
        _h8(path)


def test_the_order_given_is_the_order_of_the_rows(capsys: pytest.CaptureFixture[str]) -> None:
    _, doc = run_cli(["setup", "--agent", "codex,claude"], capsys)
    assert [row["agent"] for row in doc["hooks"]] == ["codex", "claude"]


def test_user_scope_writes_under_the_home_and_nothing_in_the_project(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["setup", "--agent", "claude,codex", "--scope", "user"], capsys)
    assert code == 0
    assert doc["scope"] == "user"
    assert doc["hooks"][0]["path"] == str(_claude(_home(tmp_path)).resolve())
    assert _load(_claude(_home(tmp_path)))["hooks"]["SessionStart"] == [{"hooks": [WANTED]}]
    assert _load(_codex(_home(tmp_path)))["hooks"]["SessionStart"] == [{"hooks": [WANTED]}]
    assert _empty(_project(tmp_path))


def test_other_settings_are_kept(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    path = _claude(_project(tmp_path))
    path.parent.mkdir()
    path.write_text(json.dumps(RICH, indent=4) + "\n", encoding="utf-8")
    local = path.with_name("settings.local.json")
    local.write_bytes(b"{}\n")
    code, _ = run_cli(["setup", "--agent", "claude"], capsys)
    assert code == 0
    after = _load(path)
    assert after["hooks"]["SessionStart"] == [OTHER_HOOK, {"hooks": [WANTED]}]
    assert list(after) == list(RICH)
    assert path.read_text(encoding="utf-8").splitlines()[1].startswith('    "')  # four spaces
    _h8(path, RICH)
    assert local.read_bytes() == b"{}\n"


# --- usage errors --------------------------------------------------------------------------------


@pytest.mark.parametrize(
    ("argv", "message"),
    [
        (["--agent", "cursor"], "unknown agent 'cursor'; valid: claude, codex"),
        (["--agent", "claude,cursor"], "unknown agent 'cursor'; valid: claude, codex"),
        (["--agent", ""], "--agent needs a name: claude, codex"),
        (["--agent", "claude,"], "--agent needs a name: claude, codex"),
        (["--agent", "claude", "--skill-dir", "x"], "--skill-dir needs --skill"),
        ([], "setup needs --skill or --agent"),
        (["--scope", "user"], "setup needs --skill or --agent"),
        (["--force"], "setup needs --skill or --agent"),
    ],
)
def test_usage_errors_exit_2_and_write_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str], argv: list[str], message: str
) -> None:
    code, doc = run_cli(["setup", *argv], capsys)
    assert code == 2
    assert doc["error"] == message
    assert _empty(_project(tmp_path))
    assert _empty(_home(tmp_path))


def test_no_flag_help_names_both_commands(capsys: pytest.CaptureFixture[str]) -> None:
    _, doc = run_cli(["setup"], capsys)
    assert doc["help"] == [
        "Run `analyze-document-axi setup --skill` to install the Agent Skill",
        "Run `analyze-document-axi setup --agent claude` to add the SessionStart hook",
    ]


def test_the_skill_alone_is_not_changed_by_the_new_flags(
    capsys: pytest.CaptureFixture[str],
) -> None:
    code, doc = run_cli(["setup", "--skill"], capsys)
    assert code == 0
    assert list(doc)[:-1] == SKILL_KEYS
    assert "hooks" not in doc


# --- repeat, edits, force ------------------------------------------------------------------------


def test_a_repeat_is_already_installed_and_changes_nothing(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_cli(["setup", "--agent", "claude,codex"], capsys)
    paths = [_claude(_project(tmp_path)), _codex(_project(tmp_path))]
    before = {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths}
    code, doc = run_cli(["setup", "--agent", "claude,codex"], capsys)
    assert code == 0
    assert [row["status"] for row in doc["hooks"]] == ["already installed"] * 2
    assert {p: (p.read_bytes(), p.stat().st_mtime_ns) for p in paths} == before
    assert doc["help"] == ["Run `analyze-document-axi index <pdf>` to index a PDF"]


def test_an_edited_entry_exits_1_and_the_help_line_runs_with_force(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_cli(["setup", "--agent", "claude", "--scope", "user"], capsys)
    path = _claude(_home(tmp_path))
    document = _load(path)
    document["hooks"]["SessionStart"][0]["hooks"][0]["timeout"] = 30
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    before = path.read_bytes()

    code, doc = run_cli(["setup", "--agent", "claude", "--scope", "user"], capsys)
    assert code == 1
    assert "was changed since it was installed" in doc["error"]
    assert doc["help"][0] == (
        "Run `analyze-document-axi setup --agent claude --scope user --force` to replace it"
    )
    assert path.read_bytes() == before

    code, doc = run_cli(_force_argv(doc["help"][0]), capsys)
    assert code == 0
    assert doc["hooks"][0]["status"] == "updated"
    assert _load(path)["hooks"]["SessionStart"] == [{"hooks": [WANTED]}]
    _h8(path, document)


def test_a_second_agent_does_not_hide_the_first_ones_refusal(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _codex(_project(tmp_path))
    path.parent.mkdir()
    path.write_text("// no comments\n{}\n", encoding="utf-8")
    code, doc = run_cli(["setup", "--agent", "claude,codex"], capsys)
    assert code == 1
    assert doc["error"].startswith(f"cannot read {path.resolve()}:")
    assert not _claude(_project(tmp_path)).exists()  # nothing was written for claude either
    assert doc["help"] == [
        "Fix the file by hand, then run `analyze-document-axi setup --agent claude,codex` again"
    ]


def test_force_with_an_unreadable_file_still_exits_1(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _claude(_project(tmp_path))
    path.parent.mkdir()
    path.write_bytes(b'{"a": 1, "a": 2}')
    code, _ = run_cli(["setup", "--agent", "claude", "--force"], capsys)
    assert code == 1
    assert path.read_bytes() == b'{"a": 1, "a": 2}'


# --- skill and hook together ---------------------------------------------------------------------


def test_skill_and_agent_write_both_and_print_the_skill_keys_then_hooks(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(["setup", "--skill", "--agent", "claude"], capsys)
    assert code == 0
    assert list(doc)[:-1] == [*SKILL_KEYS, "hooks"]
    assert doc["status"] == "installed"
    assert doc["hooks"][0]["status"] == "installed"
    assert (
        _project(tmp_path) / ".claude" / "skills" / skill_files.SKILL_NAME / "SKILL.md"
    ).is_file()
    _h8(_claude(_project(tmp_path)))
    assert doc["help"][-1] == "Start a new agent session so it loads the skill and runs the hook"


def test_skill_dir_with_agent_keeps_the_hook_in_the_project(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    code, doc = run_cli(
        ["setup", "--skill", "--agent", "claude", "--skill-dir", ".agents/skills"], capsys
    )
    assert code == 0
    assert doc["scope"] == "custom"
    assert (_project(tmp_path) / ".agents" / "skills" / skill_files.SKILL_NAME).is_dir()
    assert _claude(_project(tmp_path)).is_file()
    assert not (_project(tmp_path) / ".claude" / "skills").exists()


def test_an_edited_skill_stops_the_hook(tmp_path: Path, capsys: pytest.CaptureFixture[str]) -> None:
    run_cli(["setup", "--skill"], capsys)
    skill = _project(tmp_path) / ".claude" / "skills" / skill_files.SKILL_NAME
    (skill / "SKILL.md").write_bytes(b"# edited\n")
    code, doc = run_cli(["setup", "--skill", "--agent", "claude"], capsys)
    assert code == 1
    assert "SKILL.md" in doc["error"]
    assert (
        doc["help"][0]
        == "Run `analyze-document-axi setup --skill --agent claude --force` to replace them"
    )
    assert not _claude(_project(tmp_path)).exists()
    assert (skill / "SKILL.md").read_bytes() == b"# edited\n"


def test_an_invalid_settings_file_stops_the_skill(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    path = _claude(_project(tmp_path))
    path.parent.mkdir()
    path.write_text("{ not json", encoding="utf-8")
    code, doc = run_cli(["setup", "--skill", "--agent", "claude"], capsys)
    assert code == 1
    assert doc["error"].startswith("cannot read ")
    assert not (_project(tmp_path) / ".claude" / "skills").exists()
    assert path.read_text(encoding="utf-8") == "{ not json"


def test_force_with_both_replaces_the_skill_files_and_the_hook_entry(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    run_cli(["setup", "--skill", "--agent", "claude"], capsys)
    skill = _project(tmp_path) / ".claude" / "skills" / skill_files.SKILL_NAME
    (skill / "SKILL.md").write_bytes(b"# edited\n")
    path = _claude(_project(tmp_path))
    document = _load(path)
    document["hooks"]["SessionStart"][0]["hooks"][0]["timeout"] = 5
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    code, doc = run_cli(["setup", "--skill", "--agent", "claude", "--force"], capsys)
    assert code == 0
    assert doc["status"] == "updated"
    assert doc["hooks"][0]["status"] == "updated"
    assert (skill / "SKILL.md").read_bytes() == FILES["SKILL.md"]
    assert _load(path)["hooks"]["SessionStart"] == [{"hooks": [WANTED]}]
    _h8(path, document)


# --- help lines ----------------------------------------------------------------------------------


def test_the_codex_note_appears_only_when_codex_is_installed_or_updated(
    tmp_path: Path, capsys: pytest.CaptureFixture[str]
) -> None:
    _, doc = run_cli(["setup", "--agent", "claude"], capsys)
    assert CODEX_NOTE not in doc["help"]
    _, doc = run_cli(["setup", "--agent", "codex"], capsys)
    assert CODEX_NOTE in doc["help"]
    _, doc = run_cli(["setup", "--agent", "codex"], capsys)
    assert doc["hooks"][0]["status"] == "already installed"
    assert CODEX_NOTE not in doc["help"]
    path = _codex(_project(tmp_path))
    document = _load(path)
    document["hooks"]["SessionStart"][0]["hooks"][0]["command"] = (
        "C:/elsewhere/analyze-document-axi.exe home --quiet-empty --max-tokens 2000"
    )
    path.write_text(json.dumps(document, indent=2) + "\n", encoding="utf-8")
    _, doc = run_cli(["setup", "--agent", "codex"], capsys)
    assert doc["hooks"][0]["status"] == "updated"
    assert CODEX_NOTE in doc["help"]
    _h8(path, document)


def test_at_most_four_help_lines_in_the_fullest_output(capsys: pytest.CaptureFixture[str]) -> None:
    _, doc = run_cli(["setup", "--skill", "--agent", "claude,codex", "--scope", "user"], capsys)
    assert len(doc["help"]) == 4
    assert doc["help"][0] == "Run `analyze-document-axi index <pdf>` to index a PDF"
    assert "export <job> --out <dir>" in doc["help"][1]
    assert doc["help"][2] == CODEX_NOTE
    assert doc["help"][3] == "Start a new agent session so it loads the skill and runs the hook"


def test_everything_already_installed_gives_only_the_index_line_and_the_export_line(
    capsys: pytest.CaptureFixture[str],
) -> None:
    run_cli(["setup", "--skill", "--agent", "claude,codex"], capsys)
    _, doc = run_cli(["setup", "--skill", "--agent", "claude,codex"], capsys)
    assert doc["status"] == "already installed"
    assert len(doc["help"]) == 2
    assert not any("Start a new agent session" in line for line in doc["help"])


def test_the_skill_only_line_is_unchanged(capsys: pytest.CaptureFixture[str]) -> None:
    _, doc = run_cli(["setup", "--skill"], capsys)
    assert doc["help"][-1] == "Start a new agent session so it loads the skill"
    assert len(doc["help"]) == 3
